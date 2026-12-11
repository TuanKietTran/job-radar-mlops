"""Runtime skill wiring for workflows (import guarded).

Registers ``workflow.run`` so agents can drive a workflow by id. If the
agents runtime is not importable yet, this module still imports fine and
``workflow_run`` stays a plain function.
"""
from __future__ import annotations

from typing import Any

from . import engine

skill = None
try:
    from ..agents.skills import skill as _skill

    skill = _skill
except Exception:
    try:
        from ..agents.runtime import skill as _skill  # type: ignore[no-redef]

        skill = _skill
    except Exception:
        skill = None


def workflow_run(ctx: Any, input: dict[str, Any]) -> dict[str, Any]:
    """Skill handler: run/resume workflow ``input['workflow_id']``."""
    workflow_id = input.get("workflow_id")
    if not workflow_id:
        raise ValueError("workflow.run requires input['workflow_id']")
    conn = getattr(ctx, "conn", None)
    if conn is None:
        raise ValueError("workflow.run needs a TaskContext with .conn")
    result = engine.run(conn, workflow_id)
    return result if isinstance(result, dict) else {"workflow": result}


if skill is not None:
    workflow_run = skill("workflow.run")(workflow_run)

__all__ = ["workflow_run"]
