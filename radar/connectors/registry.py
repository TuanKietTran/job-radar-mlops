'''Registry mapping connector kind names to Connector classes.

Register by kind plus class or instance, or by passing a
Connector subclass directly. get returns a fresh instance
for a registered class, or the registered instance itself.
'''

from __future__ import annotations

import importlib
import pkgutil
from typing import Any

from radar.connectors.base import Connector

_REGISTRY: dict[str, Any] = {}
_BUILTIN_LOADED = False


def register(kind, connector=None):
    '''Register a connector. Usable as a decorator too.'''
    if connector is None:
        target = kind
        if isinstance(target, type) and issubclass(target, Connector):
            _REGISTRY[target.kind] = target
            return target
        if isinstance(target, Connector):
            _REGISTRY[target.kind] = target
            return target
        raise TypeError('register needs a Connector class or instance, or a kind plus a connector')
    if not isinstance(kind, str) or not kind:
        raise TypeError('kind must be a non-empty string')
    _REGISTRY[kind] = connector
    return connector


def get(kind: str) -> Connector:
    '''Return a Connector instance for kind, or raise KeyError.'''
    try:
        entry = _REGISTRY[kind]
    except KeyError:
        raise KeyError('unknown connector kind: ' + kind) from None
    if isinstance(entry, type):
        return entry()
    return entry


def list_kinds() -> list[str]:
    '''Sorted list of registered kind names.'''
    return sorted(_REGISTRY)


def kinds() -> list[str]:
    '''Alias for list_kinds.'''
    return list_kinds()


def is_registered(kind: str) -> bool:
    '''True when kind has a registered connector.'''
    return kind in _REGISTRY


def unregister(kind: str) -> None:
    '''Remove kind from the registry when present.'''
    _REGISTRY.pop(kind, None)


def clear() -> None:
    '''Remove every registered connector. Used by tests.'''
    _REGISTRY.clear()


def load_builtin() -> list[str]:
    '''Import every module in radar.connectors.adapters, idempotent.'''
    global _BUILTIN_LOADED
    if _BUILTIN_LOADED:
        return list_kinds()
    _BUILTIN_LOADED = True
    try:
        package = importlib.import_module('radar.connectors.adapters')
        for module in pkgutil.iter_modules(package.__path__):
            try:
                importlib.import_module('radar.connectors.adapters.' + module.name)
            except Exception:
                pass
    except Exception:
        pass
    return list_kinds()


def all_connectors() -> dict[str, Connector]:
    '''Return a dict of kind to Connector instance.'''
    return {kind: get(kind) for kind in list_kinds()}
