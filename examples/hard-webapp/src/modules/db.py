"""SQLite storage in data/notes.db, so the database survives updates."""
import sqlite3

from modules.config import DATA

DB = DATA / "notes.db"
SCHEMA = """CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    created TEXT DEFAULT CURRENT_TIMESTAMP
)"""


def run(sql: str, *args) -> list[dict]:
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    try:
        with con:  # commit on success, roll back on error
            con.execute(SCHEMA)
            return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


def all_notes() -> list[dict]:
    return run("SELECT * FROM notes ORDER BY id DESC")


def add(text: str) -> dict:
    return run("INSERT INTO notes (text) VALUES (?) RETURNING *", text)[0]


def delete(note_id: int) -> bool:
    return bool(run("DELETE FROM notes WHERE id = ? RETURNING id", note_id))
