from __future__ import annotations

from wenveil.llm.schemas import EntityType
from wenveil.services.entity_manager import TYPE_PREFIX, ManagedEntity, _letters


def mask_text(value: str, entity_type: EntityType) -> str:
    if not value:
        return ""
    if entity_type == EntityType.PHONE and len(value) >= 7:
        return value[:3] + "*" * (len(value) - 7) + value[-4:]
    if entity_type in {EntityType.ID_NUMBER, EntityType.BANK_ACCOUNT} and len(value) >= 8:
        return value[:4] + "*" * (len(value) - 8) + value[-4:]
    if entity_type == EntityType.EQUITY_RATIO and value[-1:] in {"%", "％"}:
        return "*" * (len(value) - 1) + value[-1]
    if len(value) <= 2:
        return "*" * len(value)
    return value[0] + "*" * (len(value) - 2) + value[-1]


def apply_masking_strategy(entities: list[ManagedEntity]) -> None:
    for entity in entities:
        entity.replacement = mask_text(entity.original_text, entity.entity_type)


def apply_numbering_strategy(entities: list[ManagedEntity]) -> None:
    counters: dict[EntityType, int] = {}
    for entity in entities:
        counters[entity.entity_type] = counters.get(entity.entity_type, 0) + 1
        entity.replacement = TYPE_PREFIX[entity.entity_type] + _letters(
            counters[entity.entity_type]
        )
