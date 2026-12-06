from collections import Counter
from datetime import date

import pytest
from fixtures import assistant, tool, user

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
