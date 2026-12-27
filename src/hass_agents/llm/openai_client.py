"""Minimal OpenAI-compatible chat client (httpx)."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from hass_agents.config import Settings

logger = logging.getLogger(__name__)


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [ln for ln in lines if not ln.startswith("```")]
        text = "\n".join(lines)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text


def chat_json(
    settings: Settings,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    timeout: float = 120.0,
) -> dict[str, Any] | None:
    """Call /chat/completions and parse a JSON object from the assistant reply."""
    if not settings.llm_enabled:
        return None

    url = f"{settings.openai_base_url}/chat/completions"
    model = settings.llm_model.strip()
    # Strip LiteLLM-style prefixes if present (legacy .env)
    for prefix in ("openai/", "ollama/"):
        if model.startswith(prefix):
            model = model[len(prefix) :]
            break

    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    logger.info("LLM chat model=%s base_url=%s", model, settings.openai_base_url)
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        content = (
            ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        )
        raw = _extract_json(content)
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            logger.error("LLM JSON was not an object")
            return None
        return parsed
    except Exception:
        logger.exception("LLM chat_json failed")
        return None
