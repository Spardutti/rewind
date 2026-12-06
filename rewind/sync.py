import fcntl
import hashlib
import os
import time
from pathlib import Path

from .parse import parse_lines
from .repo import cached_repo
from .store import connect, db_path, forget, save

HEAD_BYTES = 4096


def projects_dir():
    return Path(os.environ.get("REWIND_PROJECTS", Path.home() / ".claude/projects"))


def transcripts():
    """Main sessions only: subagent transcripts sit one folder deeper."""
    files = (p for p in projects_dir().glob("*/*.jsonl") if not p.parent.name.startswith("-tmp"))
    return sorted(files, key=mtime, reverse=True)


def mtime(path):
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return 0


def head_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read(HEAD_BYTES)).hexdigest()


def read_complete_lines(path, offset):
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n") + 1
    return data[:end].decode("utf-8", "replace").splitlines(), offset + end


def sync_file(db, path):
    size = path.stat().st_size
    row = db.execute("SELECT size, offset, head FROM files WHERE path=?", (str(path),)).fetchone()
    session, head = path.stem, head_hash(path)
    if row and row[0] == size and row[2] == head:
        return
    offset = row[1] if row and size >= row[1] and row[2] == head else 0
    if offset == 0:
        forget(db, session)
    lines, offset = read_complete_lines(path, offset)
    chunk = parse_lines(lines)
    if not row and not chunk.cwd:
        return
    repo = cached_repo(db, chunk.cwd) if chunk.cwd else ""
    save(db, session, repo, chunk)
    db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)", (str(path), session, size, offset, head))


def sync(budget_seconds=None):
    """Index what changed since last time; one syncer at a time, the rest skip."""
    db = connect()
    with open(db_path().with_suffix(".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return db
        deadline = time.monotonic() + budget_seconds if budget_seconds else None
        for path in transcripts():
            if deadline and time.monotonic() > deadline:
                break
            try:
                with db:
                    sync_file(db, path)
            except FileNotFoundError:  # Claude Code's cleanup can delete a transcript mid-sync
                continue
    return db
