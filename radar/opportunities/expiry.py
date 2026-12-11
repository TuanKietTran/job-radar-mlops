'''Scheduled expiry entry point for opportunities.'''

from __future__ import annotations

from .store import expire_stale


def run_expiry(conn) -> int:
    '''Mark explicitly past-deadline opportunities expired.

    Delegates to store.expire_stale, which only expires new and
    shortlisted rows with a deadline before now. Rows with no
    deadline, a future deadline, or a user outcome such as
    applied or won are left untouched, and no date is invented.
    Returns the number of rows marked expired. Intended for a
    scheduled worker to call; it performs no scheduling itself.
    '''
    return expire_stale(conn)
