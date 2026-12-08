from collections import Counter
import json
from datetime import date, datetime, timezone

import pytest
from fixtures import assistant, handoff_pair, tool, user

from rewind import stats
from rewind.sync import sync

TODAY = date(2026, 12, 7)


def ran(ws, session, ts, *commands):
    ws.write(session, [user("x", ts=ts)] + [assistant([tool("Bash", command=c)], ts=ts) for c in commands],
             slug=session)


def test_usage_counts_each_command_per_day_and_the_chats(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", 'rewind search "crow" | head', "rewind read a#m1-m3; rewind why abc")
    ran(ws, "bbb00000", "2026-12-07T11:00:00Z", "cd x && rewind search boss")
    ran(ws, "ccc00000", "2026-12-06T09:00:00Z", "(rewind show a1)", "rewind recent")
    assert stats.usage(sync(), 7, TODAY) == [
        ("2026-12-07", Counter(search=2, read=1, why=1), 2),
        ("2026-12-06", Counter(show=1, recent=1), 1),
    ]


@pytest.mark.parametrize("command", [
    "./bin/rewind search crow", "~/projects/personal/rewind/bin/rewind recent", "rewind sync", 'grep -n "rewind search" README.md',
    "echo rewindsearch", "myrewind search x",
], ids=["dev launcher", "full path", "sync", "grep for it", "no space", "longer word"])
def test_usage_ignores_what_is_not_claude_using_it(ws, command):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", command)
    assert stats.usage(sync(), 7, TODAY) == []


def test_usage_keeps_only_the_window(ws):
    ran(ws, "aaa00000", "2026-12-01T23:59:00Z", "rewind search old")
    ran(ws, "bbb00000", "2026-12-02T00:00:00Z", "rewind search edge")
    assert [day for day, _, _ in stats.usage(sync(), 6, TODAY)] == ["2026-12-02"]


def test_lines_print_a_row_per_day_and_the_index_size(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    ws.write("zzz00000", [user("y")])
    assert stats.lines(sync(), 7, TODAY) == [
        "rewind use by Claude, last 7 days:",
        "2026-12-07  search 1  read 0  why 0  show 0  recent 0  in 1 chats",
        "Index: 2 chats.",
    ]


def test_lines_without_use_say_so(ws):
    assert stats.lines(sync(), 3, TODAY) == ["No rewind use in the last 3 days."]


def test_stats_command_prints_the_report(ws, cli):
    assert cli("stats", "--days", "2").startswith("No rewind use in the last 2 days.")


def test_stats_command_prints_every_line_for_recent_use(ws, cli):
    ran(ws, "aaa00000", f"{date.today().isoformat()}T10:00:00Z", "rewind why abc")
    assert cli("stats").splitlines() == [
        "rewind use by Claude, last 7 days:",
        f"{date.today().isoformat()}  search 0  read 0  why 1  show 0  recent 0  in 1 chats",
        "Index: 1 chats.",
    ]


def logged(tmp_path):
    return [json.loads(line) for line in (tmp_path / "searches.jsonl").read_text().splitlines()]


def test_search_logs_the_words_repo_and_hit_count(ws, cli, tmp_path):
    handoff_pair(ws)
    cli("search", "hitbox")
    cli("search", "nothing", "--all")
    assert [(r["query"], r["repo"], r["hits"]) for r in logged(tmp_path)] == [("hitbox", "game", 1), ("nothing", "", 0)]
    assert oct((tmp_path / "searches.jsonl").stat().st_mode & 0o777) == "0o600"


def test_misses_lists_empty_searches_in_the_window_newest_first(ws):
    stats.log_search("old", "game", 0, datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc))
    stats.log_search("edge", "game", 0, datetime(2026, 12, 2, 0, 0, tzinfo=timezone.utc))
    stats.log_search("found", "game", 3, datetime(2026, 12, 6, tzinfo=timezone.utc))
    stats.log_search("crow", "", 0, datetime(2026, 12, 7, tzinfo=timezone.utc))
    assert stats.searches(6, TODAY) == (3, [("2026-12-07", "", "crow"), ("2026-12-02", "game", "edge")])


def test_searches_without_a_log_are_empty(ws):
    assert stats.searches(7, TODAY) == (0, [])


def test_lines_list_the_searches_that_missed(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    stats.log_search("crow", "game", 0, datetime(2026, 12, 7, 10, tzinfo=timezone.utc))
    stats.log_search("axe", "game", 2, datetime(2026, 12, 7, 11, tzinfo=timezone.utc))
    assert stats.lines(sync(), 7, TODAY)[-3:] == [
        "Index: 1 chats.",
        "Searches: 2, no match: 1",
        '  2026-12-07  game  "crow"',
    ]


def test_lines_name_an_all_repo_miss_as_all(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    stats.log_search("crow", "", 0, datetime(2026, 12, 7, 10, tzinfo=timezone.utc))
    assert stats.lines(sync(), 7, TODAY)[-1] == '  2026-12-07  all  "crow"'


def test_lines_show_at_most_ten_misses(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    for i in range(12):
        stats.log_search(f"q{i}", "game", 0, datetime(2026, 12, 7, 10, i, tzinfo=timezone.utc))
    out = stats.lines(sync(), 7, TODAY)
    assert out[-11:] == ["Searches: 12, no match: 12"] + [f'  2026-12-07  game  "q{i}"' for i in range(11, 1, -1)]


def remind(session, prompt, hour):
    stats.log_reminder(session, prompt, datetime(2026, 12, 7, hour, tzinfo=timezone.utc))


def test_reminders_count_those_rewind_followed_in_the_same_chat(ws):
    ran(ws, "aaa00000", "2026-12-07T10:30:00Z", "rewind search crow")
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
    ran(ws, "aaa00000", "2026-12-07T10:30:00Z", "rewind search crow")
    remind("aaa00000", "did we fix the crow?", 10)
    remind("bbb00000", "did we ship?", 11)
    assert stats.lines(sync(), 7, TODAY)[-2:] == ["Reminders: 2, rewind ran after: 1", '  2026-12-07  "did we ship?"']


def test_lines_show_at_most_ten_ignored_reminders(ws):
    ran(ws, "aaa00000", "2026-12-07T10:00:00Z", "rewind search crow")
    for i in range(12):
        stats.log_reminder("zzz", f"q{i}", datetime(2026, 12, 7, 10, i, tzinfo=timezone.utc))
    out = stats.lines(sync(), 7, TODAY)
    assert out[-11:] == ["Reminders: 12, rewind ran after: 0"] + [f'  2026-12-07  "q{i}"' for i in range(11, 1, -1)]
