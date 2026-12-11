"""Adapter registry. Built-ins: ``mock`` (simulated) and ``playwright`` (real)."""

from __future__ import annotations

import importlib
import json
from typing import Any

from .base import Field, Result, SubmissionAdapter
from .mock_portal import SimulatedPortal

_REGISTRY: dict[str, type[SubmissionAdapter]] = {}


def register(cls: type[SubmissionAdapter]) -> type[SubmissionAdapter]:
    """Register an adapter class under its ``name``."""
    _REGISTRY[cls.name] = cls
    return cls


def names() -> list[str]:
    """Return known adapter names (built-ins plus registered)."""
    return sorted(set(_REGISTRY) | {"mock", "playwright"})


def _ensure_registered():
    for _mod in ('ats_adapter', 'email_adapter', 'itviec_adapter'):
        try:
            importlib.import_module('radar.submissions.' + _mod)
        except Exception:
            pass


def cls_for(name: str):
    if name == 'mock':
        return MockAdapter
    if name == 'playwright':
        from .playwright_adapter import PlaywrightAdapter
        return PlaywrightAdapter
    cls = _REGISTRY.get(name)
    if cls is not None:
        return cls
    _ensure_registered()
    return _REGISTRY.get(name)


def is_real_adapter(name) -> bool:
    if not name:
        return False
    try:
        cls = cls_for(str(name))
    except Exception:
        return False
    return bool(cls is not None and getattr(cls, 'real', False))


def get(name: str, **kwargs: Any) -> SubmissionAdapter:
    """Return a fresh adapter instance by name. Raises ValueError if unknown."""
    if name == "mock":
        return MockAdapter(**kwargs)
    if name == "playwright":
        from .playwright_adapter import PlaywrightAdapter

        return PlaywrightAdapter(**kwargs)
    cls = _REGISTRY.get(name)
    if cls is None:
        raise ValueError("unknown adapter: " + name + " (known: " + ", ".join(names()) + ")")
    return cls(**kwargs)


@register
class MockAdapter(SubmissionAdapter):
    """Simulated adapter (real=False) backed by the in-process mock portal."""

    name = "mock"
    real = False

    def __init__(self, challenge_kind: str | None = None) -> None:
        self._portal = SimulatedPortal()
        if challenge_kind is not None:
            from .mock_portal import arm_challenge

            arm_challenge(challenge_kind)

    def inspect(self, opp: dict[str, Any]) -> list[Field]:
        return [
            Field(
                name=f["name"],
                label=f["label"],
                field_type=f["type"],
                required=bool(f["required"]),
            )
            for f in self._portal.get_form(opp)
        ]

    def map_fields(
        self, fields: list[Field], proposal: dict[str, Any] | None, profile: dict[str, Any] | None
    ) -> dict[str, Any]:
        values = super().map_fields(fields, proposal, profile)
        proposal = proposal or {}
        profile = profile or {}
        data = profile.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = None
        if isinstance(data, dict):
            merged = dict(data)
            merged.update(profile)
            profile = merged
        if "cover_letter" not in values and proposal.get("body_md"):
            values["cover_letter"] = proposal["body_md"]
        if "cover_letter" not in values and proposal.get("cover_letter"):
            values["cover_letter"] = proposal["cover_letter"]
        if "full_name" not in values and profile.get("name"):
            values["full_name"] = profile["name"]
        if "email" not in values and profile.get("email"):
            values["email"] = profile["email"]
        if "portfolio_url" not in values and profile.get("portfolio_url"):
            values["portfolio_url"] = profile["portfolio_url"]
        return values

    def submit(
        self,
        opp: dict[str, Any],
        proposal: dict[str, Any] | None,
        values: dict[str, Any],
        checkpoint: dict[str, Any] | None = None,
    ) -> Result:
        if checkpoint and checkpoint.get("values"):
            merged = dict(checkpoint["values"])
            merged.update(values)
            values = merged
        outcome = self._portal.submit_form(opp, values, checkpoint)
        return Result(
            status=outcome["status"],
            receipt=outcome.get("receipt"),
            screenshot_path=outcome.get("screenshot_path"),
            challenge_kind=outcome.get("challenge_kind"),
            checkpoint=outcome.get("checkpoint"),
            error=outcome.get("error"),
        )
