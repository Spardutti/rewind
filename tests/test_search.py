from fixtures import assistant, handoff_pair, text, tool, user

from rewind.search import around, find_session, fts_query, recent, search
from rewind.sync import sync
from rewind.threads import next_step, note_sections


def chat(ws, session, *texts_, ts="2026-12-02T09:00:00Z", cwd="/home/u/.herdr/worktrees/game/x", title=""):
    records = [user(t, ts=ts, cwd=cwd) for t in texts_]
    ws.write(session, records + ([{"type": "ai-title", "aiTitle": title}] if title else []), slug=session)


def ids(results):
    return [thread.id for thread, _ in results]


def test_search_handoff_chain_is_one_thread(ws):
    handoff_pair(ws)
    (thread, _), = search(sync(), "axe")
    assert (thread.sessions, thread.title, thread.prs) == (["aaa11111", "bbb22222"], "Great axe hitbox", {"me/game#7"})


def test_search_note_opened_later_joins_the_same_thread(ws):
    handoff_pair(ws)
    ws.write("ggg77777", [user("hi", ts="2026-12-02T09:00:00Z"), assistant(
        [tool("Read", file_path="/r/.claude/handoffs/2026-12-01-axe.md")], ts="2026-12-02T09:00:01Z")])
    assert search(sync(), "axe")[0][0].sessions == ["aaa11111", "bbb22222", "ggg77777"]


def test_search_same_note_name_in_two_repos_stays_apart(ws):
    write = lambda sid, cwd, ts: ws.write(sid, [user("crow", ts=ts, cwd=cwd), assistant(
        [tool("Write", file_path="/r/.claude/handoffs/plan.md", content="crow")], ts=ts)], slug=sid)
    write("aaa00000", "/home/u/.herdr/worktrees/game/x", "2026-12-01T09:00:00Z")
    chat(ws, "bbb00000", "Read .claude/handoffs/plan.md and continue.", ts="2026-12-02T09:00:00Z")
    write("ccc00000", "/home/u/.herdr/worktrees/shop/x", "2026-12-03T09:00:00Z")
    assert sorted(t.sessions for t, _ in search(sync(), "crow")) == [["aaa00000", "bbb00000"], ["ccc00000"]]


def test_search_hit_cut_keeps_a_strong_note_behind_many_commands(ws):
    noise = [tool("Bash", command=f"echo crow {n}") for n in range(320)]
    ws.write("aaa00000", [user("x", ts="2026-12-01T09:00:00Z"), assistant(noise)], slug="a")
    ws.write("bbb00000", [user("y", ts="2026-12-02T09:00:00Z"), assistant(
        [tool("Write", file_path="/r/.claude/handoffs/n.md", content="the crow " + "plan word " * 6)])],
        slug="b")
    assert sorted(ids(search(sync(), "crow"))) == ["aaa00000", "bbb00000"]


def test_search_writer_reading_its_own_note_is_not_a_link(ws):
    ws.write("aaa11111", [user("x"), assistant([tool("Write", file_path="/r/.claude/handoffs/n.md", content="axe"),
                                                tool("Read", file_path="/r/.claude/handoffs/n.md")])])
    assert search(sync(), "axe")[0][0].sessions == ["aaa11111"]


def test_search_filters_by_repo(ws):
    handoff_pair(ws)
    chat(ws, "ccc33333", "axe in another repo", cwd="/home/u/.herdr/worktrees/other/x")
    assert (ids(search(sync(), "axe", repo="other")), sorted(ids(search(sync(), "axe")))) == (
        ["ccc33333"], ["aaa11111", "ccc33333"])


def test_search_skips_tool_output(ws):
    handoff_pair(ws)
    assert search(sync(), "zebra") == []


def test_search_matches_camel_case_parts(ws):
    handoff_pair(ws)
    assert ids(search(sync(), "detector")) == ["aaa11111"]


def test_search_with_no_words_finds_nothing(ws):
    handoff_pair(ws)
    assert search(sync(), "  ¿? ") == []


def test_search_title_match_breaks_an_even_text_match(ws):
    chat(ws, "bbb00000", "we drew a crow today", title="Shop menu", ts="2026-12-09T09:00:00Z")
    chat(ws, "aaa00000", "we drew a crow today", title="Crow")
    assert ids(search(sync(), "crow")) == ["aaa00000", "bbb00000"]


def test_search_ranks_more_matching_words_first(ws):
    chat(ws, "aaa00000", "the crow", ts="2026-12-09T09:00:00Z", title="Chat")
    chat(ws, "bbb00000", "the crow boss fight", ts="2026-12-01T09:00:00Z", title="Chat")
    chat(ws, "ccc00000", "the crow boss", ts="2026-12-05T09:00:00Z", title="Chat")
    assert ids(search(sync(), "crow boss fight")) == ["bbb00000", "ccc00000", "aaa00000"]


