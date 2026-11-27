"""
Thin provider-agnostic wrapper around whichever LLM API the user has configured
(Google Gemini or OpenAI). Every call in this app goes through `generate_json`,
so swapping providers never touches the RAG / diagnostic / planning logic.
"""
import json
import os
import re
from typing import Any, Dict, Optional

PROVIDER = os.environ.get("LLM_PROVIDER", "gemini").lower()


class LLMConfigError(RuntimeError):
    """Raised when no usable API key is configured for the selected provider."""


class LLMRateLimitError(RuntimeError):
    """Raised when all configured LLM models hit rate/quota limits."""


class LLMNetworkError(RuntimeError):
    """Raised when the configured LLM API cannot be reached over the network."""


GEMINI_FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3-flash-preview",
    "gemini-flash-latest",
    "gemini-2.5-flash",
]


def _extract_json(text: str) -> Dict[str, Any]:
    """LLMs sometimes wrap JSON in ```json fences or add stray prose; recover it."""
    text = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        # Fall back to the widest {...} or [...] span in the text
        brace_match = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
        if brace_match:
            text = brace_match.group(1)
    return json.loads(text)


def _call_gemini(prompt: str, system_instruction: Optional[str]) -> str:
    import google.generativeai as genai
    from google.api_core.exceptions import NotFound, ResourceExhausted, ServiceUnavailable

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise LLMConfigError("GEMINI_API_KEY is not set (see .env.example).")
    # Use REST transport instead of gRPC so Windows DNS/sleep transitions don't break c-ares lookup
    genai.configure(api_key=api_key, transport="rest")

    primary = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()
    candidates = [primary] + [m for m in GEMINI_FALLBACK_MODELS if m != primary]

    last_exc: Optional[Exception] = None
    for model_name in candidates:
        try:
            model = genai.GenerativeModel(model_name, system_instruction=system_instruction)
            response = model.generate_content(
                prompt,
                generation_config={"response_mime_type": "application/json"},
                request_options={"retry": None},
            )
            return response.text
        except (ResourceExhausted, NotFound) as exc:
            last_exc = exc
            continue
        except ServiceUnavailable as exc:
            raise LLMNetworkError(f"Could not reach Gemini API: {exc}") from exc
        except OSError as exc:
            raise LLMNetworkError(f"Network error calling Gemini API: {exc}") from exc

    raise LLMRateLimitError(
        f"Gemini quota/model unavailable across fallbacks ({last_exc})."
    )


def _call_openai(prompt: str, system_instruction: Optional[str]) -> str:
    from openai import OpenAI

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise LLMConfigError("OPENAI_API_KEY is not set (see .env.example).")
    client = OpenAI(api_key=api_key)
    model_name = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    messages = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    messages.append({"role": "user", "content": prompt})
    response = client.chat.completions.create(
        model=model_name,
        messages=messages,
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content


def generate_json(prompt: str, system_instruction: Optional[str] = None) -> Dict[str, Any]:
    """
    Sends `prompt` to the configured provider and parses the response as JSON.
    Raises LLMConfigError if no API key is set, and json.JSONDecodeError if the
    model's output couldn't be recovered as JSON (rare, but LLMs do misbehave).
    """
    provider = os.environ.get("LLM_PROVIDER", PROVIDER).lower()
    if provider == "openai":
        raw = _call_openai(prompt, system_instruction)
    else:
        raw = _call_gemini(prompt, system_instruction)
    return _extract_json(raw)
