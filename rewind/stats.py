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


def since(days, today):
    return ((today or date.today()) - timedelta(days=days - 1)).isoformat()


def log_path():
    return db_path().parent / "searches.jsonl"


def reminder_path():
    return db_path().parent / "reminders.jsonl"


def append_private(path, row, now):
    fresh = not path.exists()
    row = {"ts": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), **row}
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")
    if fresh:
        os.chmod(path, 0o600)


def log_search(query, repo, hits, now=None):
    append_private(log_path(), {"repo": repo, "query": query, "hits": hits}, now)


def log_reminder(session, prompt, now=None):
    append_private(reminder_path(), {"session": session, "prompt": SECRET.sub("[REDACTED]", prompt)[:PROMPT_CHARS]}, now)


def rewind_followed(db, reminder):
    rows = db.execute("SELECT text FROM messages WHERE role='command' AND session=? AND ts >= ?",
                      (reminder["session"], reminder["ts"]))
    return any(USE.search(text) for (text,) in rows)


def reminders(db, days, today=None):
    """(reminders in the window, how many rewind followed in that chat, [(day, prompt)] of the rest, newest first)."""
    path = reminder_path()
    if not path.exists():
        return 0, 0, []
    start = since(days, today)
    rows = [r for r in map(json.loads, path.read_text().splitlines()) if r["ts"] >= start]
    ignored = [(r["ts"][:10], r["prompt"]) for r in reversed(rows) if not rewind_followed(db, r)]
    return len(rows), len(rows) - len(ignored), ignored


def searches(days, today=None):
    """(searches in the window, [(day, repo, query)] of those that found nothing, newest first)."""
    path = log_path()
    if not path.exists():
        return 0, []
    start = since(days, today)
    rows = [r for r in map(json.loads, path.read_text().splitlines()) if r["ts"] >= start]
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


def lines(db, days, today=None):
    rows = usage(db, days, today)
    if not rows:
        return [f"No rewind use in the last {days} days."]
    out = [f"rewind use by Claude, last {days} days:"]
    for day, counts, chats in rows:
        out.append(f"{day}  " + "  ".join(f"{k} {counts[k]}" for k in KINDS) + f"  in {chats} chats")
    total = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
    out.append(f"Index: {total} chats.")
    count, misses = searches(days, today)
    if count:
        out.append(f"Searches: {count}, no match: {len(misses)}")
        out += [f'  {day}  {repo or "all"}  "{query}"' for day, repo, query in misses[:MISS_LIMIT]]
    count, followed, ignored = reminders(db, days, today)
    if count:
        out.append(f"Reminders: {count}, rewind ran after: {followed}")
        out += [f'  {day}  "{prompt}"' for day, prompt in ignored[:MISS_LIMIT]]
    return out
