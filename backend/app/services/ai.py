"""
Claude API access. Optional: without ANTHROPIC_API_KEY every feature built on it
falls back or is hidden, and nothing is ever sent.

What we send: problem statements and code. Never names, emails or video.
"""
import logging
from typing import TypeVar

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_client = None


def enabled() -> bool:
    return bool(settings.ANTHROPIC_API_KEY)


def _get_client():
    global _client
    if _client is None:
        import anthropic   # imported late so the app runs without the package
        _client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=1)
    return _client


async def ask(system: str, prompt: str, output: type[T], *, effort: str, timeout: float) -> T:
    """One structured answer. Raises HTTPException (502/503) with a readable message."""
    if not enabled():
        raise HTTPException(503, "AI features are off. Set ANTHROPIC_API_KEY on the server to use them.")
    try:
        import anthropic
    except ImportError:
        raise HTTPException(503, "The anthropic package is not installed on the server")

    try:
        response = await _get_client().beta.messages.parse(
            model=settings.AI_MODEL,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            output_format=output,
            # If a safety classifier declines, retry on another model in the same call
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            timeout=timeout,
        )
    except anthropic.AuthenticationError:
        logger.error("Claude API rejected the API key")
        raise HTTPException(503, "The AI service rejected the server's API key")
    except anthropic.RateLimitError:
        raise HTTPException(503, "The AI service is busy. Try again in a minute.")
    except anthropic.APITimeoutError:
        raise HTTPException(502, "The AI service took too long to answer")
    except anthropic.APIStatusError as e:
        logger.error("Claude API error %s: %s", e.status_code, e.message)
        raise HTTPException(502, "The AI service returned an error")
    except anthropic.APIConnectionError:
        raise HTTPException(502, "Could not reach the AI service")
    except ValidationError:
        raise HTTPException(502, "The AI service returned an unusable answer")

    if response.stop_reason != "end_turn" or response.parsed_output is None:
        logger.warning("Claude API stopped with %s", response.stop_reason)
        raise HTTPException(502, "The AI service returned an unusable answer")
    return response.parsed_output
