"""Project-local run history. Each row is an immutable snapshot."""

import json
import sqlite3
from pathlib import Path


class History:
    def __init__(self, directory=Path(".rundelta"), *, read_only=False):
        database = directory / "history.sqlite3"
        if read_only:
            try:
                database.stat()
            except FileNotFoundError:
                # Empty history should not create any project files.
                self.db = sqlite3.connect(":memory:")
            else:
                self.db = sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True)
                return
        else:
            directory.mkdir(mode=0o700, exist_ok=True)
            ignore = directory / ".gitignore"
            if not ignore.exists():
                ignore.write_text("*\n", encoding="utf-8")
            self.db = sqlite3.connect(database)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY,
                started TEXT NOT NULL,
                command TEXT NOT NULL,
                status INTEGER NOT NULL,
                elapsed REAL NOT NULL,
                snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS benchmarks (
                id INTEGER PRIMARY KEY,
                snapshot TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS baselines (
                name TEXT PRIMARY KEY,
                run_id INTEGER NOT NULL REFERENCES runs(id)
            );
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def save(self, run, name=None):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO runs(started, command, status, elapsed, snapshot) VALUES (?,?,?,?,?)",
                (run["started"], json.dumps(run["argv"]), run["status"],
                 run["elapsed"], json.dumps(run, allow_nan=False)),
            )
            run_id = cursor.lastrowid
            if name and run["status"] == 0 and not run.get("errors"):
                self.db.execute(
                    "INSERT OR REPLACE INTO baselines(name, run_id) VALUES (?,?)",
                    (name, run_id),
                )
        return run_id

    def get(self, run_id):
        row = self.db.execute("SELECT snapshot FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise ValueError(f"No run #{run_id} in this directory.")
        return dict(json.loads(row[0]), id=run_id)

    def baseline(self, name):
        row = self.db.execute("SELECT run_id FROM baselines WHERE name=?", (name,)).fetchone()
        if not row:
            if name == "default":
                raise ValueError(
                    f"No baseline '{name}'. Create it with: rundelta record -- python --version"
                )
            quoted = f'"{name}"' if " " in name else name
            raise ValueError(
                f"No baseline '{name}'. Create it with: rundelta record --name {quoted} -- python --version"
            )
        return self.get(row[0])

    def list_runs(self, limit=None):
        return self.db.execute("""
            SELECT r.id, r.started, r.status, r.elapsed, r.command, b.name
            FROM runs AS r LEFT JOIN baselines AS b ON r.id=b.run_id ORDER BY r.id DESC
            LIMIT ?
        """, (-1 if limit is None else limit,))


    def _has_benchmarks(self):
        # A read-only history created before benchmarks has no series table yet.
        return self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                               "AND name='benchmarks'").fetchone() is not None

    def save_benchmark(self, series):
        with self.db:
            cursor = self.db.execute("INSERT INTO benchmarks(snapshot) VALUES (?)",
                                     (json.dumps(series, allow_nan=False),))
        return cursor.lastrowid

    def get_benchmark(self, series_id):
        if self._has_benchmarks():
            row = self.db.execute("SELECT snapshot FROM benchmarks WHERE id=?",
                                  (series_id,)).fetchone()
            if row:
                return dict(json.loads(row[0]), id=series_id)
        raise ValueError(f"No benchmark B{series_id} in this directory.")

    def list_benchmarks(self, limit=None):
        if self._has_benchmarks():
            for number, snapshot in self.db.execute("""
                SELECT id, snapshot FROM benchmarks ORDER BY id DESC LIMIT ?
                """, (-1 if limit is None else limit,)):
                yield dict(json.loads(snapshot), id=number)
