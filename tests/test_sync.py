import json
import os

import pytest

from fixtures import AXE, NOTE, assistant, handoff_pair, text, tool, user

from rewind import sync as sync_module
from rewind.store import connect, db_path
from rewind.sync import sync, try_lock


def texts(db, session):
    return [r[0] for r in db.execute("SELECT text FROM messages WHERE session=? ORDER BY rowid", (session,))]


def card(db, session):
    row = db.execute("SELECT repo, cwd, branch, started, ended, title, first_prompt, files, prs FROM sessions "
                     "WHERE id=?", (session,)).fetchone()
    return row[:7] + (json.loads(row[7]), json.loads(row[8]))


def test_sync_stores_the_session_card(ws):
    handoff_pair(ws)
    assert card(sync(), "aaa11111") == (
        "game", AXE, "axe", "2026-12-01T10:00:00Z", "2026-12-01T10:00:02Z", "Great axe hitbox",
        "fix the great axe hitbox, it misses enemies", ["/r/.claude/handoffs/2026-12-01-axe.md"], ["me/game#7"])


def test_sync_stores_the_note_and_indexes_it_as_a_handoff_message(ws):
    handoff_pair(ws)
    db = sync()
    assert db.execute("SELECT name, session, text FROM notes").fetchall() == [
        ("2026-12-01-axe.md", "aaa11111", NOTE)]
    assert db.execute("SELECT role FROM messages WHERE text=?", (NOTE,)).fetchall() == [("handoff",)]


def test_sync_records_who_picked_up_the_note(ws):
    handoff_pair(ws)
    assert sync().execute("SELECT session, name FROM note_reads").fetchall() == [("bbb22222", "2026-12-01-axe.md")]


def test_sync_appended_lines_are_added_once(ws):
    handoff_pair(ws)
    sync()
    ws.write("bbb22222", [user("now the crow", ts="2026-12-01T13:00:00Z", cwd="")], mode="a")
    db = sync()
    assert texts(db, "bbb22222") == [
        "Read .claude/handoffs/2026-12-01-axe.md and continue.", "Continuing with the axe test.", "now the crow"]


def test_sync_appended_lines_keep_the_card_and_merge_files(ws):
    handoff_pair(ws)
    sync()
    ws.write("aaa11111", [{"type": "ai-title", "aiTitle": ""},
                          assistant([tool("Edit", file_path="/r/b.py")], ts="2026-12-01T11:00:00Z")], mode="a")
    repo, _, _, started, ended, title, _, files, _ = card(sync(), "aaa11111")
    assert (repo, started, ended, title, files) == (
        "game", "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z", "Great axe hitbox",
        ["/r/.claude/handoffs/2026-12-01-axe.md", "/r/b.py"])


def test_sync_rewritten_file_is_indexed_from_scratch(ws):
    handoff_pair(ws)
    sync()
    ws.write("aaa11111", [user("only this now", ts="2026-12-02T09:00:00Z")])
    db = sync()
    assert texts(db, "aaa11111") == ["only this now"]
    assert (db.execute("SELECT count(*) FROM notes").fetchone()[0], card(db, "aaa11111")[5]) == (0, "")


def test_sync_shorter_file_with_same_head_is_reindexed(ws):
    path = big_chat(ws)
    ws.write("big00000", [user("two")], mode="a")
    sync()
    with open(path, "rb+") as f:
        f.truncate(len(f.readline()))
    assert texts(sync(), "big00000") == ["crow " + "y" * 5000]


def test_sync_partial_last_line_waits_for_its_end(ws):
    path = ws.write("ccc33333", [user("half")])
    with open(path, "a") as f:
        f.write(json.dumps(user("finished"))[:-5])
    db = sync()
    assert texts(db, "ccc33333") == ["half"]
    with open(path, "a") as f:
        f.write(json.dumps(user("finished"))[-5:] + "\n")
    assert texts(sync(), "ccc33333") == ["half", "finished"]


def test_sync_unchanged_file_is_not_parsed_again(ws, monkeypatch):
    handoff_pair(ws)
    sync()
    monkeypatch.setattr(sync_module, "parse_lines", lambda lines: (_ for _ in ()).throw(AssertionError))
    sync()


