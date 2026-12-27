"""Backward-compatible alias — CrewAI removed; use llm.report instead."""

from __future__ import annotations

from hass_agents.llm.report import run_llm_report as run_llm_crew

__all__ = ["run_llm_crew"]
