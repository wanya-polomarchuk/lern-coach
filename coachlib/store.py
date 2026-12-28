"""Das Lernprofil: eine SQLite-Datei mit Versuchen, Können pro Thema, Aufgaben und Notizen."""

import json
import sqlite3
from datetime import date, timedelta

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, ts TEXT, topic TEXT, level INTEGER, correct INTEGER,
    question TEXT, given TEXT, expected TEXT, mode TEXT);
CREATE TABLE IF NOT EXISTS skills (
    topic TEXT PRIMARY KEY, mastery REAL, box INTEGER, due TEXT, attempts INTEGER);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, kind TEXT, subject TEXT, title TEXT, due TEXT,
    done INTEGER DEFAULT 0, source TEXT DEFAULT 'manuell', ext_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, day TEXT, subject TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS practice (day TEXT, area TEXT, minutes INTEGER);
"""

# Wiederholungsabstände in Tagen (Leitner-Kartei).
INTERVALS = [1, 2, 4, 9, 21]


class Store:
    def __init__(self, path=None):
        path = path or config.DATA / "coach.db"
        if str(path) != ":memory:":
            config.DATA.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    # --- Zwischenspeicher -------------------------------------------------
    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))

    # --- Können pro Thema -------------------------------------------------
    def skill(self, topic):
        row = self.db.execute("SELECT * FROM skills WHERE topic=?", (topic,)).fetchone()
        return dict(row) if row else None

    def record(self, topic, level, correct, question, given, expected, mode="ueben"):
        """Speichert einen Versuch und passt Können und Wiederholungstermin an."""
        today = config.today()
        skill = self.skill(topic) or {"mastery": 0.3, "box": 0, "attempts": 0}
        if mode == "test":
            mastery = {(1, 1): 0.45, (2, 1): 0.65, (3, 1): 0.85}.get((level, int(correct)), 0.15)
            box = 2 if correct else 0
        elif correct:
            # Schwere Aufgaben heben das Können stärker.
            mastery = skill["mastery"] + (1 - skill["mastery"]) * (0.1 + 0.07 * level)
            box = min(skill["box"] + 1, len(INTERVALS) - 1)
        else:
            mastery = skill["mastery"] * 0.7
            box = 0
        due = today + timedelta(days=INTERVALS[box])
        with self.db:
            self.db.execute(
                "INSERT INTO attempts (ts, topic, level, correct, question, given, expected, mode)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (config.now().isoformat(timespec="seconds"), topic, level, int(correct),
                 question, given, expected, mode),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO skills VALUES (?,?,?,?,?)",
                (topic, round(mastery, 3), box, due.isoformat(), skill["attempts"] + 1),
            )

    def due_topics(self):
        rows = self.db.execute(
            "SELECT topic FROM skills WHERE due<=? ORDER BY mastery", (config.today().isoformat(),))
        return [r["topic"] for r in rows]

    def recent_mistakes(self, limit=5):
        rows = self.db.execute(
            "SELECT * FROM attempts WHERE correct=0 ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    # --- Hausaufgaben und Klausuren ---------------------------------------
    def add_task(self, kind, subject, title, due: date, source="manuell", ext_id=None):
        with self.db:
            if ext_id:
                row = self.db.execute("SELECT id FROM tasks WHERE ext_id=?", (ext_id,)).fetchone()
                if row:  # Untis-Eintrag aktualisieren, "erledigt" bleibt erhalten.
                    self.db.execute(
                        "UPDATE tasks SET subject=?, title=?, due=? WHERE id=?",
                        (subject, title, due.isoformat(), row["id"]))
                    return row["id"]
            cur = self.db.execute(
                "INSERT INTO tasks (kind, subject, title, due, source, ext_id) VALUES (?,?,?,?,?,?)",
                (kind, subject, title, due.isoformat(), source, ext_id))
            return cur.lastrowid

    def open_tasks(self):
        """Offene Aufgaben ab heute. Überfällige Hausaufgaben bleiben 7 Tage sichtbar."""
        cutoff = (config.today() - timedelta(days=7)).isoformat()
        rows = self.db.execute(
            "SELECT * FROM tasks WHERE done=0 AND (due>=? OR (kind='hausaufgabe' AND due>=?))"
            " ORDER BY due, id", (config.today().isoformat(), cutoff))
        return [dict(r, due=date.fromisoformat(r["due"])) for r in rows]

    def finish_task(self, task_id):
        with self.db:
            return self.db.execute("UPDATE tasks SET done=1 WHERE id=?", (task_id,)).rowcount

    # --- Notizen und Übungszeit -------------------------------------------
    def add_note(self, subject, text):
        with self.db:
            self.db.execute("INSERT INTO notes (day, subject, text) VALUES (?,?,?)",
                            (config.today().isoformat(), subject, text))

    def notes(self, subject, limit=3):
        rows = self.db.execute(
            "SELECT day, text FROM notes WHERE lower(subject)=lower(?) ORDER BY id DESC LIMIT ?",
            (subject, limit))
        return [dict(r) for r in rows]

    def add_practice(self, area, minutes):
        with self.db:
            self.db.execute("INSERT INTO practice VALUES (?,?,?)",
                            (config.today().isoformat(), area, minutes))

    def practiced(self, day: date):
        rows = self.db.execute(
            "SELECT area, SUM(minutes) AS m FROM practice WHERE day=? GROUP BY area",
            (day.isoformat(),))
        return {r["area"]: r["m"] for r in rows}
