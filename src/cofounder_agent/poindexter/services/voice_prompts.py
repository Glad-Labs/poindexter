"""Shared voice-agent system prompts (Emma persona + Claude-bridge TTS).

Two voice surfaces share them:

  - ``voice_agent`` (local-mic / Pipecat) and
  - ``voice_agent_livekit`` (phone / LiveKit).

Both import :func:`resolve_voice_prompt` from here rather than carrying their
own copies. The module stays *lightweight* (no pipecat / livekit imports) so it
can be unit-tested without the voice runtime's native deps.

The prompts live only in ``skills/voice/agent/SKILL.md``, which ships inside the
package. In-code copies existed until 2026-12-24 because the packs did not
(poindexter#1133). A missing key raises, like every other prompt.
"""

from __future__ import annotations

from typing import Any

# Prompt-registry keys, declared in skills/voice/agent/SKILL.md.
EMMA_SYSTEM_KEY = "voice.emma_system"
CLAUDE_BRIDGE_TTS_KEY = "voice.claude_bridge_tts"


def resolve_voice_prompt(key: str, **kwargs: Any) -> str:
    """Resolve a voice prompt; ``**kwargs`` fill the template (``surface="local mic"``)."""
    from poindexter.services.prompt_manager import get_prompt_manager

    return get_prompt_manager().get_prompt(key, **kwargs)
