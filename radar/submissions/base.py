"""Base types for submission adapters."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Field:
    """One fillable field on a target portal form."""

    name: str
    label: str
    field_type: str = "text"
    required: bool = False
    value: str | None = None


@dataclass
class Result:
    """Outcome of one adapter submit attempt."""

    status: str  # submitted | challenge | failed
    receipt: str | None = None
    screenshot_path: str | None = None
    challenge_kind: str | None = None
    checkpoint: dict[str, Any] | None = None
    error: str | None = None


class SubmissionAdapter(abc.ABC):
    """Adapter that fills and submits one opportunity portal form.

    ``real`` is False for simulated adapters. Real adapters must refuse
    unless settings allow real submissions and policy allows the action.
    A CAPTCHA / MFA challenge is never solved: it is returned as a
    ``challenge`` result so a human can resolve it.
    """

    name: str = "base"
    real: bool = False

    def inspect(self, opp: dict[str, Any]) -> list[Field]:
        """Return the fields the target form asks for."""
        return []

    def map_fields(
        self, fields: list[Field], proposal: dict[str, Any] | None, profile: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Map proposal/profile facts onto form fields. No invented facts."""
        proposal = proposal or {}
        profile = profile or {}
        values: dict[str, Any] = {}
        for f in fields:
            if f.value is not None:
                values[f.name] = f.value
            elif f.name in proposal:
                values[f.name] = proposal[f.name]
            elif f.name in profile:
                values[f.name] = profile[f.name]
        return values

    @abc.abstractmethod
    def submit(
        self,
        opp: dict[str, Any],
        proposal: dict[str, Any] | None,
        values: dict[str, Any],
        checkpoint: dict[str, Any] | None = None,
    ) -> Result:
        """Submit the filled form. Never solve a CAPTCHA / MFA challenge."""
        raise NotImplementedError
