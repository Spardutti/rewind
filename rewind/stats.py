import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from .store import db_path

# A bare `rewind <cmd>` is Claude using the plugin; `./bin/rewind` or a full path is someone testing it.
USE = re.compile(r"(?:^|[\s;&|(])rewind (search|read|why|show|recent)\b")
KINDS = ("search", "read", "why", "show", "recent")
MISS_LIMIT = 10


def since(days, today):
    return ((today or date.today()) - timedelta(days=days - 1)).isoformat()


def log_path():
    return db_path().parent / "searches.jsonl"


def log_search(query, repo, hits, now=None):
    path = log_path()
    fresh = not path.exists()
    ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    with open(path, "a") as f:
        f.write(json.dumps({"ts": ts, "repo": repo, "query": query, "hits": hits}) + "\n")
    if fresh:
        os.chmod(path, 0o600)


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
    return out
