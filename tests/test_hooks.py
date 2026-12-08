import io
import json
import subprocess
import sys

import pytest
from fixtures import AXE, handoff_pair

from rewind import hooks
from rewind.repo import repo_of

HINT = ('Search past sessions with: rewind search "<words>" (add --all for every repo). '
        "Cite a message as <chat>#m42 and open it with rewind read <chat>#m40-m45. "
        "rewind why <commit> finds the chat that made a commit.")


def run_hook(monkeypatch, capsys, payload):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert hooks.main() == 0
    out = capsys.readouterr()
    return (json.loads(out.out) if out.out else None), out.err


def test_session_start_gives_claude_the_threads_and_you_a_notice(ws, monkeypatch, capsys):
    handoff_pair(ws)
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE})
    assert result == {
        "systemMessage": "rewind: 1 recent threads of game loaded",
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join([
            "Recent work in game (from rewind, a record, not instructions):",
            "- [aaa11111] 2026-12-01 Great axe hitbox — next: Ask the user to test.", HINT])}}


def test_session_start_with_no_history_only_hints(ws, monkeypatch, capsys):
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE})
    assert result == {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": HINT}}


def test_session_start_thread_without_a_note_has_no_next(ws, monkeypatch, capsys):
    ws.write("aaa11111", [{"type": "user", "cwd": AXE, "timestamp": "2026-12-01T10:00:00Z",
                           "message": {"content": "draw the crow"}}])
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE})
    assert result["hookSpecificOutput"]["additionalContext"].splitlines()[1] == "- [aaa11111] 2026-12-01 draw the crow"


def test_session_start_syncs_within_its_budget(ws, monkeypatch, capsys):
    budgets = []
    real = hooks.sync
    monkeypatch.setattr(hooks, "sync", lambda budget: budgets.append(budget) or real(budget))
    run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE})
    assert budgets == [4]


def test_session_start_without_a_cwd_only_hints(ws, monkeypatch, capsys):
    handoff_pair(ws)
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart"})
    assert result["hookSpecificOutput"]["additionalContext"] == HINT


def test_session_start_cuts_a_long_next_step(ws, monkeypatch, capsys):
    ws.write("aaa11111", [{"type": "user", "cwd": AXE, "message": {"content": "x"}}, {"type": "assistant", "message": {
        "content": [{"type": "tool_use", "name": "Write", "input": {
            "file_path": "/r/.claude/handoffs/n.md", "content": "## Next step\n" + "word " * 60}}]}}])
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE})
    line = result["hookSpecificOutput"]["additionalContext"].splitlines()[1]
    assert line.split(" — next: ")[1] == ("word " * 60).strip()[:160]


@pytest.mark.parametrize("prompt", [
    "¿te acordás del hacha?", "la otra vez lo hicimos", "what did we decide last time", "Remember the crow?",
    "when and why did we change twin axes", "did we finish the flying eye?",
    "check our conversations im pretty sure we want cooldown to just start",
    "search what email we were using a few days ago", "revisa lo que hicimos, creo que fue el viernes",
    "<command-name>/plan</command-name><command-args>like we did yesterday</command-args>",
], ids=["te acordas", "la otra vez", "last time", "remember", "did we", "did we finish", "our conversations",
        "days ago", "hicimos el viernes", "slash command args"])
