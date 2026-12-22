"""Notification template request schemas."""
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TemplateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_code: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    channel: str = Field(pattern="^(SMS|WHATSAPP|EMAIL)$")
    event_name: str = Field(min_length=2, max_length=120)
    language: str = Field(pattern="^(English|Telugu)$")
    variables: list[str] = Field(default_factory=list)
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    effective_from: date | None = None
    effective_to: date | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    change_reason: str | None = Field(default=None, max_length=500)
    current_status: Literal["ACTIVE", "INACTIVE"] | None = None
