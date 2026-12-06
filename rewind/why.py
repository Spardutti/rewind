import re
import subprocess
from datetime import datetime

CITE = re.compile(r"^([\w-]+)#m(\d+)(?:-m?(\d+))?$")


def parse_cite(text):
    """`abc12345#m42` or `abc12345#m40-m45` → (prefix, first, last); anything else → (text, None, None)."""
    m = CITE.match(text)
    if not m:
        return text, None, None
    first = int(m.group(2))
    return m.group(1), first, int(m.group(3) or first)


def commit_info(commit, cwd):
    """(subject, commit time) as git in `cwd` knows them, or None."""
    try:
        out = subprocess.run(["git", "-C", cwd, "log", "-1", "--format=%s%x00%cI", commit, "--"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0 or "\0" not in out.stdout:
        return None
    subject, when = out.stdout.strip().split("\0")
    return subject, datetime.fromisoformat(when)


def commit_message(db, subject, at, repo):
    """The `git commit` command, among those whose text holds the subject, run closest to the commit time."""
    rows = db.execute(
        """SELECT messages.session, messages.n, messages.ts FROM messages JOIN sessions ON sessions.id = messages.session
           WHERE messages.role = 'command' AND instr(messages.text, 'git') AND instr(messages.text, 'commit')
             AND instr(messages.text, ?) AND (? = '' OR sessions.repo = ?)""", (subject, repo, repo)).fetchall()
    rows = [r for r in rows if r[2]]
    return min(rows, key=lambda r: abs((datetime.fromisoformat(r[2]) - at).total_seconds()), default=None)
