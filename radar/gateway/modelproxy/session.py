'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Facade for session.ts: re-exports the public names of the session
submodules (.session_text, .session_tracker, .session_rearm) so callers
import one module. Names resolve lazily, as in the package __init__,
so importing this module does not fail while a sibling is still being
written by a concurrent helper.
'''

import importlib

__all__ = [
    'ModelBlock',
    'ModelMessage',
    'PlanLimits',
    'DEFAULT_LIMITS',
    'NO_TOOLS_NOTE',
    'CONTINUE_NOTE',
    'tool_preamble',
    'text_of',
    'compact_system_prompt',
    'clip',
    'format_message',
    'conversation_key',
    'new_session_id',
    'Step',
    'extract_steps',
    'trailing_results',
    'REARM_RESULT_CHARS',
    'REARM_ARGS_CHARS',
    'REARM_LATEST_OUTPUT_CHARS',
    'REARM_MAX_STEPS',
    'REARM_INTRO',
    'REARM_TAIL',
    'REARM_TAIL_PLAIN',
    'RearmOptions',
    'build_rearm_content',
    'Plan',
    'SessionTracker',
]

_EXPORTS = {
    'ModelBlock': '.session_text',
    'ModelMessage': '.session_text',
    'PlanLimits': '.session_text',
    'DEFAULT_LIMITS': '.session_text',
    'NO_TOOLS_NOTE': '.session_text',
    'CONTINUE_NOTE': '.session_text',
    'tool_preamble': '.session_text',
    'text_of': '.session_text',
    'compact_system_prompt': '.session_text',
    'clip': '.session_text',
    'format_message': '.session_text',
    'conversation_key': '.session_text',
    'new_session_id': '.session_text',
    'Step': '.session_rearm',
    'extract_steps': '.session_rearm',
    'trailing_results': '.session_rearm',
    'REARM_RESULT_CHARS': '.session_rearm',
    'REARM_ARGS_CHARS': '.session_rearm',
    'REARM_LATEST_OUTPUT_CHARS': '.session_rearm',
    'REARM_MAX_STEPS': '.session_rearm',
    'REARM_INTRO': '.session_rearm',
    'REARM_TAIL': '.session_rearm',
    'REARM_TAIL_PLAIN': '.session_rearm',
    'RearmOptions': '.session_rearm',
    'build_rearm_content': '.session_rearm',
    'Plan': '.session_tracker',
    'SessionTracker': '.session_tracker',
}


def __getattr__(name):
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
    module = importlib.import_module(module_name, __package__)
    return getattr(module, name)
