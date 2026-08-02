from __future__ import annotations

import json
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from wenveil.utils.exceptions import ModelResponseError


class EntityType(StrEnum):
    PERSON = "PERSON"
    ADDRESS = "ADDRESS"
    COMPANY = "COMPANY"
    PROJECT = "PROJECT"
    PHONE = "PHONE"
    EMAIL = "EMAIL"
    ID_NUMBER = "ID_NUMBER"
    BANK_ACCOUNT = "BANK_ACCOUNT"
    VEHICLE_PLATE = "VEHICLE_PLATE"
    ORGANIZATION = "ORGANIZATION"
    POSITION = "POSITION"
    AMOUNT = "AMOUNT"
    EQUITY_RATIO = "EQUITY_RATIO"
    DATE = "DATE"
    OTHER_SENSITIVE = "OTHER_SENSITIVE"


class SensitiveEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str = Field(min_length=1)
    exact_text: str = Field(min_length=1)
    entity_type: EntityType
    suggested_replacement: str | None = None
    confidence: float = Field(ge=0, le=1)
    reason: str | None = None

    @field_validator("segment_id", "exact_text")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("字段不得仅包含空白字符。")
        return value


class EntityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[SensitiveEntity]


def parse_entity_response(content: str | None) -> EntityResponse:
    """Strictly parse JSON. Markdown-wrapped output is rejected, never auto-applied."""
    if not content or not content.strip():
        raise ModelResponseError("模型返回了空内容。")
    stripped = content.strip()
    if "```" in stripped:
        raise ModelResponseError("模型返回了 Markdown 代码块，已拒绝自动解析。")
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ModelResponseError("模型返回的内容不是合法 JSON。") from exc
    try:
        return EntityResponse.model_validate(payload)
    except ValidationError as exc:
        raise ModelResponseError("模型返回的 JSON 不符合实体 Schema。") from exc
