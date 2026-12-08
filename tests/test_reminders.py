import json
from datetime import date, datetime, timezone

import pytest
from fixtures import unix_only, user
from test_stats import TODAY, ran

from rewind import stats
from rewind.sync import sync


def remind(session, prompt, hour):
    stats.log_reminder(session, prompt, datetime(2026, 12, 7, hour, tzinfo=timezone.utc))


def test_reminders_count_those_rewind_followed_in_the_same_chat(ws):
    ran(ws, "aaa00000", "2026-12-07T10:05:00Z", "rewind search crow")
    ran(ws, "bbb00000", "2026-12-07T08:00:00Z", "rewind search axe")
    remind("aaa00000", "did we fix the crow?", 10)
    remind("bbb00000", "did we fix the axe?", 9)
    remind("ccc00000", "did we ship?", 11)
    assert stats.reminders(sync(), 7, TODAY) == (3, 1, [("2026-12-07", "did we ship?"), ("2026-12-07", "did we fix the axe?")])


def test_reminders_without_a_log_are_empty(ws):
    assert stats.reminders(sync(), 7, TODAY) == (0, 0, [])


def test_reminders_keep_only_the_window(ws):
    stats.log_reminder("aaa00000", "old", datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc))
    stats.log_reminder("aaa00000", "edge", datetime(2026, 12, 2, tzinfo=timezone.utc))
    assert stats.reminders(sync(), 6, TODAY) == (1, 0, [("2026-12-02", "edge")])


def logged_prompt(tmp_path):
    return json.loads((tmp_path / "reminders.jsonl").read_text())["prompt"]


@unix_only
def test_reminder_log_is_private(ws, tmp_path):
    remind("aaa00000", "did we?", 10)
    assert oct((tmp_path / "reminders.jsonl").stat().st_mode & 0o777) == "0o600"


def test_reminder_log_redacts_secrets(ws, tmp_path):
    remind("aaa00000", "token sk-" + "a" * 30 + " here", 10)
    assert logged_prompt(tmp_path) == "token [REDACTED] here"


@pytest.mark.parametrize("length, kept", [(120, 120), (121, 120)], ids=["at the limit", "one past"])
def test_reminder_log_cuts_the_prompt_at_120(ws, tmp_path, length, kept):
    remind("aaa00000", "x" * length, 10)
    assert logged_prompt(tmp_path) == "x" * kept


def test_lines_list_the_reminders_rewind_did_not_follow(ws):
    ran(ws, "aaa00000", "2026-12-07T10:05:00Z", "rewind search crow")
    remind("aaa00000", "did we fix the crow?", 10)
    remind("bbb00000", "did we ship?", 11)
    assert stats.lines(sync(), 7, TODAY)[-2:] == ["Reminders: 2, rewind ran after: 1", '  2026-12-07  "did we ship?"']


def test_lines_show_at_most_ten_ignored_reminders(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    for i in range(12):
        stats.log_reminder("zzz", f"q{i}", datetime(2026, 12, 7, 10, i, tzinfo=timezone.utc))
    out = stats.lines(sync(), 7, TODAY)
    assert out[-11:] == ["Reminders: 12, rewind ran after: 0"] + [f'  2026-12-07  "q{i}"' for i in range(11, 1, -1)]


def test_lines_show_reminders_even_without_rewind_use(ws):
    ws.write("zzz00000", [user("y")])
    remind("aaa00000", "did we ship?", 10)
    assert stats.lines(sync(), 7, TODAY) == [
        "No rewind use in the last 7 days.", "Reminders: 1, rewind ran after: 0", '  2026-12-07  "did we ship?"']


@pytest.mark.parametrize("minute, followed", [(10, 1), (11, 0)], ids=["within 10 minutes", "later"])
def test_reminder_counts_rewind_only_soon_after(ws, minute, followed):
    ran(ws, "aaa00000", f"2026-12-07T10:{minute:02d}:00Z", "rewind search crow")
    remind("aaa00000", "did we fix the crow?", 10)
    assert stats.reminders(sync(), 7, TODAY)[1] == followed


def test_reminder_log_makes_its_folder(ws, monkeypatch, tmp_path):
    monkeypatch.setenv("REWIND_DB", str(tmp_path / "new" / "deeper" / "rewind.db"))
    remind("aaa00000", "did we?", 10)
    assert (tmp_path / "new" / "deeper" / "reminders.jsonl").exists()


def test_reminder_without_a_chat_is_not_logged(ws, tmp_path):
    remind(None, "did we?", 10)
    assert not (tmp_path / "reminders.jsonl").exists()


def test_broken_log_lines_are_skipped(ws, tmp_path):
    remind("aaa00000", "did we?", 10)
    with open(tmp_path / "reminders.jsonl", "a") as f:
        f.write('{"ts": "2026-12-07T10:0\n{"session": "no ts"}\n')
    remind("bbb00000", "did we too?", 11)
    stats.log_search("crow", "game", 0, datetime(2026, 12, 7, tzinfo=timezone.utc))
    with open(tmp_path / "searches.jsonl", "a") as f:
        f.write("not json\n")
    assert (stats.reminders(sync(), 7, TODAY)[0], stats.searches(7, TODAY)[0]) == (2, 1)


def test_lines_use_the_given_day_for_every_section(ws):
    ran(ws, "aaa00000", "2026-01-01T10:00:00Z", "rewind search crow")
    stats.log_search("crow", "game", 0, datetime(2026, 1, 1, 10, tzinfo=timezone.utc))
    stats.log_reminder("bbb00000", "did we ship?", datetime(2026, 1, 1, 11, tzinfo=timezone.utc))
    assert stats.lines(sync(), 1, date(2026, 1, 1)) == [
        "rewind use by Claude, last 1 days:",
        "2026-01-01  search 1  read 0  why 0  show 0  recent 0  in 1 chats",
        "Index: 1 chats.",
        "Searches: 1, no match: 1",
        '  2026-01-01  game  "crow"',
        "Reminders: 1, rewind ran after: 0",
        '  2026-01-01  "did we ship?"',
    ]
