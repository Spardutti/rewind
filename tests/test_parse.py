import json

import pytest
from fixtures import NOTE, assistant, text, tool, tool_result, user

from rewind.parse import parse_lines


def parse(*records):
    return parse_lines([json.dumps(r) for r in records])


def test_parse_user_text_becomes_a_user_message():
    chunk = parse(user("fix the axe", ts="2026-12-01T10:00:00Z"))
    assert chunk.messages == [("2026-12-01T10:00:00Z", "user", "fix the axe")]


def test_parse_user_block_list_keeps_only_text_blocks():
    content = [{"type": "image", "source": {}}, text("<system-reminder>x</system-reminder>"), text("look at this")]
    chunk = parse(user(content))
    assert [m[2] for m in chunk.messages] == ["look at this"]


def test_parse_meta_user_record_is_skipped():
    assert parse(user("injected", isMeta=True)).messages == []


def test_parse_tool_result_is_skipped():
    assert parse(tool_result()).messages == []


def test_parse_sidechain_record_is_skipped():
    assert parse(user("subagent talk", isSidechain=True)).messages == []


def test_parse_first_prompt_is_the_first_user_text_flattened_and_capped():
    chunk = parse(user("a\n\nb" + "x" * 300), user("second"))
    assert chunk.first_prompt == ("a b" + "x" * 300)[:200]


def test_parse_reminder_only_text_is_dropped():
    chunk = parse(user("<system-reminder>\nrules\n</system-reminder>"), user("real"))
    assert (chunk.first_prompt, len(chunk.messages)) == ("real", 1)


def test_parse_assistant_text_and_bash_command_are_kept_thinking_is_not():
    chunk = parse(assistant([{"type": "thinking", "thinking": "hmm"}, text("done"),
                             tool("Bash", command="ls -la")], ts="T1"))
    assert chunk.messages == [("T1", "assistant", "done"), ("T1", "command", "ls -la")]


def test_parse_bash_command_is_capped_at_500_chars():
    chunk = parse(assistant([tool("Bash", command="x" * 600)]))
    assert chunk.messages[0][2] == "x" * 500


@pytest.mark.parametrize("name, key", [
    ("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path"),
], ids=["write", "edit", "multiedit", "notebook"])
def test_parse_edit_tools_record_the_file(name, key):
    assert parse(assistant([tool(name, **{key: "/r/a.py"})])).files == {"/r/a.py"}


@pytest.mark.parametrize("odd", [
    {"type": "user"}, {"type": "user", "message": None}, {"type": "assistant", "message": {"content": None}},
    {"type": "assistant", "message": {"content": ["not a block"]}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": "x"}]}},
    {"type": "assistant", "message": {"content": [tool("Write", file_path="/r/.claude/handoffs/n.md", content=None)]}},
], ids=["no message", "null message", "null content", "string block", "string input", "null note"])
def test_parse_odd_record_is_skipped_and_the_rest_kept(odd):
    chunk = parse(odd, user("after"))
    assert [m[2] for m in chunk.messages] == ["after"]


def test_parse_edit_without_a_path_records_nothing():
    assert parse(assistant([tool("Edit", old_string="x")])).files == set()


def test_parse_command_of_another_tool_is_not_kept():
    assert parse(assistant([tool("PowerShell", command="dir")])).messages == []


def test_parse_read_tool_does_not_count_as_a_touched_file():
    assert parse(assistant([tool("Read", file_path="/r/a.py")])).files == set()


def test_parse_write_to_a_handoff_stores_the_note():
    chunk = parse(assistant([tool("Write", file_path="/r/.claude/handoffs/2026-12-01-axe.md", content=NOTE)]))
    assert chunk.notes_written == {"2026-12-01-axe.md": NOTE}


def test_parse_edit_to_a_handoff_is_not_a_new_note():
    chunk = parse(assistant([tool("Edit", file_path="/r/.claude/handoffs/a.md", old_string="x")]))
    assert chunk.notes_written == {}


def test_parse_write_elsewhere_is_not_a_note():
    assert parse(assistant([tool("Write", file_path="/r/notes.md", content="x")])).notes_written == {}


@pytest.mark.parametrize("record", [
    user("Read .claude/handoffs/2026-12-01-axe.md and continue."),
    assistant([tool("Read", file_path="/r/.claude/handoffs/2026-12-01-axe.md")]),
], ids=["pasted line", "claude opened it"])
def test_parse_handoff_pickup_is_recorded(record):
    assert parse(record).notes_read == {"2026-12-01-axe.md"}


def test_parse_last_ai_title_wins():
    chunk = parse({"type": "ai-title", "aiTitle": "First"}, {"type": "ai-title", "aiTitle": "Second"})
    assert chunk.title == "Second"


@pytest.mark.parametrize("later", [{"aiTitle": ""}, {}], ids=["empty", "missing"])
def test_parse_blank_ai_title_keeps_the_previous_one(later):
    chunk = parse({"type": "ai-title", "aiTitle": "First"}, {"type": "ai-title", **later})
    assert chunk.title == "First"


def test_parse_pr_link_is_recorded_as_repo_and_number():
    chunk = parse({"type": "pr-link", "prNumber": 7, "prRepository": "me/game"}, {"type": "pr-link"})
    assert chunk.prs == {"me/game#7"}


def test_parse_keeps_first_and_last_timestamp_cwd_and_branch():
    chunk = parse(user("a", ts="T1", cwd="/one"), {"type": "system", "timestamp": "T2"},
                  user("b", ts="T3", cwd="/two"))
    assert (chunk.first_ts, chunk.last_ts, chunk.cwd, chunk.branch) == ("T1", "T3", "/two", "axe")


def test_parse_record_without_cwd_keeps_the_last_one():
    assert parse(user("a", cwd="/one"), {"type": "system"}).cwd == "/one"


def test_parse_broken_and_non_object_lines_are_skipped():
    chunk = parse_lines(["{not json", "[1, 2]", json.dumps(user("ok"))])
    assert [m[2] for m in chunk.messages] == ["ok"]


@pytest.mark.parametrize("secret", [
    "sk-ant-api03-abcdefghijklmnopqrst", "ghp_abcdefghijklmnopqrstuvwx", "github_pat_abcdefghijklmnopqrstuv",
    "AKIAABCDEFGHIJKLMNOP", "xoxb-1234567890-abc", "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4",
], ids=["anthropic", "github", "github pat", "aws", "slack", "jwt"])
def test_parse_secret_is_redacted(secret):
    assert parse(user(f"key {secret} end")).messages[0][2] == "key [REDACTED] end"
