import hashlib
import os
import time
from pathlib import Path

from . import archive
from .parse import parse_lines
from .repo import cached_repo
from .store import connect, db_path, forget, save

if os.name == "nt":
    import msvcrt
else:
    import fcntl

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
    start = row[1] if row and size >= row[1] and row[2] == head else 0
    if start == 0:
        forget(db, session)
    lines, end = read_complete_lines(path, start)
    chunk = parse_lines(lines)
    if not row and not chunk.cwd:
        return
    archive.write(session, chunk.records, append=start > 0)
    index(db, session, chunk)
    db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)", (str(path), session, size, end, head))


def index(db, session, chunk):
    save(db, session, cached_repo(db, chunk.cwd) if chunk.cwd else "", chunk)


def sync_archived(db, path):
    """A session whose transcript is gone, rebuilt from rewind's own copy."""
    if db.execute("SELECT 1 FROM files WHERE path=?", (str(path),)).fetchone():
        return
    session = archive.session_of(path)
    forget(db, session)
    index(db, session, parse_lines(archive.read(path)))
    db.execute("INSERT INTO files VALUES(?,?,?,?,?)", (str(path), session, 0, 0, "archive"))


def try_lock(file):
    """Take the lock without waiting; False if another syncer holds it."""
    try:
        if os.name == "nt":
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    return True


def sync(budget_seconds=None):
    """Index what changed since last time; one syncer at a time, the rest skip."""
    db = connect()
    with open(db_path().with_suffix(".lock"), "w") as lock:
        if not try_lock(lock):
            return db
        deadline = time.monotonic() + budget_seconds if budget_seconds else None
        live = transcripts()
        jobs = [(sync_file, p) for p in live] + [(sync_archived, p) for p in archive.orphans({p.stem for p in live})]
        for job, path in jobs:
            if deadline and time.monotonic() > deadline:
                break
            try:
                with db:
                    job(db, path)
            except FileNotFoundError:  # Claude Code's cleanup can delete a transcript mid-sync
                continue
    return db