def test_search_ranks_your_words_above_a_command(ws):
    ws.write("bbb00000", [user("x", cwd="/g/game"), assistant([tool("Bash", command="grep crow")])], slug="a")
    chat(ws, "aaa00000", "grep crow", cwd="/g/game")
    assert ids(search(sync(), "grep crow")) == ["aaa00000", "bbb00000"]


def test_search_returns_at_most_five_threads(ws):
    for n in range(7):
        chat(ws, f"s{n}000000", "crow")
    assert len(search(sync(), "crow")) == 5


def test_search_snippets_prefer_your_words_and_stop_at_two(ws):
    ws.write("aaa00000", [assistant([tool("Bash", command="crow one")]), user("crow two"), user("crow three"),
                          assistant([text("crow four")])])
    (_, snippets), = search(sync(), "crow")
    assert [hit[1:] for hit in snippets] == [(2, "[crow] two"), (3, "[crow] three")]


def test_fts_query_quotes_each_word_and_ors_them():
    assert fts_query("great-axe hit") == '"great" OR "axe" OR "hit"'


def test_find_session_needs_a_unique_prefix(ws):
    chat(ws, "abc11111", "a")
    chat(ws, "abc22222", "b")
    db = sync()
    assert (find_session(db, "abc1"), find_session(db, "abc"), find_session(db, "zzz")) == ("abc11111", None, None)


def test_around_returns_neighbours_of_each_hit_in_order(ws):
    chat(ws, "aaa00000", *[f"line {n}" for n in range(9)])
    rows = around(sync(), "aaa00000", "line 4", width=2)
    assert [r[3] for r in rows] == ["line 2", "line 3", "line 4", "line 5", "line 6"]


def test_around_prefers_the_exact_phrase(ws):
    chat(ws, "aaa00000", "two big axes", "the two axes", "nothing")
    assert [r[3] for r in around(sync(), "aaa00000", "two axes", width=0)] == ["the two axes"]


def test_around_falls_back_to_all_words(ws):
    chat(ws, "aaa00000", "axes come in two", "two only", "axes only")
    assert [r[3] for r in around(sync(), "aaa00000", "two axes", width=0)] == ["axes come in two"]


def test_around_stops_after_the_limit(ws):
    chat(ws, "aaa00000", *["crow"] * 10)
    assert len(around(sync(), "aaa00000", "crow", width=1, limit=2)) == 6


def test_recent_lists_latest_threads_of_the_repo(ws):
    for n, day in enumerate(["01", "03", "02", "04"]):
        chat(ws, f"s{n}000000", "x", ts=f"2026-12-{day}T09:00:00Z")
    chat(ws, "zzz00000", "x", ts="2026-12-09T09:00:00Z", cwd="/home/u/.herdr/worktrees/other/x")
    assert [t.id for t in recent(sync(), "game")] == ["s3000000", "s1000000", "s2000000"]


def test_recent_with_no_sessions_is_empty(ws):
    assert recent(sync(), "game") == []


def test_thread_title_falls_back_to_the_first_prompt(ws):
    chat(ws, "aaa00000", "x" * 100)
    assert search(sync(), "x" * 100)[0][0].title == "x" * 80


def test_thread_spans_from_first_start_to_last_end(ws):
    handoff_pair(ws)
    thread = search(sync(), "axe")[0][0]
    assert (thread.started, thread.ended) == ("2026-12-01T10:00:00Z", "2026-12-01T12:00:01Z")


def test_untitled_chat_in_a_thread_is_named_by_its_first_prompt(ws):
    handoff_pair(ws)
    assert search(sync(), "axe")[0][0].titles == {
        "aaa11111": "Great axe hitbox", "bbb22222": "Read .claude/handoffs/2026-12-01-axe.md and continue."}


def test_next_step_without_a_note_or_section_is_empty(ws):
    chat(ws, "aaa00000", "crow")
    ws.write("bbb00000", [user("x"), assistant([tool("Write", file_path="/r/.claude/handoffs/n.md", content="# H")])])
    db = sync()
    assert [next_step(search(db, q)[0][0]) for q in ("crow", "x")] == ["", ""]


def test_next_step_comes_from_the_latest_note(ws):
    handoff_pair(ws)
    assert next_step(search(sync(), "axe")[0][0]) == "Ask the user to test."


def test_note_sections_keeps_only_decided_ruled_out_and_next_step():
    note = "# H\n## Mission\nm\n## Decided\n- a\n## Ruled out\n- b\n## Next step\nask"
    assert note_sections(note) == {"Decided": "- a", "Ruled out": "- b", "Next step": "ask"}
