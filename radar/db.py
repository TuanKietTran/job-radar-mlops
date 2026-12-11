"""SQLite foundation for Project Radar.

Provides connection handling, migrations, UTC timestamps, IDs,
JSON helpers, and the FastAPI ``get_conn`` dependency.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Iterable

DEFAULT_DB = "data/radar/radar.db"


def now() -> str:
    """Return the current time as an ISO-8601 UTC string."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    """Return a new ID like ``opp_<uuid4 hex>``."""
    return f"{prefix}_{uuid.uuid4().hex}"


def dumps(obj: Any) -> str:
    """Serialize ``obj`` to a JSON string for a TEXT column."""
    return json.dumps(obj)


def loads(text: Any) -> Any:
    """Deserialize a JSON TEXT column value; None-safe.

    Returns None for None / empty text, and passes through values
    that are already decoded (dict/list) unchanged.
    """
    if text is None:
        return None
    if isinstance(text, (dict, list)):
        return text
    if isinstance(text, str) and text == "":
        return None
    return json.loads(text)


def _db_path(path: str | None) -> str:
    if path is not None:
        return path
    return os.environ.get("RADAR_DB") or DEFAULT_DB


_WAL_RETRY_SECONDS = 30.0


_DB_FILE_MODE = 0o600
_DB_DIR_MODE = 0o700


def _ensure_private_parent(parent):
    # Create only the missing ancestors of parent, each 0700.
    # Directories that already exist are left untouched.
    missing = []
    current = parent
    while str(current) not in ('', '.'):
        if current.exists():
            break
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        try:
            directory.mkdir(mode=_DB_DIR_MODE)
        except FileExistsError:
            if not directory.is_dir():
                raise NotADirectoryError(str(directory))
            continue
        os.chmod(directory, _DB_DIR_MODE)


# PRAGMA journal_mode=WAL needs an exclusive lock to change modes, and
# it fails at once with database is locked instead of waiting on the
# busy timeout, while another process holds a write lock or is itself
# switching modes. Check the current mode first, it needs only a
# shared lock, and retry a transient locked or busy failure until the
# 30 second budget matching connect timeout is spent.
def _enable_wal(conn):
    deadline = time.monotonic() + _WAL_RETRY_SECONDS
    delay = 0.02
    while True:
        try:
            row = conn.execute('PRAGMA journal_mode').fetchone()
            if row is not None and str(row[0]).lower() == 'wal':
                return
            conn.execute('PRAGMA journal_mode=WAL')
            return
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if 'locked' not in message and 'busy' not in message:
                raise
            if time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.5)


def connect(path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Radar defaults.

    row_factory is sqlite3.Row, foreign keys are on, file databases
    use WAL journal mode, and the parent directory is created.

    New database files default to mode 0600 and newly created parent
    directories to 0700; existing files and directories are not re-permissioned.
    """
    db_path = str(Path(_db_path(path)).expanduser()) if _db_path(path) != ':memory:' else ':memory:'
    if db_path != ":memory:":
        parent = Path(db_path).expanduser().parent
        if str(parent) not in ("", "."):
            _ensure_private_parent(parent)
    existed = db_path == ':memory:' or Path(db_path).exists()
    if not existed:
        try:
            fd = os.open(db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, _DB_FILE_MODE)
        except FileExistsError:
            existed = True
        else:
            os.close(fd)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        if db_path != ":memory:":
            _enable_wal(conn)
    except BaseException:
        conn.close()
        raise
    if not existed:
        try:
            os.chmod(db_path, _DB_FILE_MODE)
            for suffix in ('-wal', '-shm'):
                sidecar = db_path + suffix
                if os.path.exists(sidecar):
                    os.chmod(sidecar, _DB_FILE_MODE)
        except OSError:
            conn.close()
            raise
    return conn


def _migrations_dir() -> Path:
    return Path(__file__).resolve().parent / "migrations"


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply pending migrations in ``radar/migrations/*.sql`` once each.

    Returns the versions (filenames without ``.sql``) applied by
    this call; a second call on the same database returns [].
    """
    applied: list[str] = []
    migrations_dir = _migrations_dir()
    if not migrations_dir.is_dir():
        raise RuntimeError('packaged database migrations are missing')
    if conn.in_transaction:
        raise RuntimeError('migrate requires a connection without pending writes')
    # Serialize startup across the API and every worker. executescript commits
    # implicitly, so execute complete statements individually within this lock.
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at TEXT)"
        )
        for sql_path in sorted(migrations_dir.glob('*.sql')):
            version = sql_path.stem
            if conn.execute('SELECT 1 FROM schema_migrations WHERE version=?', (version,)).fetchone():
                continue
            statement = ''
            for char in sql_path.read_text(encoding='utf-8'):
                statement += char
                if char == ';' and sqlite3.complete_statement(statement):
                    conn.execute(statement)
                    statement = ''
            if statement.strip():
                conn.execute(statement)
            conn.execute('INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)', (version, now()))
            applied.append(version)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return applied


def row_to_dict(row: sqlite3.Row, json_fields: Iterable[str] = ()) -> dict[str, Any]:
    """Convert a sqlite3.Row to a dict, decoding listed JSON columns."""
    data: dict[str, Any] = dict(row)
    for field in json_fields:
        if field in data and data[field] is not None:
            data[field] = loads(data[field])
    return data


def get_conn() -> Generator[sqlite3.Connection, None, None]:
    """FastAPI dependency: yield a migrated connection, then close it."""
    conn = connect()
    try:
        migrate(conn)
        yield conn
    finally:
        conn.close()
