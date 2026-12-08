import os

import pytest

unix_only = pytest.mark.skipif(os.name == "nt", reason="Windows has no Unix file modes")

AXE = "/home/u/.herdr/worktrees/game/axe"
NOTE = "# Handoff — Axe\n\n## Decided\n- Hitbox on swing frame 3 — matches art\n\n## Next step\nAsk the user to test."


def user(text, ts="2026-12-01T10:00:00Z", cwd=AXE, **extra):
    return {"type": "user", "timestamp": ts, "cwd": cwd, "gitBranch": "axe",
            "message": {"role": "user", "content": text}, **extra}


def tool_result(ts="2026-12-01T10:00:02Z"):
    content = [{"type": "tool_result", "content": "huge noisy output zebra"}]
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": content}}


def assistant(blocks, ts="2026-12-01T10:00:01Z", **extra):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": blocks}, **extra}


def text(t):
    return {"type": "text", "text": t}


def tool(name, **args):
    return {"type": "tool_use", "name": name, "input": args}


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