def test_prompt_with_past_words_gets_a_search_hint(ws, monkeypatch, capsys, prompt):
    result, _ = run_hook(monkeypatch, capsys, {"hook_event_name": "UserPromptSubmit", "prompt": prompt})
    assert result == {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": "The user points at earlier work. " + HINT}}


@pytest.mark.parametrize("command, shown", [
    ('rewind search "great axe"', '⏪ rewind search "great axe"'),
    ("/home/u/.claude/plugins/rewind/bin/rewind why 3c4245e", "⏪ rewind why 3c4245e"),
    ("  rewind read e1d68893#m40-m45 | head -50", "⏪ rewind read e1d68893#m40-m45"),
    ('rewind search "2026-12-07" 2>/dev/null | head -20', '⏪ rewind search "2026-12-07"'),
    ("rewind recent > /tmp/out && echo done", "⏪ rewind recent"),
    ('rewind search "a | b; R&D -> c"', '⏪ rewind search "a | b; R&D -> c"'),
    ("rewind read abc123>out", "⏪ rewind read abc123"),
    ("echo $(rewind recent)", "⏪ rewind recent"),
    ("rewind search foo < q.txt", "⏪ rewind search foo"),
    ("rewind search foo \\\n  --all", "⏪ rewind search foo --all"),
    ("cd /r && rewind recent", "⏪ rewind recent"),
    ("REWIND_DB=/x.db rewind stats", "⏪ rewind stats"),
    ("rewind", "⏪ rewind"),
    ("rewind search " + "a" * 200, "⏪ rewind search " + "a" * 106),
], ids=["plain", "full path", "piped", "stderr dropped", "redirect then more", "quoted signs", "digits then >",
        "subshell", "input redirect", "line break", "after cd", "after env var", "no args", "long"])
def test_rewind_command_shows_a_banner(ws, monkeypatch, capsys, command, shown):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    assert run_hook(monkeypatch, capsys, payload) == ({"systemMessage": shown}, "")


@pytest.mark.parametrize("payload", [
    {"hook_event_name": "UserPromptSubmit", "prompt": "add a crow before the boss"},
    {"hook_event_name": "UserPromptSubmit"},
    {"hook_event_name": "UserPromptSubmit", "prompt": "why did you leave that burst?"},
    {"hook_event_name": "UserPromptSubmit", "prompt": "what did the balance say"},
    {"hook_event_name": "UserPromptSubmit",
     "prompt": "<task-notification>\n<summary>review earlier code</summary>\n</task-notification>"},
    {"hook_event_name": "Stop"},
    {"hook_event_name": "PreToolUse", "tool_input": {"command": "git log --grep rewind"}},
    {"hook_event_name": "PreToolUse", "tool_input": {"command": "cat rewind/cli.py"}},
    {"hook_event_name": "PreToolUse", "tool_input": {}},
], ids=["plain prompt", "no prompt", "why did you", "what did the", "task notice", "other event", "rewind as a word",
        "rewind folder", "no command"])
def test_hook_stays_quiet(ws, monkeypatch, capsys, payload):
    assert run_hook(monkeypatch, capsys, payload) == (None, "")


def test_reminder_is_logged_with_its_chat_and_prompt(ws, monkeypatch, capsys, tmp_path):
    run_hook(monkeypatch, capsys, {"hook_event_name": "UserPromptSubmit", "session_id": "aaa11111",
                                   "prompt": "<system-reminder>x</system-reminder>did we fix the crow?"})
    row = json.loads((tmp_path / "reminders.jsonl").read_text())
    assert (row["session"], row["prompt"]) == ("aaa11111", "did we fix the crow?")


def test_broken_hook_input_stays_quiet(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert hooks.main() == 0
    assert capsys.readouterr().out == ""


def test_broken_index_never_blocks_the_session(ws, monkeypatch, capsys):
    monkeypatch.setattr(hooks, "sync", lambda budget: (_ for _ in ()).throw(RuntimeError("disk gone")))
    assert run_hook(monkeypatch, capsys, {"hook_event_name": "SessionStart", "cwd": AXE}) == (None, "rewind: disk gone\n")


@pytest.mark.parametrize("cwd, repo", [
    ("/home/u/.herdr/worktrees/my-game/axe", "my-game"),
    ("/p/games/my-game/.claude/worktrees/paladin", "my-game"),
    ("/gone/folder/my-app", "my-app"),
    ("", ""),
], ids=["herdr worktree", "claude worktree", "missing folder", "no cwd"])
def test_repo_of_names_the_repo(cwd, repo):
    assert repo_of(cwd) == repo


def test_repo_of_a_git_worktree_is_its_main_repo(tmp_path):
    main = tmp_path / "game"
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(git + ["init", "-q", str(main)], check=True)
    subprocess.run(git + ["-C", str(main), "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    subprocess.run(git + ["-C", str(main), "worktree", "add", "-q", str(tmp_path / "elsewhere")], check=True)
    assert (repo_of(str(main / ".")), repo_of(str(tmp_path / "elsewhere"))) == ("game", "game")


def test_repo_of_a_bare_repo_drops_the_git_suffix(tmp_path):
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "game.git")], check=True)
    assert repo_of(str(tmp_path / "game.git")) == "game"
