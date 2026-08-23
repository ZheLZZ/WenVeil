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

REVIEW_MODE_SUMMARY = "按敏感词汇总"
REVIEW_MODE_OCCURRENCES = "按出现位置"
REVIEW_MODES = [REVIEW_MODE_SUMMARY, REVIEW_MODE_OCCURRENCES]
_SUMMARY_POSITION_PREFIX = "summary:"


def _unique_messages(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _checkbox_value(value: Any, default: bool) -> bool:
    if value is None or pd.isna(value):
        return default
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"", "0", "false", "no", "off"}:
            return False
        if normalized in {"1", "true", "yes", "on"}:
            return True
    return bool(value)


def _text_value(value: Any) -> str:
    return "" if value is None or pd.isna(value) else str(value)


def _summary_position_id(entity: ManagedEntity, state: str) -> str:
    return f"{_SUMMARY_POSITION_PREFIX}{entity.entity_id}:{state}"


def _summary_row(entity: ManagedEntity) -> list[Any]:
    enabled_states = [entity.enabled and occurrence.enabled for occurrence in entity.occurrences]
    if enabled_states and all(enabled_states):
        state = "all"
    elif any(enabled_states):
        state = "mixed"
    else:
        state = "none"

    occurrence_count = len(entity.occurrences)
    part_names = _unique_messages(
        [occurrence.part_name for occurrence in entity.occurrences]
    )
    all_conflicts = _unique_messages(
        entity.conflicts
        + [
            conflict
            for occurrence in entity.occurrences
            for conflict in occurrence.conflicts
        ]
    )
    if occurrence_count == 1:
        segment_text = entity.occurrences[0].segment_id
        context = entity.occurrences[0].context
    else:
        segment_text = f"共 {occurrence_count} 个位置"
        context = "切换到“按出现位置”可逐项查看或保留某一次出现。"

    return [
        any(enabled_states),
        entity.original_text,
        entity.entity_type.value,
        entity.suggested_replacement or "",
        entity.replacement,
        occurrence_count,
        round(entity.confidence, 4),
        "、".join(part_names),
        segment_text,
        context,
        entity.reason or "",
        "；".join(all_conflicts),
        entity.entity_id,
        _summary_position_id(entity, state),
    ]


def entities_to_dataframe(
    entities: list[ManagedEntity],
    *,
    entity_type: str = "全部",
    min_confidence: float = 0.0,
    search: str = "",
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> pd.DataFrame:
    rows: list[list[Any]] = []
    for entity in entities:
        if entity_type != "全部" and entity.entity_type.value != entity_type:
            continue
        if entity.confidence < min_confidence:
            continue
        if search and search not in entity.original_text:
            continue
        if view_mode != REVIEW_MODE_OCCURRENCES:
            rows.append(_summary_row(entity))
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
        entity = by_entity.get(entity_id)
        if entity is None:
            warnings.append("忽略了一行缺少有效内部标识的表格数据。")
            continue
        if occurrence_id.startswith(_SUMMARY_POSITION_PREFIX):
            prefix = f"{_SUMMARY_POSITION_PREFIX}{entity_id}:"
            if not occurrence_id.startswith(prefix):
                warnings.append("忽略了一行缺少有效内部标识的表格数据。")
                continue
            original_state = occurrence_id[len(prefix) :]
            original_enabled = original_state in {"all", "mixed"}
            submitted_enabled = _checkbox_value(
                row.get("是否替换", original_enabled),
                original_enabled,
            )
            if submitted_enabled != original_enabled:
                for occurrence in entity.occurrences:
                    occurrence.enabled = submitted_enabled
            entity.enabled = any(occurrence.enabled for occurrence in entity.occurrences)
            replacement_candidates[entity_id].append(
                _text_value(row.get("最终替换值", ""))
            )
            continue

        pair = by_occurrence.get(occurrence_id)
        if pair is None or pair[0].entity_id != entity_id:
            warnings.append("忽略了一行缺少有效内部标识的表格数据。")
            continue
        _, occurrence = pair
        occurrence.enabled = _checkbox_value(row.get("是否替换", True), True)
        replacement_candidates[entity_id].append(
            _text_value(row.get("最终替换值", ""))
        )

    for entity_id, candidates in replacement_candidates.items():
        entity = by_entity[entity_id]
        changed = [value for value in candidates if value != entity.replacement]
        selected = changed[0] if changed else candidates[0]
        entity.replacement = selected
        entity.enabled = any(occurrence.enabled for occurrence in entity.occurrences)
    return warnings
