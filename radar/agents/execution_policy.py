"""Transparent owner-configured execution budgets, independent of agent count.

Workspace commands run as the worker OS user. These controls are capabilities,
not an OS security sandbox; use a dedicated container/user for untrusted work.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def _positive(name, default=None, kind=float):
    value = os.environ.get(name)
    if value is None or value == '':
        return default
    number = kind(value)
    if number <= 0:
        raise ValueError(name + ' must be positive or unset')
    return number


@dataclass(frozen=True)
class ExecutionPolicy:
    workspace: Path | None = None
    command_prefixes: list[list[str]] = field(default_factory=list)
    command_timeout_seconds: float = 120
    output_bytes: int = 65536
    max_model_turns: int | None = None
    max_task_tokens: int | None = None
    max_task_cost: float | None = None
    max_task_seconds: float | None = None

    @classmethod
    def from_env(cls):
        root = os.environ.get('RADAR_AGENT_WORKSPACE')
        prefixes = json.loads(os.environ.get('RADAR_AGENT_COMMAND_PREFIXES', '[]'))
        if not isinstance(prefixes, list) or any(
            not isinstance(p, list) or not p or any(not isinstance(s, str) or not s for s in p)
            for p in prefixes
        ):
            raise ValueError('RADAR_AGENT_COMMAND_PREFIXES must be a JSON array of command-prefix arrays')
        return cls(
            workspace=Path(root).expanduser().resolve() if root else None,
            command_prefixes=prefixes,
            command_timeout_seconds=_positive('RADAR_AGENT_COMMAND_TIMEOUT_SECONDS', 120),
            output_bytes=_positive('RADAR_AGENT_OUTPUT_BYTES', 65536, int),
            max_model_turns=_positive('RADAR_AGENT_MAX_MODEL_TURNS', kind=int),
            max_task_tokens=_positive('RADAR_AGENT_MAX_TASK_TOKENS', kind=int),
            max_task_cost=_positive('RADAR_AGENT_MAX_TASK_COST'),
            max_task_seconds=_positive('RADAR_AGENT_MAX_TASK_SECONDS'),
        )

    def public(self):
        return {
            'workspace': str(self.workspace) if self.workspace else None,
            'command_prefixes': self.command_prefixes,
            'command_timeout_seconds': self.command_timeout_seconds,
            'output_bytes': self.output_bytes,
            'max_model_turns': self.max_model_turns,
            'max_task_tokens': self.max_task_tokens,
            'max_task_cost': self.max_task_cost,
            'max_task_seconds': self.max_task_seconds,
            'command_isolation': 'worker OS user; use a dedicated container for untrusted commands',
        }
