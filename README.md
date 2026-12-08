# rewind

Searchable memory of past Claude Code sessions. Related chats are grouped into one
**thread**, so a search returns the whole piece of work, not six fragments.

![rewind search, read and why on a made-up game repo](demo/demo.gif)

## Install

```text
/plugin marketplace add Spardutti/rewind
/plugin install rewind@rewind
```

It needs Python 3.12 on your PATH. On Windows, the Microsoft Store `python` stub does not count:
install Python, or turn the stub off in Settings > Apps > Advanced app settings > App execution aliases.

## Use

Claude runs these itself:

```sh
rewind search "great axe"        # top 5 threads in this repo; --all for every repo
rewind show e1d68893             # a thread's chats, PRs, files and decisions
rewind read e1d68893 "two axes"  # messages around those words in one chat
rewind read e1d68893#m40-m45     # exactly those messages; every hit is cited this way
rewind why 3c4245e               # the chat that made a commit, from the ask to the commit
rewind recent                    # latest threads in this repo
rewind stats                     # how often Claude used rewind, and searches that found nothing
```

A citation like `e1d68893#m42` is short enough to paste into a note or a PR, and
`rewind read` brings back the exact words later. `rewind why` asks git for the commit's
message and time, then finds the chat whose `git commit` used that message, so quiet
(`-q`) commits work too.

Two hooks nudge it: a new chat sees the last 3 threads of its repo, and a prompt
like "la otra vez" or "last time" gets a reminder to search.

## What it keeps

One SQLite file at `~/.local/share/rewind/rewind.db` (mode 0600). It keeps your
messages, Claude's replies, the commands it ran and every saved note. It skips
thinking, tool output and subagent chats. Secrets that look like tokens are redacted.
The index catches up when a chat starts or a search runs.

Each search adds one line to `~/.local/share/rewind/searches.jsonl` (mode 0600): the words,
the repo and how many threads came back. `rewind stats` reads it to list the searches that missed.
Each search reminder adds a line to `~/.local/share/rewind/reminders.jsonl` (mode 0600): the chat and the
first 120 characters of your prompt, with tokens redacted. `rewind stats` reads it to show which reminders
Claude did not follow with a rewind call within 10 minutes.

It also keeps a small gzip copy of those parts in `~/.local/share/rewind/archive/`
(about 30 MB for 480 chats). When Claude Code deletes an old chat, the index is rebuilt
from that copy, so nothing already indexed is lost.

## Test

```sh
uv run pytest -q
uv run mutmut run >/dev/null 2>&1; uv run mutmut results   # lists survivors only
```

Runtime needs only Python 3.12. pytest and mutmut are dev tools. Most survivors left are
SQL letter case and fallback values no input reaches.
