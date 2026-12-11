'''Research and proposal engine: draft, verify claims, version, serve.'''
from .engine import draft, render_body, revise, verify_claims
from .research import research
from .store import STATUSES, add_version, create_proposal, get_current_version, get_proposal, get_version, list_proposals, list_versions, set_status
__all__ = ['STATUSES', 'add_version', 'create_proposal', 'draft', 'get_current_version', 'get_proposal', 'get_version', 'list_proposals', 'list_versions', 'render_body', 'research', 'revise', 'set_status', 'verify_claims']
