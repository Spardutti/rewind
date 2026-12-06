import re
import subprocess
from pathlib import Path

WORKTREE = re.compile(r"/\.herdr/worktrees/([^/]+)|/([^/]+)/\.claude/worktrees/")


def from_git(cwd):
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    common = Path(out.stdout.strip()) if out.returncode == 0 else None
    if not common:
        return ""
    return common.parent.name if common.name == ".git" else common.name.removesuffix(".git")


def repo_of(cwd):
    """The repo a session belongs to, so every worktree of one repo groups together."""
    if not cwd:
        return ""
    worktree = WORKTREE.search(cwd)
    if worktree:
        return worktree.group(1) or worktree.group(2)
    return from_git(cwd) or Path(cwd).name


def cached_repo(db, cwd):
    row = db.execute("SELECT repo FROM repos WHERE cwd=?", (cwd,)).fetchone()
    if row:
        return row[0]
    repo = repo_of(cwd)
    db.execute("INSERT OR REPLACE INTO repos VALUES(?,?)", (cwd, repo))
    return repo