def test_sync_file_with_no_cwd_yet_is_left_for_later(ws):
    ws.write("ccc33333", [{"type": "mode", "mode": "normal"}])
    db = sync()
    assert db.execute("SELECT count(*) FROM files").fetchone()[0] == 0


def test_sync_skips_tmp_folders_and_subagent_transcripts(ws):
    ws.write("ccc33333", [user("from a self test")], slug="-tmp-selftest")
    ws.write("agent-1", [user("from a subagent")], slug="-home-u-game/ccc33333/subagents")
    assert sync().execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_sync_stops_at_the_budget_newest_first(ws, monkeypatch):
    old = ws.write("old00000", [user("old")])
    ws.write("new00000", [user("new")])
    os.utime(old, (1, 1))
    clock = iter([0, 0, 5])
    monkeypatch.setattr(sync_module.time, "monotonic", lambda: next(clock))
    assert [r[0] for r in sync(budget_seconds=4).execute("SELECT id FROM sessions")] == ["new00000"]


def test_sync_skips_when_another_sync_holds_the_lock(ws):
    ws.write("ccc33333", [user("waiting")])
    connect()
    with open(db_path().with_suffix(".lock"), "w") as held:
        assert try_lock(held)
        db = sync()
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_assistant_reply_alone_still_indexes_the_chat(ws):
    ws.write("eee55555", [assistant([text("lonely reply")]), user("q", cwd="/x")])
    assert texts(sync(), "eee55555") == ["lonely reply", "q"]


def big_chat(ws, session="big00000"):
    """Over 4 KB, so an append leaves the head hash alone and sync reads only the tail."""
    return ws.write(session, [user("crow " + "y" * 5000), assistant([tool("Edit", file_path="/r/a.py")]),
                              {"type": "pr-link", "prNumber": 1, "prRepository": "me/game"}])


def test_sync_append_parses_only_the_new_lines_and_keeps_the_card(ws, monkeypatch):
    big_chat(ws)
    sync()
    seen = []
    real = sync_module.parse_lines
    monkeypatch.setattr(sync_module, "parse_lines", lambda lines: seen.append(lines) or real(lines))
    ws.write("big00000", [{"type": "system"}, assistant([tool("Edit", file_path="/r/b.py")], ts="T9"),
                          {"type": "pr-link", "prNumber": 2, "prRepository": "me/game"}], mode="a")
    db = sync()
    repo, cwd, _, _, ended, _, _, files, prs = card(db, "big00000")
    assert (len(seen[0]), repo, cwd, ended, files, prs) == (
        3, "game", AXE, "T9", ["/r/a.py", "/r/b.py"], ["me/game#1", "me/game#2"])


def test_sync_append_after_a_partial_line_resumes_at_its_start(ws):
    path = big_chat(ws)
    with open(path, "a") as f:
        f.write(json.dumps(user("finished"))[:-5])
    sync()
    with open(path, "a") as f:
        f.write(json.dumps(user("finished"))[-5:] + "\n")
    assert texts(sync(), "big00000")[-1] == "finished"


def test_sync_invalid_utf8_bytes_do_not_stop_the_sync(ws):
    path = ws.write("ccc33333", [user("before")])
    with open(path, "ab") as f:
        f.write(b'{"type": "user", "cwd": "/x", "message": {"content": "caf\xe9"}}\n')
    assert texts(sync(), "ccc33333") == ["before", "caf�"]


def test_repo_is_looked_up_once_per_folder(ws, monkeypatch):
    calls = []
    monkeypatch.setattr("rewind.repo.repo_of", lambda cwd: calls.append(cwd) or "game")
    ws.write("aaa00000", [user("a")])
    ws.write("bbb00000", [user("b")])
    sync()
    assert calls == [AXE]


@pytest.mark.skipif(os.name == "nt", reason="Windows needs admin rights for a symlink")
def test_sync_skips_a_transcript_deleted_mid_sync(ws):
    ws.write("aaa00000", [user("kept")])
    (ws.projects / ws.SLUG / "gone0000.jsonl").symlink_to(ws.projects / "missing.jsonl")
    assert texts(sync(), "aaa00000") == ["kept"]
