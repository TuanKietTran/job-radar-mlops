"""Submission adapters, approvals and human verification (SIMULATED by default).

Only the ``mock`` adapter submits anything, and only against the in-process
simulated portal in :mod:`radar.submissions.mock_portal`. Real adapters refuse
unless settings allow real submissions and policy allows the action.
"""

__all__ = [
    "base",
    "adapters",
    "mock_portal",
    "playwright_adapter",
    "service",
    "store",
    "api",
]
