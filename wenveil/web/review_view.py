from __future__ import annotations

from collections import defaultdict
from typing import Any

import pandas as pd

from wenveil.services.entity_manager import ManagedEntity


REVIEW_COLUMNS = [
    "是否替换",
    "原始文字",
    "实体类型",
    "建议替换值",
    "最终替换值",
    "出现次数",
    "置信度",
    "来源部件",
    "segment",
    "前后文",
    "识别理由",
    "冲突",
    "实体ID",
    "位置ID",
]


def entities_to_dataframe(
    entities: list[ManagedEntity],
    *,
    entity_type: str = "全部",
    min_confidence: float = 0.0,
    search: str = "",
) -> pd.DataFrame:
    rows: list[list[Any]] = []
    for entity in entities:
        if entity_type != "全部" and entity.entity_type.value != entity_type:
            continue
        if entity.confidence < min_confidence:
            continue
        if search and search not in entity.original_text:
            continue
        occurrence_count = len(entity.occurrences)
        for occurrence in entity.occurrences:
            conflicts = entity.conflicts + occurrence.conflicts
            rows.append(
                [
                    entity.enabled and occurrence.enabled,
                    entity.original_text,
                    entity.entity_type.value,
                    entity.suggested_replacement or "",
                    entity.replacement,
                    occurrence_count,
                    round(entity.confidence, 4),
                    occurrence.part_name,
                    occurrence.segment_id,
                    occurrence.context,
                    entity.reason or "",
                    "；".join(conflicts),
                    entity.entity_id,
                    occurrence.occurrence_id,
                ]
            )
    return pd.DataFrame(rows, columns=REVIEW_COLUMNS)


def apply_dataframe_edits(data: Any, entities: list[ManagedEntity]) -> list[str]:
    if data is None:
        return []
    frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data, columns=REVIEW_COLUMNS)
    by_entity = {entity.entity_id: entity for entity in entities}
    by_occurrence = {
        occurrence.occurrence_id: (entity, occurrence)
        for entity in entities
        for occurrence in entity.occurrences
    }
    replacement_candidates: dict[str, list[str]] = defaultdict(list)
    warnings: list[str] = []
    for _, row in frame.iterrows():
        entity_id = str(row.get("实体ID", ""))
        occurrence_id = str(row.get("位置ID", ""))
        pair = by_occurrence.get(occurrence_id)
        if pair is None or pair[0].entity_id != entity_id:
            warnings.append("忽略了一行缺少有效内部标识的表格数据。")
            continue
        entity, occurrence = pair
        occurrence.enabled = bool(row.get("是否替换", True))
        replacement_candidates[entity_id].append(str(row.get("最终替换值", "")))

    for entity_id, candidates in replacement_candidates.items():
        entity = by_entity[entity_id]
        changed = [value for value in candidates if value != entity.replacement]
        selected = changed[0] if changed else candidates[0]
        entity.replacement = selected
        entity.enabled = any(occurrence.enabled for occurrence in entity.occurrences)
    return warnings
