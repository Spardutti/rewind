import json
import os
import subprocess
import sys
from pathlib import Path

NOTE = ("# Handoff — Great axe\n\n## Decided\n- Hitbox lives on swing frame 3, matching the art\n\n"
        "## Next step\nAsk the user to play-test the axe on slimes.")
COMMIT = "fix great axe hitbox on frame 3"
COMMIT_TIME = "2026-11-03T10:02:30Z"


def user(text, ts, cwd):
    return {"type": "user", "timestamp": ts, "cwd": cwd, "gitBranch": "main",
            "message": {"role": "user", "content": text}}


def assistant(ts, *blocks):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": list(blocks)}}


def text(t):
    return {"type": "text", "text": t}


def tool(name, **args):
    return {"type": "tool_use", "name": name, "input": args}


def axe_fix(repo):
    return [
        user("the great axe misses enemies right in front of the player", "2026-11-03T10:00:00Z", repo),
        assistant("2026-11-03T10:00:05Z", text("The hitbox turns on at frame 1, but the blade only "
                                               "reaches the enemy on frame 3 of the swing.")),
        user("so move it to frame 3?", "2026-11-03T10:02:00Z", repo),
        assistant("2026-11-03T10:02:05Z", text("Yes. Frame 3 is where the art shows contact, so the "
                                               "hit lands where the player sees it."),
                  tool("Edit", file_path=f"{repo}/src/weapons/axe.gd"),
                  tool("Write", file_path=f"{repo}/.claude/handoffs/2026-11-03-axe.md", content=NOTE),
                  tool("Bash", command=f"git commit -am '{COMMIT}'")),
        {"type": "ai-title", "aiTitle": "Great axe hitbox"},
        {"type": "pr-link", "prNumber": 12, "prRepository": "me/game"},
    ]


def axe_playtest(repo):
    return [
        user("Read .claude/handoffs/2026-11-03-axe.md and continue.", "2026-11-04T09:00:00Z", repo),
        assistant("2026-11-04T09:00:05Z", text("Play-tested on slimes: the axe hits on frame 3 now. Two axes "
                                               "in a row still feel slow, so I cut recovery to 8 frames."),
                  tool("Edit", file_path=f"{repo}/src/weapons/axe.gd")),
        {"type": "ai-title", "aiTitle": "Axe play-test"},
    ]


def save_menu(repo):
    return [
        user("add a save slot menu", "2026-11-10T15:00:00Z", repo),
        assistant("2026-11-10T15:00:05Z", text("Three slots, each a JSON file in user://saves."),
                  tool("Write", file_path=f"{repo}/src/ui/save_menu.gd", content="")),
        {"type": "ai-title", "aiTitle": "Save slot menu"},
    ]


CHATS = {
    "e1d68893-4c1a-4f0e-9b7a-2d8f1c3a5e01": axe_fix,
    "7b2c9f40-1d3e-4a5b-8c6d-0e1f2a3b4c02": axe_playtest,
    "3f9a1b77-5e6d-4c2b-a1f0-9d8e7c6b5a03": save_menu,
}


def make_repo(repo):
    who = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
           for key, value in (("NAME", "demo"), ("EMAIL", "demo@example.com"), ("DATE", COMMIT_TIME))}
    who |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", COMMIT],
                   check=True, env={**os.environ, **who})


def main(home):
    """Fill a throwaway HOME with made-up chats, so the README demo shows no real data."""
    repo = str(Path(home) / "game")
    make_repo(repo)
    folder = Path(home) / ".claude/projects/-game"
    folder.mkdir(parents=True)
    for session, chat in CHATS.items():
        (folder / f"{session}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in chat(repo)))


if __name__ == "__main__":
    main(sys.argv[1])
