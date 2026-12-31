import hashlib
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=5, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if not conn.execute("PRAGMA foreign_keys").fetchone()[0]:
        conn.close()
        raise RuntimeError("SQLite foreign key checks are unavailable.")
    return conn


@contextmanager
def write(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def migrate(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    migration_dir = Path(__file__).resolve().parents[1] / "migrations"
    with closing(connect(path)) as conn, write(conn):
        conn.execute("CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL)")
        for migration in sorted(migration_dir.glob("*.sql")):
            source = migration.read_bytes()
            fingerprint = hashlib.sha256(source.replace(b"\r\n", b"\n")).hexdigest()
            existing = conn.execute("SELECT sha256 FROM migrations WHERE name = ?", (migration.name,)).fetchone()
            if existing:
                if fingerprint != existing["sha256"]:
                    raise RuntimeError(f"Applied migration was changed: {migration.name}")
                continue

            statement = ""
            for line in source.decode("utf-8").splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    conn.execute(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError(f"Unterminated migration statement: {migration.name}")

            conn.execute("INSERT INTO migrations VALUES (?, ?)", (migration.name, fingerprint))
