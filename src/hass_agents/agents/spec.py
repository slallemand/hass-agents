"""YAML agent specification (reporting only)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, model_validator


class EngineKind(str, Enum):
    CONSUMPTION = "consumption"
    GENERIC = "generic"


class EntityRole(str, Enum):
    PRIMARY = "primary"
    CONTEXT = "context"
    COST = "cost"


class AgentEntitySpec(BaseModel):
    id: str
    entity_id: str
    label: str = ""
    unit: str = ""
    role: EntityRole = EntityRole.PRIMARY


class AgentMqttSpec(BaseModel):
    """Optional topic overrides; empty → default {prefix}/agents/{id}/…"""

    request: str | None = None
    report: str | None = None  # template with {period}
    summary: str | None = None


class AgentContextSpec(BaseModel):
    weather: bool = False
    presence: bool = False


class AgentPromptsSpec(BaseModel):
    report: str = "Rédige un rapport JSON clair en français à partir du contexte."


class AgentSpec(BaseModel):
    id: str
    name: str = ""
    enabled: bool = True
    engine: EngineKind = EngineKind.GENERIC
    mqtt: AgentMqttSpec = Field(default_factory=AgentMqttSpec)
    periods: list[str] = Field(default_factory=lambda: ["daily", "weekly"])
    entities: list[AgentEntitySpec] = Field(default_factory=list)
    context: AgentContextSpec = Field(default_factory=AgentContextSpec)
    prompts: AgentPromptsSpec = Field(default_factory=AgentPromptsSpec)
    markdown: bool = True
    discovery: bool = True

    @model_validator(mode="after")
    def _default_name(self) -> AgentSpec:
        if not self.name:
            self.name = self.id
        return self

    def request_topic(self, prefix: str) -> str:
        if self.mqtt.request:
            return self.mqtt.request
        return f"{prefix.rstrip('/')}/agents/{self.id}/request"

    def report_topic(self, prefix: str, period: str) -> str:
        if self.mqtt.report:
            return self.mqtt.report.format(period=period)
        return f"{prefix.rstrip('/')}/agents/{self.id}/report/{period}"

    def summary_topic(self, prefix: str, period: str) -> str:
        if self.mqtt.summary:
            return self.mqtt.summary.format(period=period)
        return f"{prefix.rstrip('/')}/agents/{self.id}/summary/{period}"
