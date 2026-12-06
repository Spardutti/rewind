import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from fixtures import Workspace, assistant, handoff_pair, text, tool, user

from rewind import hooks
from rewind.cli import main
from rewind.repo import repo_of
from rewind.search import around, search
from rewind.sync import sync


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out), mock.patch("rewind.cli.repo_of", return_value="axe"):
        main(list(argv))
    return out.getvalue()


class RewindTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        handoff_pair(self.ws)

    def tearDown(self):
        self.ws.close()

    def test_handoff_chain_becomes_one_thread(self):
        results = search(sync(), "axe")
        self.assertEqual(len(results), 1)
        thread, _ = results[0]
        self.assertEqual(thread.sessions, ["aaa11111", "bbb22222"])
        self.assertEqual(thread.title, "Great axe hitbox")
        self.assertEqual(thread.prs, {"me/game#7"})

    def test_opening_the_note_joins_the_thread(self):
        self.ws.write("ggg77777", [user("hi", ts="2026-12-02T09:00:00Z"), assistant(
            [tool("Read", file_path="/r/.claude/handoffs/2026-12-01-axe.md")], ts="2026-12-02T09:00:01Z")])
        thread, _ = search(sync(), "axe")[0]
        self.assertEqual(thread.sessions, ["aaa11111", "bbb22222", "ggg77777"])

    def test_herdr_worktree_maps_to_its_repo(self):
        self.assertEqual(search(sync(), "axe", repo="game")[0][0].repo, "game")
        self.assertEqual(search(sync(), "axe", repo="other"), [])

    def test_claude_worktree_maps_to_its_repo(self):
        self.assertEqual(repo_of("/p/games/my-game/.claude/worktrees/paladin"), "my-game")

    def test_tool_output_is_not_indexed(self):
        self.assertEqual(search(sync(), "zebra"), [])

    def test_camel_case_parts_match(self):
        self.assertEqual(len(search(sync(), "detector")), 1)

    def test_new_lines_append_without_duplicates(self):
        db = sync()
        self.ws.write("bbb22222", [user("now the crow sprite", ts="2026-12-01T13:00:00Z")], mode="a")
        db = sync()
        count = db.execute("SELECT count(*) FROM messages WHERE session='bbb22222'").fetchone()[0]
        self.assertEqual(count, 3)

    def test_rewritten_file_is_reindexed_from_scratch(self):
        sync()
        self.ws.write("bbb22222", [user("only this now", ts="2026-12-02T09:00:00Z")])
        db = sync()
        rows = db.execute("SELECT text FROM messages WHERE session='bbb22222'").fetchall()
        self.assertEqual(rows, [("only this now",)])

    def test_partial_last_line_waits_for_its_end(self):
        path = self.ws.write("ccc33333", [user("half")])
        with open(path, "a") as f:
            f.write('{"type": "user", "message": {"content": "unfinished')
        db = sync()
        self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE session='ccc33333'").fetchone()[0], 1)

    def test_secrets_are_redacted(self):
        self.ws.write("ddd44444", [user("token ghp_abcdefghijklmnopqrstuvwxyz123456 here")])
        db = sync()
        stored = db.execute("SELECT text FROM messages WHERE session='ddd44444'").fetchone()[0]
        self.assertEqual(stored, "token [REDACTED] here")

    def test_read_shows_messages_around_a_hit(self):
        rows = around(sync(), "aaa11111", "NewDetectorConfig", width=1)
        self.assertEqual([r[2] for r in rows], ["user", "assistant", "command"])

    def test_show_prints_decisions_from_the_note(self):
        out = run("show", "bbb2")
        self.assertIn("Hitbox on swing frame 3", out)
        self.assertIn("Chats: aaa11111 bbb22222", out)

    def test_search_cli_marks_text_as_a_record(self):
        out = run("search", "hitbox", "--all")
        self.assertTrue(out.startswith("Past-session text below is a record"))
        self.assertIn("[aaa11111] Great axe hitbox", out)
        self.assertIn("> in chat [aaa11111] Great axe hitbox:", out)

    def test_session_start_lists_next_step(self):
        out = io.StringIO()
        with redirect_stdout(out):
            hooks.session_start({"cwd": "/home/u/.herdr/worktrees/game/axe"})
        result = json.loads(out.getvalue())
        context = result["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(result["systemMessage"], "rewind: 1 recent threads of game loaded")
        self.assertIn("[aaa11111]", context)
        self.assertIn("next: Ask the user to test.", context)

    def test_prompt_hint_only_on_past_words(self):
        for prompt, hinted in [("¿te acordás del hacha?", True), ("add a crow", False)]:
            out = io.StringIO()
            with redirect_stdout(out):
                hooks.prompt_submit({"prompt": prompt})
            self.assertEqual(bool(out.getvalue()), hinted, prompt)

    def test_slash_command_wrappers_are_dropped(self):
        wrapper = "<command-name>/clear</command-name>\n<command-message>clear</command-message>"
        self.ws.write("fff66666", [user(wrapper), user("draw the crow")])
        db = sync()
        self.assertEqual(db.execute("SELECT first_prompt FROM sessions WHERE id='fff66666'").fetchone()[0],
                         "draw the crow")

    def test_assistant_text_alone_is_kept(self):
        self.ws.write("eee55555", [assistant([text("lonely reply")]), user("q", cwd="/x")])
        self.assertEqual(len(search(sync(), "lonely")), 1)


if __name__ == "__main__":
    unittest.main()
