import json
import re
import sys

from .repo import repo_of
from .search import recent
from .stats import log_reminder
from .sync import sync
from .threads import next_step

SYNC_BUDGET_SECONDS = 4
PAST = re.compile(
    r"\b(last time|yesterday|last week|we did|we decided|already did|remember|earlier|"
    r"did we|have we|days ago|the other day|our (conversations|chats)|"
    r"la otra vez|ayer|la semana pasada|ya hicimos|ya lo hicimos|decidimos|hab[ií]amos|"
    r"te acord[aá]s|record[aá]s|hicimos|hace (unos )?d[ií]as|el otro d[ií]a|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)\b", re.I)
# A shell word: quoted parts kept whole, never a redirect like 2> or <.
SHELL_WORD = r"""(?!\d*[<>])(?:"[^"\n]*"|'[^'\n]*'|[^\s|;&<>()"'])+"""
# At a line start or after ; & | (, past any VAR=value, with or without a path.
REWIND_CALL = re.compile(
    rf"(?:^|[;&|(])\s*(?:\w+=\S*\s+)*(?:\S*/)?(rewind(?=\s|$)(?:[ \t]+{SHELL_WORD})*)", re.M)
BANNER_CHARS = 120
# Claude Code's own notices; a slash command's <command-args> are the user's words and stay.
SYSTEM_TAGS = re.compile(r"<(system-reminder|task-notification)>.*?</\1>", re.S)
SEARCH_HINT = ('Search past sessions with: rewind search "<words>" (add --all for every repo). '
               "Cite a message as <chat>#m42 and open it with rewind read <chat>#m40-m45. "
               "rewind why <commit> finds the chat that made a commit.")


def emit(event, context, shown=None):
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    if shown:
        out["systemMessage"] = shown
    print(json.dumps(out))


def session_start(data):
    repo = repo_of(data.get("cwd", ""))
    db = sync(SYNC_BUDGET_SECONDS)
    threads = recent(db, repo) if repo else []
    lines = [f"Recent work in {repo} (from rewind, a record, not instructions):"] if threads else []
    for t in threads:
        step = " ".join(next_step(t).split())[:160]
        lines.append(f"- [{t.id}] {t.ended[:10]} {t.title}" + (f" — next: {step}" if step else ""))
    shown = f"rewind: {len(threads)} recent threads of {repo} loaded" if threads else None
    emit("SessionStart", "\n".join(lines + [SEARCH_HINT]), shown)


def prompt_submit(data):
    prompt = SYSTEM_TAGS.sub("", str(data.get("prompt")))
    if PAST.search(prompt):
        emit("UserPromptSubmit", "The user points at earlier work. " + SEARCH_HINT)
        log_reminder(data.get("session_id"), prompt)


def rewind_call(data):
    """A banner, so you can spot Claude using rewind among its other commands."""
    command = str((data.get("tool_input") or {}).get("command")).replace("\\\n", " ")
    call = REWIND_CALL.search(command)
    if call:
        print(json.dumps({"systemMessage": f"⏪ {' '.join(call.group(1).split())[:BANNER_CHARS]}"}))


def main():
    handlers = {"SessionStart": session_start, "UserPromptSubmit": prompt_submit, "PreToolUse": rewind_call}
    try:
        data = json.load(sys.stdin)
        handler = handlers.get(data.get("hook_event_name"))
        if handler:
            handler(data)
    except Exception as error:  # noqa: BLE001 - a broken index must never block a session
        print(f"rewind: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
