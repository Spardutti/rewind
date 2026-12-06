import re
from collections import Counter, defaultdict
from datetime import date, timedelta

# A bare `rewind <cmd>` is Claude using the plugin; `./bin/rewind` or a full path is someone testing it.
USE = re.compile(r"(?:^|[\s;&|(])rewind (search|read|why|show|recent)\b")
KINDS = ("search", "read", "why", "show", "recent")


def usage(db, days, today=None):
    """Per day, newest first: (day, Counter of commands, number of chats that ran any)."""
    since = ((today or date.today()) - timedelta(days=days - 1)).isoformat()
    per_day, chats = defaultdict(Counter), defaultdict(set)
    rows = db.execute("SELECT session, ts, text FROM messages WHERE role='command' AND ts >= ?", (since,))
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
    return out + [f"Index: {total} chats."]
