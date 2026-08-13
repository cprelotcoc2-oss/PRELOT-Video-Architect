"""
PRELOT-Video-Architect - Claude client
------------------------------------------
Thin wrapper over the official Anthropic SDK, used by the IDEA and
SCRIPT steps to hold a real conversation with Claude.

The API key is never stored in this repo. It is read, in order, from:
    1. the ANTHROPIC_API_KEY environment variable (the SDK's own default)
    2. config/secrets.json  -> {"anthropic_api_key": "sk-ant-..."}

config/secrets.json is git-ignored; create it yourself and paste your key
there, or set the environment variable. Nothing else in the app reads it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional

import anthropic

DEFAULT_MODEL = "claude-opus-5"
MAX_TOKENS = 16000

# Curated choices for the model dropdown - Opus is the strongest writer
# (best for IDEE, where tone and creative judgment matter most), Sonnet
# is faster/cheaper and plenty precise for the structured work in SCRIPT
# and shot extraction, Haiku is the low-cost fallback.
AVAILABLE_MODELS = ["claude-opus-5", "claude-sonnet-5", "claude-haiku-4-5-20251001"]

SECRETS_PATH = Path(__file__).resolve().parent.parent / "config" / "secrets.json"


def load_api_key() -> Optional[str]:
    """Return the API key from the environment, else from config/secrets.json."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key

    if SECRETS_PATH.exists():
        try:
            data = json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        key = str(data.get("anthropic_api_key", "")).strip()
        if key:
            return key

    return None


class MissingAPIKeyError(RuntimeError):
    """Raised when no Anthropic API key can be found."""

    def __init__(self):
        super().__init__(
            "No Anthropic API key found.\n\n"
            "Set the ANTHROPIC_API_KEY environment variable, or create\n"
            f"{SECRETS_PATH}\n"
            'containing: {"anthropic_api_key": "sk-ant-..."}'
        )


class ClaudeClient:
    """
    Multi-turn chat against the Messages API.

    The API is stateless, so the full conversation is sent on every call;
    `messages` is the running history the caller owns.
    """

    def __init__(self, model: str = DEFAULT_MODEL, effort: str = "medium"):
        api_key = load_api_key()
        if not api_key:
            raise MissingAPIKeyError()
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.effort = effort
        # Per-minute token headroom from the last successful call - a rate
        # limit snapshot, not a billing/credit balance (Anthropic doesn't
        # expose that via the Messages API).
        self.last_rate_limit: Optional[dict] = None

    def _capture_rate_limit(self, headers) -> None:
        try:
            remaining = int(headers.get("anthropic-ratelimit-tokens-remaining", ""))
            limit = int(headers.get("anthropic-ratelimit-tokens-limit", ""))
        except (TypeError, ValueError):
            return
        if limit > 0:
            self.last_rate_limit = {
                "remaining": remaining,
                "limit": limit,
                "percent": round(remaining / limit * 100),
            }

    def _run_stream(self, kwargs: dict, on_text: Optional[Callable[[str], None]] = None):
        """
        Open a Messages stream and return (text_parts, final_message, headers).

        Not every model supports "thinking: adaptive" - if the API rejects
        it for that reason, retry once with it stripped instead of failing
        the whole request.
        """
        attempt_kwargs = kwargs
        for attempt in range(2):
            try:
                parts: List[str] = []
                with self.client.messages.stream(**attempt_kwargs) as stream:
                    if on_text is not None:
                        for text in stream.text_stream:
                            parts.append(text)
                            on_text(text)
                    final = stream.get_final_message()
                    headers = stream.response.headers
                return parts, final, headers
            except anthropic.BadRequestError as exc:
                if (
                    attempt == 0
                    and "thinking" in attempt_kwargs
                    and "adaptive thinking is not supported" in str(exc).lower()
                ):
                    attempt_kwargs = {k: v for k, v in attempt_kwargs.items() if k != "thinking"}
                    continue
                raise self._friendly_error(exc) from exc
            except anthropic.APIStatusError as exc:
                raise self._friendly_error(exc) from exc

    @staticmethod
    def _friendly_error(exc: Exception) -> RuntimeError:
        if isinstance(exc, anthropic.AuthenticationError):
            return RuntimeError(
                "Cle Anthropic invalide ou expiree. Renouvelle-la sur "
                "console.anthropic.com/settings/keys"
            )
        if isinstance(exc, anthropic.RateLimitError):
            return RuntimeError(
                "Limite de debit ou quota Anthropic atteint. Patiente un peu "
                "ou verifie ton plan sur console.anthropic.com."
            )
        if isinstance(exc, anthropic.PermissionDeniedError):
            return RuntimeError(
                "Cle Anthropic sans les permissions necessaires pour ce modele."
            )
        return RuntimeError(str(exc))

    def chat(
        self,
        messages: List[Dict[str, str]],
        system: str = "",
        on_text: Optional[Callable[[str], None]] = None,
        model: Optional[str] = None,
    ) -> str:
        """
        Send the conversation and return Claude's reply.

        on_text, when given, is called with each text chunk as it streams in
        so the UI can render the answer progressively. model, when given,
        overrides self.model for this call only (lets a caller pick a
        different model per step without needing a separate client).
        """
        kwargs = {
            "model": model or self.model,
            "max_tokens": MAX_TOKENS,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort},
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        parts, final, headers = self._run_stream(kwargs, on_text=on_text)
        self._capture_rate_limit(headers)

        if final.stop_reason == "refusal":
            raise RuntimeError(
                "Claude declined this request. Rephrase and try again."
            )

        return "".join(parts)

    def extract_json(
        self,
        messages: List[Dict[str, str]],
        schema: dict,
        system: str = "",
        model: Optional[str] = None,
    ) -> dict:
        """
        One-shot structured call: same conversation, but the answer is
        constrained to `schema` so it can be loaded straight into the
        storyboard model instead of being parsed out of prose.
        """
        kwargs = {
            "model": model or self.model,
            "max_tokens": MAX_TOKENS,
            "thinking": {"type": "adaptive"},
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
            "messages": messages,
        }
        if system:
            kwargs["system"] = system

        _, final, headers = self._run_stream(kwargs)
        self._capture_rate_limit(headers)

        if final.stop_reason == "refusal":
            raise RuntimeError("Claude declined this request. Rephrase and try again.")

        text = next((b.text for b in final.content if b.type == "text"), "")
        return json.loads(text)
