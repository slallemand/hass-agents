"""OpenAI-compatible LLM helpers (no CrewAI)."""

from hass_agents.llm.openai_client import chat_json
from hass_agents.llm.report import run_llm_report

__all__ = ["chat_json", "run_llm_report"]
