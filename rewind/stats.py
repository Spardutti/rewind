import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from .parse import SECRET
from .store import db_path

# A bare `rewind <cmd>` is Claude using the plugin; `./bin/rewind` or a full path is someone testing it.
USE = re.compile(r"(?:^|[\s;&|(])rewind (search|read|why|show|recent)\b")
KINDS = ("search", "read", "why", "show", "recent")
MISS_LIMIT = 10
PROMPT_CHARS = 120
FOLLOW_WINDOW = timedelta(minutes=10)


def since(days, today):
    return ((today or date.today()) - timedelta(days=days - 1)).isoformat()


def log_path():
    return db_path().parent / "searches.jsonl"


def reminder_path():
    return db_path().parent / "reminders.jsonl"


def append_private(path, row, now):
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    row = {"ts": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), **row}
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")
    if fresh:
        os.chmod(path, 0o600)


def log_search(query, repo, hits, now=None):
    append_private(log_path(), {"repo": repo, "query": query, "hits": hits}, now)


def log_reminder(session, prompt, now=None):
    if session:
        row = {"session": session, "prompt": SECRET.sub("[REDACTED]", prompt)[:PROMPT_CHARS]}
        append_private(reminder_path(), row, now)


def read_log(path, start):
    """The log's rows from `start` on, skipping a line two writers or a cut-off write left broken."""
    rows = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and str(row.get("ts", "")) >= start:
            rows.append(row)
    return rows


def rewind_followed(db, reminder):
    start = datetime.fromisoformat(reminder["ts"])
    rows = db.execute(
        "SELECT text FROM messages WHERE role='command' AND session=? AND substr(ts, 1, 19) BETWEEN ? AND ?",
        (reminder["session"], f"{start:%Y-%m-%dT%H:%M:%S}", f"{start + FOLLOW_WINDOW:%Y-%m-%dT%H:%M:%S}"))
    return any(USE.search(text) for (text,) in rows)


def reminders(db, days, today=None):
    """(reminders in the window, how many rewind followed in that chat, [(day, prompt)] of the rest, newest first)."""
    rows = read_log(reminder_path(), since(days, today))
    ignored = [(r["ts"][:10], r["prompt"]) for r in reversed(rows) if not rewind_followed(db, r)]
    return len(rows), len(rows) - len(ignored), ignored


def searches(days, today=None):
    """(searches in the window, [(day, repo, query)] of those that found nothing, newest first)."""
    rows = read_log(log_path(), since(days, today))
    return len(rows), [(r["ts"][:10], r["repo"], r["query"]) for r in reversed(rows) if r["hits"] == 0]


def usage(db, days, today=None):
    """Per day, newest first: (day, Counter of commands, number of chats that ran any)."""
    per_day, chats = defaultdict(Counter), defaultdict(set)
    rows = db.execute("SELECT session, ts, text FROM messages WHERE role='command' AND ts >= ?", (since(days, today),))
    for session, ts, text in rows:
        kinds = USE.findall(text)
        if kinds:
            per_day[ts[:10]].update(kinds)
            chats[ts[:10]].add(session)
    return [(day, per_day[day], len(chats[day])) for day in sorted(per_day, reverse=True)]


def usage_lines(db, days, today):
    rows = usage(db, days, today)
    if not rows:
        return [f"No rewind use in the last {days} days."]
    out = [f"rewind use by Claude, last {days} days:"]
    for day, counts, chats in rows:
        out.append(f"{day}  " + "  ".join(f"{k} {counts[k]}" for k in KINDS) + f"  in {chats} chats")
    total = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
    return out + [f"Index: {total} chats."]


def search_lines(days, today):
    count, misses = searches(days, today)
    if not count:
        return []
    return [f"Searches: {count}, no match: {len(misses)}"] + [
        f'  {day}  {repo or "all"}  "{query}"' for day, repo, query in misses[:MISS_LIMIT]]


def reminder_lines(db, days, today):
    count, followed, ignored = reminders(db, days, today)
    if not count:
        return []
    return [f"Reminders: {count}, rewind ran after: {followed}"] + [
        f'  {day}  "{prompt}"' for day, prompt in ignored[:MISS_LIMIT]]


def lines(db, days, today=None):
    return usage_lines(db, days, today) + search_lines(days, today) + reminder_lines(db, days, today)
