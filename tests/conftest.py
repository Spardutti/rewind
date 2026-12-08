import io
import json
from contextlib import redirect_stdout
from unittest import mock

import pytest

from rewind.cli import main


class Workspace:
    """A fake ~/.claude/projects for one test."""

    def __init__(self, projects):
        self.projects = projects

    SLUG = "-home-u--herdr-worktrees-game-axe"

    def write(self, session, records, slug=SLUG, mode="w"):
        folder = self.projects / slug
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{session}.jsonl", mode) as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")
        return folder / f"{session}.jsonl"


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("REWIND_PROJECTS", str(tmp_path / "projects"))
    monkeypatch.setenv("REWIND_DB", str(tmp_path / "rewind.db"))
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    return Workspace(tmp_path / "projects")


@pytest.fixture
def cli():
    def run(*argv, repo="game"):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("rewind.cli.repo_of", return_value=repo):
            main(list(argv))
        return out.getvalue()
    return run
