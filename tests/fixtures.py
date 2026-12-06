import json
import os
import tempfile
from pathlib import Path


def user(text, ts="2026-12-01T10:00:00Z", cwd="/home/u/.herdr/worktrees/game/axe"):
    return {"type": "user", "timestamp": ts, "cwd": cwd, "gitBranch": "axe",
            "message": {"role": "user", "content": text}}


def tool_result(ts="2026-12-01T10:00:02Z"):
    content = [{"type": "tool_result", "content": "huge noisy output zebra"}]
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": content}}


def assistant(blocks, ts="2026-12-01T10:00:01Z"):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": blocks}}


def text(t):
    return {"type": "text", "text": t}


def tool(name, **args):
    return {"type": "tool_use", "name": name, "input": args}


NOTE = "# Handoff — Axe\n\n## Decided\n- Hitbox on swing frame 3 — matches art\n\n## Next step\nAsk the user to test."


class Workspace:
    """A fake ~/.claude/projects and a fresh database for one test."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.projects = root / "projects"
        os.environ["REWIND_PROJECTS"] = str(self.projects)
        os.environ["REWIND_DB"] = str(root / "rewind.db")

    def write(self, session, records, slug="-home-u--herdr-worktrees-game-axe", mode="w"):
        folder = self.projects / slug
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{session}.jsonl", mode) as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")
        return folder / f"{session}.jsonl"

    def close(self):
        self.tmp.cleanup()


def handoff_pair(ws):
    """Session aaa writes a handoff note; session bbb resumes from it."""
    ws.write("aaa11111", [
        user("fix the great axe hitbox, it misses enemies"),
        assistant([text("The NewDetectorConfig radius is too small."),
                   tool("Write", file_path="/r/.claude/handoffs/2026-12-01-axe.md", content=NOTE),
                   tool("Bash", command="git commit -m 'fix axe hitbox'")]),
        tool_result(),
        {"type": "ai-title", "aiTitle": "Great axe hitbox"},
        {"type": "pr-link", "prNumber": 7, "prRepository": "me/game"},
    ])
    ws.write("bbb22222", [
        user("Read .claude/handoffs/2026-12-01-axe.md and continue.", ts="2026-12-01T12:00:00Z"),
        assistant([text("Continuing with the axe test.")], ts="2026-12-01T12:00:01Z"),
    ])
