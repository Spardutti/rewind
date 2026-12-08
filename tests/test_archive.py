import gzip
import json
import os
import sqlite3
import stat

from fixtures import NOTE, assistant, handoff_pair, text, tool, tool_result, unix_only, user

from rewind import archive
from rewind.search import search
from rewind.store import db_path
from rewind.sync import sync

NOTE_PATH = "/r/.claude/handoffs/2026-12-01-axe.md"


def archived(session):
    with gzip.open(archive.folder() / f"{session}.jsonl.gz", "rt") as f:
        return [json.loads(line) for line in f]


def force_rebuild():
    db = sqlite3.connect(db_path())
    db.execute("PRAGMA user_version=0")
    db.commit()


def test_archive_keeps_only_what_rewind_reads(ws):
    ws.write("aaa00000", [
        user("fix it", ts="T1"), tool_result(), {"type": "attachment", "attachment": {}},
        assistant([{"type": "thinking", "thinking": "hmm"}, text("done"),
                   tool("Edit", file_path="/r/a.py", old_string="x" * 900, new_string="y"),
                   tool("Edit", file_path=NOTE_PATH, old_string="a", new_string="b"),
                   tool("Write", file_path=NOTE_PATH, content=NOTE), tool("Bash", command="ls", timeout=5)], ts="T2"),
        user("subagent", isSidechain=True), {"type": "ai-title", "aiTitle": "Fix"},
    ])
    sync()
    assert archived("aaa00000") == [
        {"type": "user", "timestamp": "T1", "cwd": user("")["cwd"], "gitBranch": "axe",
         "message": {"content": "fix it"}},
        {"type": "assistant", "timestamp": "T2", "message": {"content": [
            text("done"), {"type": "tool_use", "name": "Edit", "input": {"file_path": "/r/a.py"}},
            {"type": "tool_use", "name": "Edit", "input": {"file_path": NOTE_PATH}},
            {"type": "tool_use", "name": "Write", "input": {"file_path": NOTE_PATH, "content": NOTE}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}},
        {"type": "ai-title", "aiTitle": "Fix"},
    ]


def test_archive_redacts_secrets(ws):
    ws.write("aaa00000", [user("token ghp_abcdefghijklmnopqrstuvwxyz1234 here")])
    sync()
    assert archived("aaa00000")[0]["message"]["content"] == "token [REDACTED] here"


def test_archive_appends_new_lines_and_restarts_on_rewrite(ws):
    ws.write("aaa00000", [user("one " + "y" * 5000)])
    sync()
    ws.write("aaa00000", [user("two")], mode="a")
    sync()
    appended = [r["message"]["content"][:3] for r in archived("aaa00000")]
    ws.write("aaa00000", [user("fresh")])
    sync()
    assert (appended, [r["message"]["content"] for r in archived("aaa00000")]) == (["one", "two"], ["fresh"])


def test_deleted_chat_survives_a_rebuild(ws):
    handoff_pair(ws)
    sync()
    (ws.projects / ws.SLUG / "aaa11111.jsonl").unlink()
    force_rebuild()
    (thread, _), = search(sync(), "hitbox")
    assert (thread.sessions, thread.title, thread.prs) == (["aaa11111", "bbb22222"], "Great axe hitbox", {"me/game#7"})


def test_archived_chat_is_indexed_once(ws):
    ws.write("aaa00000", [user("crow")])
    sync()
    (ws.projects / ws.SLUG / "aaa00000.jsonl").unlink()
    sync()
    db = sync()
    assert db.execute("SELECT count(*) FROM messages WHERE session='aaa00000'").fetchone()[0] == 1


def test_live_transcript_wins_over_its_archive(ws):
    ws.write("aaa00000", [user("crow")])
    sync()
    db = sync()
    assert db.execute("SELECT count(*) FROM messages WHERE session='aaa00000'").fetchone()[0] == 1


def test_odd_blocks_are_left_out_of_the_archive():
    rec = assistant(["not a block", {"type": "tool_use", "name": "Bash", "input": "x"}])
    assert archive.slim(rec) == {"type": "assistant", "timestamp": rec["timestamp"],
                                 "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}


def test_record_with_nothing_to_keep_is_not_archived():
    assert [archive.slim(r) for r in (tool_result(), user("x", isSidechain=True), {"type": "system"})] == [
        None, None, None]


def test_record_with_a_null_message_does_not_stop_the_archive(ws):
    ws.write("aaa00000", [{"type": "user", "cwd": "/x", "message": None}, user("after", ts="T1")])
    sync()
    assert [r["message"]["content"] for r in archived("aaa00000")] == ["after"]


@unix_only
def test_archive_folder_is_private(ws):
    ws.write("aaa00000", [user("crow")])
    sync()
    assert stat.S_IMODE(os.stat(archive.folder()).st_mode) == 0o700
