'''
Encryption at rest for the central credential store.
Credentials are encrypted with Fernet before storage, so plaintext
never sits in the database.
The key lives in RADAR_VAULT_KEY, or in the file named by
RADAR_VAULT_KEY_FILE, or by default in vault.key beside radar.db.
Losing the key makes stored credentials unreadable; the owner must
re-capture them.
Never commit the key file.
'''

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from radar.config import load_settings

_cached_key: bytes | None = None


class VaultError(Exception):
    pass


def key_path() -> Path:
    env_file = os.environ.get('RADAR_VAULT_KEY_FILE')
    if env_file:
        return Path(env_file)
    radar_db = load_settings().radar_db
    if radar_db == ':memory:':
        raise VaultError('set RADAR_VAULT_KEY or RADAR_VAULT_KEY_FILE')
    return Path(radar_db).parent / 'vault.key'


def load_key() -> bytes:
    global _cached_key
    if _cached_key is not None:
        return _cached_key
    raw = os.environ.get('RADAR_VAULT_KEY')
    if raw:
        key = raw.strip().encode('utf-8')
    else:
        path = key_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            key = path.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                key = path.read_bytes().strip()
            else:
                try:
                    os.write(fd, key)
                finally:
                    os.close(fd)
    try:
        Fernet(key)
    except Exception as exc:
        raise VaultError('invalid vault key') from exc
    _cached_key = key
    return key


def reset_cache() -> None:
    global _cached_key
    _cached_key = None


def encrypt_json(obj: Any) -> str:
    data = json.dumps(obj, sort_keys=True).encode('utf-8')
    return Fernet(load_key()).encrypt(data).decode('utf-8')


def decrypt_json(token: str) -> Any:
    try:
        raw = Fernet(load_key()).decrypt(token.encode('utf-8'))
    except InvalidToken as exc:
        raise VaultError('cannot decrypt: wrong vault key or corrupt data') from exc
    return json.loads(raw.decode('utf-8'))


def fingerprint(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True).encode('utf-8')
    return hashlib.sha256(canonical).hexdigest()[:12]
