import json
import re
from dataclasses import dataclass, field

HANDOFF = re.compile(r"\.claude/handoffs/([\w][\w.-]*\.md)")
REMINDER = re.compile(r"<(system-reminder|task-notification|local-command-[\w-]+|command-[\w-]+)>.*?</\1>", re.S)
SECRET = re.compile(
    r"sk-[\w-]{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}"
    r"|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"
)
GIT_COMMIT = re.compile(r"\bgit\b[^\n;&|]*?\bcommit\b")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
COMMAND_CHARS = 500


@dataclass
class Chunk:
    title: str = ""
    cwd: str = ""
    branch: str = ""
    first_ts: str = ""
    last_ts: str = ""
    first_prompt: str = ""
    messages: list = field(default_factory=list)
    files: set = field(default_factory=set)
    prs: set = field(default_factory=set)
    notes_written: dict = field(default_factory=dict)
    notes_read: set = field(default_factory=set)
    records: list = field(default_factory=list)


def clean(text):
    return SECRET.sub("[REDACTED]", REMINDER.sub("", text)).strip()


def blocks(content):
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def on_user(chunk, rec, ts):
    if rec.get("isMeta"):
        return
    for block in blocks(rec.get("message", {}).get("content")):
        if block.get("type") != "text":
            continue
        text = clean(block.get("text", ""))
        if not text:
            continue
        chunk.notes_read.update(HANDOFF.findall(text))
        chunk.first_prompt = chunk.first_prompt or " ".join(text.split())[:200]
        chunk.messages.append((ts, "user", text))


def on_tool(chunk, block, ts):
    name, args = block.get("name"), block.get("input") or {}
    path = args.get("file_path") or args.get("notebook_path") or ""
    if name in EDIT_TOOLS and path:
        chunk.files.add(path)
        note = HANDOFF.search(path)
        if name == "Write" and note:
            chunk.notes_written[note.group(1)] = clean(args.get("content", ""))
    elif name == "Read" and HANDOFF.search(path):
        chunk.notes_read.add(HANDOFF.search(path).group(1))
    elif name == "Bash" and args.get("command"):
        chunk.messages.append((ts, "command", short_command(clean(args["command"]))))


def short_command(command):
    """The start of a command, plus its `git commit` part when the cut would drop it."""
    commit = GIT_COMMIT.search(command, COMMAND_CHARS)
    head = command[:COMMAND_CHARS]
    return f"{head} … {command[commit.start():commit.start() + COMMAND_CHARS]}" if commit else head


def on_assistant(chunk, rec, ts):
    for block in blocks(rec.get("message", {}).get("content")):
        if block.get("type") == "text" and clean(block.get("text", "")):
            chunk.messages.append((ts, "assistant", clean(block["text"])))
        elif block.get("type") == "tool_use":
            on_tool(chunk, block, ts)


def on_record(chunk, rec):
    kind, ts = rec.get("type"), rec.get("timestamp", "")
    if ts:
        chunk.first_ts = chunk.first_ts or ts
        chunk.last_ts = ts
    chunk.cwd = rec.get("cwd") or chunk.cwd
    chunk.branch = rec.get("gitBranch") or chunk.branch
    if rec.get("isSidechain"):
        return
    if kind == "user":
        on_user(chunk, rec, ts)
    elif kind == "assistant":
        on_assistant(chunk, rec, ts)
    elif kind == "ai-title":
        chunk.title = rec.get("aiTitle", "") or chunk.title
    elif kind == "pr-link" and rec.get("prNumber"):
        chunk.prs.add(f"{rec.get('prRepository', '')}#{rec['prNumber']}")


def parse_lines(lines):
    chunk = Chunk()
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        chunk.records.append(rec)
        try:
            on_record(chunk, rec)
        except (AttributeError, TypeError):  # a record shaped unlike any seen so far
            continue
    return chunk
