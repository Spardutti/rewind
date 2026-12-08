import re

from .threads import build

WORD = re.compile(r"\w+")
ROLE_WEIGHT = {"handoff": 2.0, "user": 1.5, "assistant": 1.0, "command": 0.7}
HIT_LIMIT = 300
TITLE_BONUS = 1.0


def fts_query(text):
    """Every word optional, so more matching words rank higher instead of filtering out."""
    words = WORD.findall(text)
    return " OR ".join(f'"{w}"' for w in words)


def hits(db, query, repo, skip):
    sql = """SELECT messages.session, messages.n, messages.role, bm25(messages, 1.0, 0.5),
                    snippet(messages, 0, '[', ']', '…', 16)
             FROM messages JOIN sessions ON sessions.id = messages.session
             WHERE messages MATCH ? AND (? = '' OR sessions.repo = ?) AND messages.session != ?
             ORDER BY bm25(messages, 1.0, 0.5) * CASE messages.role {weights} END LIMIT ?"""
    weights = " ".join(f"WHEN '{role}' THEN {w}" for role, w in ROLE_WEIGHT.items())
    return db.execute(sql.format(weights=weights), (fts_query(query), repo, repo, skip, HIT_LIMIT)).fetchall()


def search(db, query, repo="", limit=5, skip=""):
    """Threads ranked by their best hits, each with up to two (session, n, snippet) hits; `skip` is the asking chat."""
    found = hits(db, query, repo, skip) if fts_query(query) else []
    if not found:
        return []
    threads, root = build(db, {row[0] for row in found})
    words = {w.lower() for w in WORD.findall(query)}
    scores, snippets = {}, {}
    for session, n, role, rank, snippet in found:
        key, weight = root(session), ROLE_WEIGHT[role]
        scores[key] = max(scores.get(key, 0), -rank * weight)
        snippets.setdefault(key, []).append((weight, session, n, " ".join(snippet.split())))
    for key in scores:
        scores[key] *= 1 + TITLE_BONUS * title_share(threads[key].title, words)
    best = sorted(scores, key=lambda k: (scores[k], threads[k].ended), reverse=True)[:limit]
    return [(threads[k], [hit[1:] for hit in sorted(snippets[k], key=lambda x: -x[0])[:2]]) for k in best]


def title_share(title, words):
    """Share of the query's words found in the thread title."""
    return len(words & {w.lower() for w in WORD.findall(title)}) / len(words) if words else 0


def find_session(db, prefix):
    row = db.execute("SELECT id FROM sessions WHERE id LIKE ? || '%' LIMIT 2", (prefix,)).fetchall()
    return row[0][0] if len(row) == 1 else None


def around(db, session, term, width=3, limit=8):
    """Messages around each hit inside one session, in order."""
    rows = db.execute("SELECT n, ts, role, text FROM messages WHERE session=? ORDER BY n", (session,)).fetchall()
    phrase, words = term.lower(), [w.lower() for w in WORD.findall(term)]
    exact = any(phrase in row[3].lower() for row in rows)
    picked = set()
    for i, row in enumerate(rows):
        text = row[3].lower()
        if (phrase in text) if exact else (words and all(w in text for w in words)):
            picked.update(range(max(0, i - width), min(len(rows), i + width + 1)))
        if len(picked) >= limit * (2 * width + 1):
            break
    return [rows[i] for i in sorted(picked)]


def span(db, session, first, last, limit=40):
    """Messages first..last of one session, by their citation numbers."""
    return db.execute("SELECT n, ts, role, text FROM messages WHERE session=? AND n BETWEEN ? AND ? ORDER BY n LIMIT ?",
                      (session, first, last, limit)).fetchall()


def recent(db, repo, limit=3):
    ids = [r[0] for r in db.execute(
        "SELECT id FROM sessions WHERE repo=? ORDER BY ended DESC LIMIT 30", (repo,))]
    if not ids:
        return []
    threads, _ = build(db, set(ids))
    return sorted(threads.values(), key=lambda t: t.ended, reverse=True)[:limit]
