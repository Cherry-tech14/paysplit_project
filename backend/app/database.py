import sqlite3
from contextlib import contextmanager

from .config import BACKEND


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=True):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass
    with connect(path) as db, transaction(db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        for script in sorted((BACKEND / "migrations").glob("[0-9]*.sql")):
            number = int(script.name.split("_", 1)[0])
            if number <= version:
                continue
            # executescript() would commit before applying the migration.
            statement = ""
            for line in script.read_text(encoding="utf-8").splitlines(True):
                statement += line
                if sqlite3.complete_statement(statement):
                    db.execute(statement)
                    statement = ""
            if statement.strip():
                raise ValueError(f"Incomplete migration: {script.name}")
            db.execute(f"PRAGMA user_version = {number}")
