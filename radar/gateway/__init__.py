'''Unified model gateway: Model primary, mock for offline use.

Every model call in radar goes through ``get_gateway()``. No other
module imports httpx for models.
'''
from .base import Completion, Gateway, GatewayError, get_gateway, route
from .mock import MockProvider
from .model import ModelProvider
from .prompts import register_prompt, render

__all__ = ['Completion', 'Gateway', 'GatewayError', 'MockProvider', 'ModelProvider', 'get_gateway', 'register_prompt', 'render', 'route']
