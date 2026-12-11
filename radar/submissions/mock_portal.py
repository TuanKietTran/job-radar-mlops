"""In-process SIMULATED portal for the ``mock`` adapter.

Nothing here touches a real website. It validates a filled form and
returns a simulated receipt, or a simulated CAPTCHA / MFA challenge
when one is armed. A challenge only clears after an explicit resolve:
resuming passes a checkpoint with ``challenge_resolved`` set.
"""

from __future__ import annotations

import uuid
from typing import Any

SIMULATED_LABEL = "SIMULATED"

_ARMED: dict[str, str | None] = {"kind": None}

REQUIRED_FIELDS = ("full_name", "email")


def arm_challenge(kind: str = "captcha") -> None:
    """Arm a simulated challenge (tests / manual verification only)."""
    _ARMED["kind"] = kind


def clear_challenge() -> None:
    """Clear any armed simulated challenge."""
    _ARMED["kind"] = None


def armed_challenge() -> str | None:
    """Return the armed simulated challenge kind, or None."""
    return _ARMED["kind"]


class SimulatedPortal:
    """A fake opportunity portal. All behaviour is clearly simulated."""

    label = SIMULATED_LABEL

    def get_form(self, opp: dict[str, Any]) -> list[dict[str, Any]]:
        """Describe the simulated form for an opportunity."""
        return [
            {"name": "full_name", "label": "Full name", "type": "text", "required": True},
            {"name": "email", "label": "Email", "type": "email", "required": True},
            {"name": "cover_letter", "label": "Cover letter", "type": "textarea", "required": False},
            {"name": "portfolio_url", "label": "Portfolio URL", "type": "url", "required": False},
        ]

    def submit_form(
        self,
        opp: dict[str, Any],
        values: dict[str, Any],
        checkpoint: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Validate and (simulated) submit a filled form."""
        missing = [name for name in REQUIRED_FIELDS if not values.get(name)]
        if missing:
            return {
                "status": "failed",
                "error": "missing required fields: " + ", ".join(missing),
            }
        armed = armed_challenge()
        resolved = bool(checkpoint and checkpoint.get("challenge_resolved"))
        if armed and not resolved:
            checkpoint_out = {
                "values": dict(values),
                "challenge": armed,
                "opportunity_id": opp.get("id"),
            }
            return {
                "status": "challenge",
                "challenge_kind": armed,
                "checkpoint": checkpoint_out,
            }
        receipt = SIMULATED_LABEL + "-receipt-" + uuid.uuid4().hex[:12]
        return {"status": "submitted", "receipt": receipt, "screenshot_path": None}
