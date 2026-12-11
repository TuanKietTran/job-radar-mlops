'''Release checks for radar.db startup and migration guards.'''
from __future__ import annotations

import pytest

from radar.db import connect, migrate


def test_migrate_applies_each_migration_once(tmp_path):
    conn = connect(str(tmp_path / 'radar.sqlite'))
    try:
        first = migrate(conn)
        assert first
        assert first == sorted(first)
        assert '0001_core' in first
        assert migrate(conn) == []
        rows = conn.execute('SELECT version FROM schema_migrations').fetchall()
        assert sorted(r[0] for r in rows) == first
    finally:
        conn.close()


def test_migrate_refuses_pending_transaction(tmp_path):
    conn = connect(str(tmp_path / 'radar.sqlite'))
    try:
        conn.execute('BEGIN')
        assert conn.in_transaction
        with pytest.raises(RuntimeError, match='without pending writes'):
            migrate(conn)
    finally:
        if conn.in_transaction:
            conn.rollback()
        conn.close()


def test_migrate_missing_packaged_migrations(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / 'radar.sqlite'))
    try:
        monkeypatch.setattr('radar.db._migrations_dir', lambda: tmp_path / 'no-such-migrations')
        with pytest.raises(RuntimeError, match='packaged database migrations are missing'):
            migrate(conn)
    finally:
        conn.close()


def test_connect_uses_wal_and_creates_parent(tmp_path):
    path = tmp_path / 'nested' / 'radar.sqlite'
    conn = connect(str(path))
    try:
        assert path.exists()
        mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        assert str(mode).lower() == 'wal'
    finally:
        conn.close()
    conn = connect(str(path))
    try:
        mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        assert str(mode).lower() == 'wal'
    finally:
        conn.close()
