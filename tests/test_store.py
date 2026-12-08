import os
import sqlite3
import stat

from fixtures import unix_only

from rewind import sync as sync_module
from rewind.store import connect, db_path


@unix_only
def test_connect_makes_a_private_database(ws):
    connect()
    assert stat.S_IMODE(os.stat(db_path()).st_mode) == 0o600


def test_connect_makes_a_wal_database(ws):
    db = connect()
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA user_version").fetchone()[0] == 4


def test_sync_creates_missing_folders_for_the_database(ws, tmp_path, monkeypatch):
    monkeypatch.setenv("REWIND_DB", str(tmp_path / "a" / "b" / "rewind.db"))
    connect()
    assert (tmp_path / "a" / "b" / "rewind.db").exists()


def test_default_paths_live_under_home(monkeypatch, tmp_path):
    monkeypatch.delenv("REWIND_DB", raising=False)
    monkeypatch.delenv("REWIND_PROJECTS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert (db_path(), sync_module.projects_dir()) == (
        tmp_path / ".local/share/rewind/rewind.db", tmp_path / ".claude/projects")


def test_old_schema_is_rebuilt_from_scratch(ws):
    db_path().parent.mkdir(parents=True, exist_ok=True)
    old = sqlite3.connect(db_path())
    old.execute("CREATE TABLE notes(name TEXT PRIMARY KEY, session TEXT, ts TEXT, text TEXT)")
    old.execute("INSERT INTO notes VALUES('n.md', 's', 't', 'x')")
    old.execute("PRAGMA user_version=1")
    old.commit()
    db = connect()
    db.execute("INSERT INTO notes VALUES('n.md', 'other', 't', 'x')")
    assert db.execute("SELECT session FROM notes").fetchall() == [("other",)]


@unix_only
def test_default_folder_is_private(monkeypatch, tmp_path):
    monkeypatch.delenv("REWIND_DB", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".local/share/rewind").mkdir(parents=True, mode=0o775)
    connect()
    assert stat.S_IMODE(os.stat(tmp_path / ".local/share/rewind").st_mode) == 0o700
