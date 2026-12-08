import json
import re
from dataclasses import dataclass, field

SECTION = re.compile(r"^##\s+(.+?)\s*$(.*?)(?=^##\s|\Z)", re.M | re.S)
NOTE_SECTIONS = ("Decided", "Ruled out", "Next step")


@dataclass
class Thread:
    sessions: list = field(default_factory=list)
    repo: str = ""
    title: str = ""
    started: str = ""
    ended: str = ""
    prs: set = field(default_factory=set)
    files: set = field(default_factory=set)
    cwds: set = field(default_factory=set)
    notes: list = field(default_factory=list)
    titles: dict = field(default_factory=dict)

    @property
    def id(self):
        return self.sessions[0][:8]


def links(db):
    """Writer → reader pairs in one repo: a session that wrote a handoff note, and the one that picked it up."""
    return db.execute(
        """SELECT notes.session, note_reads.session FROM notes JOIN note_reads USING(name)
           JOIN sessions writer ON writer.id = notes.session JOIN sessions reader ON reader.id = note_reads.session
           WHERE notes.session != note_reads.session AND writer.repo = reader.repo""").fetchall()


def chains(db):
    parent = {}

    def root(s):
        while parent.get(s, s) != s:
            s = parent[s]
        return s

    for writer, reader in links(db):
        parent[root(reader)] = root(writer)
    return root


def build(db, sessions):
    root = chains(db)
    roots = {root(s) for s in sessions}
    members = {}
    for (sid,) in db.execute("SELECT id FROM sessions"):
        r = root(sid)
        if r in roots:
            members.setdefault(r, []).append(sid)
    return {r: load(db, ids) for r, ids in members.items()}, root


def load(db, ids):
    marks = ",".join("?" * len(ids))
    rows = db.execute(
        f"""SELECT id, repo, title, first_prompt, started, ended, prs, files, cwd FROM sessions
            WHERE id IN ({marks}) ORDER BY started""", ids).fetchall()
    thread = Thread(sessions=[r[0] for r in rows], repo=rows[-1][1] or "")
    thread.started, thread.ended = rows[0][4] or "", rows[-1][5] or ""
    thread.title = next((r[2] for r in reversed(rows) if r[2]), "") or (rows[0][3] or "")[:80]
    for row in rows:
        thread.titles[row[0]] = row[2] or (row[3] or "")[:80]
        thread.prs |= set(json.loads(row[6]))
        thread.files |= set(json.loads(row[7]))
        thread.cwds.add(row[8])
    thread.notes = [n[0] for n in db.execute(
        f"SELECT text FROM notes WHERE session IN ({marks}) ORDER BY ts DESC", ids)]
    return thread


def note_sections(text):
    return {m.group(1): m.group(2).strip() for m in SECTION.finditer(text) if m.group(1) in NOTE_SECTIONS}


def next_step(thread):
    return note_sections(thread.notes[0]).get("Next step", "") if thread.notes else ""
