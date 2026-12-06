import gzip
import json

from .parse import HANDOFF, SECRET
from .store import db_path

KEPT_TYPES = ("user", "assistant", "ai-title", "pr-link")
FIELDS = ("type", "timestamp", "cwd", "gitBranch", "isMeta", "aiTitle", "prNumber", "prRepository")
INPUT_KEYS = ("file_path", "notebook_path", "command")
SUFFIX = ".jsonl.gz"


def folder():
    return db_path().parent / "archive"


def session_of(path):
    return path.name.removesuffix(SUFFIX)


def slim_block(block):
    if not isinstance(block, dict) or block.get("type") not in ("text", "tool_use"):
        return None
    if block["type"] == "text":
        return block
    args = block.get("input") if isinstance(block.get("input"), dict) else {}
    kept = {k: args[k] for k in INPUT_KEYS if k in args}
    if block.get("name") == "Write" and HANDOFF.search(str(args.get("file_path", ""))):
        kept["content"] = args.get("content")
    return {"type": "tool_use", "name": block.get("name"), "input": kept}


def slim(rec):
    """Only the parts of a record rewind reads, or None when it reads none."""
    if rec.get("isSidechain") or rec.get("type") not in KEPT_TYPES:
        return None
    out = {k: rec[k] for k in FIELDS if k in rec}
    if rec["type"] not in ("user", "assistant"):
        return out
    message = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        content = [b for b in map(slim_block, content) if b]
    if not content:
        return None
    out["message"] = {"content": content}
    return out


def write(session, records, append):
    lines = [SECRET.sub("[REDACTED]", json.dumps(s)) for s in map(slim, records) if s]
    if not lines and append:
        return
    folder().mkdir(mode=0o700, exist_ok=True)
    with gzip.open(folder() / f"{session}{SUFFIX}", "at" if append else "wt") as f:
        f.writelines(line + "\n" for line in lines)


def read(path):
    with gzip.open(path, "rt") as f:
        return f.read().splitlines()


def orphans(live_sessions):
    """Archived sessions whose transcript Claude Code has deleted."""
    if not folder().exists():
        return []
    return [p for p in folder().glob(f"*{SUFFIX}") if session_of(p) not in live_sessions]
