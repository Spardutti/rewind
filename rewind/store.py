import json
import os
import re
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 4
TABLES = ("files", "sessions", "notes", "note_reads", "repos", "messages")
CAMEL = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
IDENT = re.compile(r"\b\w*[a-z][A-Z]\w*\b")

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, session TEXT, size INT, offset INT, head TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, repo TEXT, cwd TEXT, branch TEXT, started TEXT, ended TEXT,
  title TEXT, first_prompt TEXT, files TEXT DEFAULT '[]', prs TEXT DEFAULT '[]', msgs INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS notes(name TEXT, session TEXT, ts TEXT, text TEXT, PRIMARY KEY(session, name));
CREATE TABLE IF NOT EXISTS note_reads(session TEXT, name TEXT, PRIMARY KEY(session, name));
CREATE TABLE IF NOT EXISTS repos(cwd TEXT PRIMARY KEY, repo TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS messages USING fts5(
  text, words, session UNINDEXED, ts UNINDEXED, role UNINDEXED, n UNINDEXED);
"""


def default_dir():
    return Path.home() / ".local/share/rewind"


def db_path():
    return Path(os.environ.get("REWIND_DB", default_dir() / "rewind.db"))


def connect():
    """Open the index; a schema change rebuilds it, since it is only a cache of the transcripts."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent == default_dir():
        os.chmod(path.parent, 0o700)
    fresh = not path.exists()
    db = sqlite3.connect(path, timeout=5)
    if fresh:
        os.chmod(path, 0o600)
    db.execute("PRAGMA journal_mode=WAL")
    if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        for table in TABLES:
            db.execute(f"DROP TABLE IF EXISTS {table}")
        db.executescript(SCHEMA)
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    return db


def split_words(text):
    """Camel-case parts of identifiers, so `detector` finds `NewDetectorConfig`."""
    return " ".join(" ".join(CAMEL.findall(ident)) for ident in IDENT.findall(text))


def forget(db, session):
    for table in ("messages", "notes", "note_reads"):
        db.execute(f"DELETE FROM {table} WHERE session=?", (session,))
    db.execute("DELETE FROM sessions WHERE id=?", (session,))


def merged(old_json, new):
    return json.dumps(sorted(set(json.loads(old_json)) | new))


def save(db, session, repo, chunk):
    old = db.execute("SELECT files, prs, msgs FROM sessions WHERE id=?", (session,)).fetchone() or ("[]", "[]", 0)
    texts = chunk.messages + [(chunk.last_ts, "handoff", text) for text in chunk.notes_written.values()]
    db.execute(
        """INSERT INTO sessions(id, repo, cwd, branch, started, ended, title, first_prompt, files, prs, msgs)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             repo=coalesce(nullif(excluded.repo,''), repo), cwd=coalesce(nullif(excluded.cwd,''), cwd),
             branch=coalesce(nullif(excluded.branch,''), branch), started=coalesce(started, excluded.started),
             ended=coalesce(nullif(excluded.ended,''), ended), title=coalesce(nullif(excluded.title,''), title),
             first_prompt=coalesce(nullif(first_prompt,''), excluded.first_prompt),
             files=excluded.files, prs=excluded.prs, msgs=excluded.msgs""",
        (session, repo, chunk.cwd, chunk.branch, chunk.first_ts or None, chunk.last_ts, chunk.title,
         chunk.first_prompt, merged(old[0], chunk.files), merged(old[1], chunk.prs), old[2] + len(texts)),
    )
    db.executemany(
        "INSERT INTO messages(text, words, session, ts, role, n) VALUES(?,?,?,?,?,?)",
        [(text, split_words(text), session, ts, role, old[2] + i)
         for i, (ts, role, text) in enumerate(texts, start=1)],
    )
    for name, text in chunk.notes_written.items():
        db.execute("INSERT OR REPLACE INTO notes VALUES(?,?,?,?)", (name, session, chunk.last_ts, text))
    db.executemany("INSERT OR IGNORE INTO note_reads VALUES(?,?)",
                   [(session, name) for name in chunk.notes_read])
