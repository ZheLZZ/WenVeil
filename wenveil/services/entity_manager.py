from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import re
from typing import Iterable

from wenveil.docx.replacement_engine import TextReplacement
from wenveil.docx.text_segment import TextSegment
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.services.filename_service import FILENAME_SEGMENT_ID
from wenveil.utils.exceptions import ReplacementConflictError


TYPE_PREFIX: dict[EntityType, str] = {
    EntityType.PERSON: "人员",
    EntityType.ADDRESS: "地址",
    EntityType.COMPANY: "公司",
    EntityType.PROJECT: "项目",
    EntityType.PHONE: "电话",
    EntityType.EMAIL: "邮箱",
    EntityType.ID_NUMBER: "身份证号",
    EntityType.BANK_ACCOUNT: "银行账户",
    EntityType.VEHICLE_PLATE: "车牌",
    EntityType.ORGANIZATION: "机构",
    EntityType.POSITION: "职位",
    EntityType.AMOUNT: "金额",
    EntityType.EQUITY_RATIO: "股权比例",
    EntityType.DATE: "日期",
    EntityType.OTHER_SENSITIVE: "敏感信息",
}

_GENERIC_DOCUMENT_LABELS = tuple(
    sorted(
        {
            "股东大会决议",
            "董事会决议",
            "股东会决议",
            "尽职调查清单",
            "战略合作协议",
            "股权转让协议",
            "增资补充协议",
            "增资协议",
            "补充协议",
            "投资协议",
            "合作协议",
            "框架协议",
            "保密协议",
            "服务协议",
            "采购协议",
            "销售协议",
            "借款协议",
            "审计报告",
            "评估报告",
            "验资报告",
            "工作报告",
            "会议纪要",
            "法律意见书",
            "尽调清单",
            "情况说明",
            "申请文件",
            "确认函",
            "说明函",
            "通知函",
            "承诺书",
            "备忘录",
            "最终版本",
            "最终版",
            "修订版",
            "协议",
            "合同",
            "报告",
            "清单",
            "纪要",
            "决议",
            "说明",
            "方案",
            "申请",
            "通知",
            "附件",
            "草案",
            "终稿",
            "定稿",
            "版本",
            "文件",
        },
        key=len,
        reverse=True,
    )
)
_GENERIC_LABEL_FILLER = re.compile(
    r"[\s_\-—–·.,，。:：;；/\\()（）\[\]【】<>《》]+|"
    r"(?:之|与|及|和|的|第)|[0-9一二三四五六七八九十百〇零IVXivx]+"
)


def _contains_generic_document_label(text: str) -> bool:
    return any(label in text for label in _GENERIC_DOCUMENT_LABELS)


def _is_generic_document_label(text: str) -> bool:
    remainder = text
    for label in _GENERIC_DOCUMENT_LABELS:
        remainder = remainder.replace(label, "")
    return not _GENERIC_LABEL_FILLER.sub("", remainder)


def _letters(index: int) -> str:
    result = ""
    value = index
    while value:
        value, remainder = divmod(value - 1, 26)
        result = chr(65 + remainder) + result
    return result


@dataclass
class EntityOccurrence:
    occurrence_id: str
    segment_id: str
    part_name: str
    start: int
    end: int
    context: str
    enabled: bool = True
    preferred: bool = True
    conflicts: list[str] = field(default_factory=list)


@dataclass
class ManagedEntity:
    entity_id: str
    original_text: str
    entity_type: EntityType
    replacement: str
    suggested_replacement: str | None
    confidence: float
    reason: str | None
    occurrences: list[EntityOccurrence] = field(default_factory=list)
    enabled: bool = True
    conflicts: list[str] = field(default_factory=list)


@dataclass
class EntityValidationResult:
    entities: list[ManagedEntity]
    rejected: list[str]
    warnings: list[str]


def _stable_id(prefix: str, *parts: object) -> str:
    digest = sha256("\x1f".join(str(part) for part in parts).encode()).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _document_order(segments: dict[str, TextSegment]) -> dict[str, int]:
    return {segment_id: index for index, segment_id in enumerate(segments)}


def build_entity_manager(
    model_entities: Iterable[SensitiveEntity],
    segments: dict[str, TextSegment],
) -> EntityValidationResult:
    rejected: list[str] = []
    warnings: list[str] = []
    order = _document_order(segments)
    accepted: list[tuple[SensitiveEntity, list[tuple[int, int]]]] = []
    seen_responses: set[tuple[str, str, EntityType]] = set()
    duplicate_keys: set[tuple[str, str, EntityType]] = set()

    for entity in model_entities:
        segment = segments.get(entity.segment_id)
        if segment is None:
            rejected.append("模型返回了不存在的 segment_id。")
            continue
        if not entity.exact_text:
            rejected.append("模型返回了空实体。")
            continue
        occurrences = segment.find_all(entity.exact_text)
        if not occurrences:
            rejected.append("模型返回了原文中不存在的实体。")
            continue
        if _is_generic_document_label(entity.exact_text):
            rejected.append("模型将通用文件或协议类型误判为敏感实体，已安全忽略。")
            continue
        if (
            entity.segment_id == FILENAME_SEGMENT_ID
            and entity.exact_text == segment.text
            and _contains_generic_document_label(entity.exact_text)
        ):
            rejected.append("模型返回了包含通用标题的完整文件名，已安全忽略。")
            continue
        key = (entity.segment_id, entity.exact_text, entity.entity_type)
        if key in seen_responses:
            duplicate_keys.add(key)
            continue
        seen_responses.add(key)
        accepted.append((entity, occurrences))

    accepted.sort(
        key=lambda item: (
            order[item[0].segment_id],
            item[1][0][0],
            -len(item[0].exact_text),
            item[0].exact_text,
        )
    )

    type_counts: dict[EntityType, int] = {}
    managed_by_text: dict[str, ManagedEntity] = {}
    occurrence_seen: dict[str, set[tuple[str, int, int]]] = {}
    for entity, occurrences in accepted:
        managed = managed_by_text.get(entity.exact_text)
        if managed is None:
            type_counts[entity.entity_type] = type_counts.get(entity.entity_type, 0) + 1
            replacement = TYPE_PREFIX[entity.entity_type] + _letters(
                type_counts[entity.entity_type]
            )
            managed = ManagedEntity(
                entity_id=_stable_id("entity", entity.exact_text),
                original_text=entity.exact_text,
                entity_type=entity.entity_type,
                replacement=replacement,
                suggested_replacement=entity.suggested_replacement,
                confidence=entity.confidence,
                reason=entity.reason,
            )
            managed_by_text[entity.exact_text] = managed
            occurrence_seen[managed.entity_id] = set()
        else:
            managed.confidence = max(managed.confidence, entity.confidence)
            if managed.entity_type != entity.entity_type:
                message = "同一原文被识别为不同实体类型。"
                if message not in managed.conflicts:
                    managed.conflicts.append(message)

        if (entity.segment_id, entity.exact_text, entity.entity_type) in duplicate_keys:
            message = "模型重复返回该实体。"
            if message not in managed.conflicts:
                managed.conflicts.append(message)

        segment = segments[entity.segment_id]
        for start, end in occurrences:
            occurrence_key = (entity.segment_id, start, end)
            if occurrence_key in occurrence_seen[managed.entity_id]:
                continue
            occurrence_seen[managed.entity_id].add(occurrence_key)
            context_start = max(0, start - 24)
            context_end = min(len(segment.text), end + 24)
            managed.occurrences.append(
                EntityOccurrence(
                    occurrence_id=_stable_id(
                        "occ", managed.entity_id, entity.segment_id, start, end
                    ),
                    segment_id=entity.segment_id,
                    part_name=segment.part_name,
                    start=start,
                    end=end,
                    context=segment.text[context_start:context_end],
                )
            )
        if len(occurrences) > 1:
            message = "同一实体在该段出现多次，已列出全部位置供复核。"
            if message not in managed.conflicts:
                managed.conflicts.append(message)

    # Once an exact entity is accepted anywhere, expose every literal occurrence
    # in the document for review so the same global mapping can be applied safely.
    for managed in managed_by_text.values():
        known = occurrence_seen[managed.entity_id]
        for segment in segments.values():
            for start, end in segment.find_all(managed.original_text):
                key = (segment.segment_id, start, end)
                if key in known:
                    continue
                known.add(key)
                context_start = max(0, start - 24)
                context_end = min(len(segment.text), end + 24)
                managed.occurrences.append(
                    EntityOccurrence(
                        occurrence_id=_stable_id(
                            "occ", managed.entity_id, segment.segment_id, start, end
                        ),
                        segment_id=segment.segment_id,
                        part_name=segment.part_name,
                        start=start,
                        end=end,
                        context=segment.text[context_start:context_end],
                        conflicts=["该位置由全文同词匹配补充，请人工确认上下文。"],
                    )
                )

    entities = list(managed_by_text.values())
    all_occurrences = [
        (entity, occurrence)
        for entity in entities
        for occurrence in entity.occurrences
    ]
    for index, (left_entity, left) in enumerate(all_occurrences):
        for right_entity, right in all_occurrences[index + 1 :]:
            if left.segment_id != right.segment_id:
                continue
            if left.end <= right.start or right.end <= left.start:
                continue
            if left.start == right.start and left.end == right.end:
                continue
            left_message = f"与“{right_entity.original_text}”范围重叠。"
            right_message = f"与“{left_entity.original_text}”范围重叠。"
            if left_message not in left.conflicts:
                left.conflicts.append(left_message)
            if right_message not in right.conflicts:
                right.conflicts.append(right_message)
            left_length = left.end - left.start
            right_length = right.end - right.start
            if left_length > right_length:
                right.preferred = False
                right.enabled = False
            elif right_length > left_length:
                left.preferred = False
                left.enabled = False

    if duplicate_keys:
        warnings.append(f"模型重复返回 {len(duplicate_keys)} 组实体，已合并并标记。")
    overlap_count = sum(bool(occurrence.conflicts) for _, occurrence in all_occurrences)
    if overlap_count:
        warnings.append("发现包含或重叠实体；较长实体默认优先，其他项仍保留供复核。")
    return EntityValidationResult(entities, rejected, warnings)


def build_replacements(entities: Iterable[ManagedEntity]) -> list[TextReplacement]:
    replacements: list[TextReplacement] = []
    occupied: dict[str, list[tuple[int, int]]] = {}
    for entity in entities:
        if not entity.enabled:
            continue
        for occurrence in entity.occurrences:
            if not occurrence.enabled:
                continue
            ranges = occupied.setdefault(occurrence.segment_id, [])
            if any(
                occurrence.start < existing_end and existing_start < occurrence.end
                for existing_start, existing_end in ranges
            ):
                raise ReplacementConflictError("存在尚未解决的重叠替换项。")
            ranges.append((occurrence.start, occurrence.end))
            replacements.append(
                TextReplacement(
                    segment_id=occurrence.segment_id,
                    start=occurrence.start,
                    end=occurrence.end,
                    replacement=entity.replacement,
                    expected_text=entity.original_text,
                )
            )
    return replacements


def resolve_overlapping_occurrences(entities: Iterable[ManagedEntity]) -> int:
    """Disable lower-priority overlapping positions without deleting review rows."""
    entity_list = list(entities)
    by_segment: dict[str, list[tuple[ManagedEntity, EntityOccurrence]]] = {}
    for entity in entity_list:
        if not entity.enabled:
            continue
        for occurrence in entity.occurrences:
            if occurrence.enabled:
                by_segment.setdefault(occurrence.segment_id, []).append(
                    (entity, occurrence)
                )

    disabled_count = 0
    for candidates in by_segment.values():
        candidates.sort(
            key=lambda item: (
                -(item[1].end - item[1].start),
                -item[0].confidence,
                item[1].start,
                item[0].original_text,
                item[1].occurrence_id,
            )
        )
        accepted: list[tuple[ManagedEntity, EntityOccurrence]] = []
        for entity, occurrence in candidates:
            winner = next(
                (
                    item
                    for item in accepted
                    if occurrence.start < item[1].end
                    and item[1].start < occurrence.end
                ),
                None,
            )
            if winner is None:
                accepted.append((entity, occurrence))
                continue
            occurrence.enabled = False
            occurrence.preferred = False
            disabled_count += 1
            message = f"已自动停用：与更完整实体“{winner[0].original_text}”重叠。"
            if message not in occurrence.conflicts:
                occurrence.conflicts.append(message)

    for entity in entity_list:
        if entity.enabled and not any(item.enabled for item in entity.occurrences):
            entity.enabled = False
    return disabled_count


def add_manual_entity(
    entities: list[ManagedEntity],
    segments: dict[str, TextSegment],
    *,
    exact_text: str,
    entity_type: EntityType,
    replacement: str | None = None,
    segment_id: str | None = None,
) -> EntityValidationResult:
    """Rebuild deterministically with a user-supplied entity and preserve edits."""
    text = exact_text
    if not text:
        return EntityValidationResult(entities, ["手动新增的原始文字不能为空。"], [])
    preserved = {entity.original_text: entity for entity in entities}
    model_entities: list[SensitiveEntity] = []
    for entity in entities:
        seen_segments: set[str] = set()
        for occurrence in entity.occurrences:
            if occurrence.segment_id in seen_segments:
                continue
            seen_segments.add(occurrence.segment_id)
            model_entities.append(
                SensitiveEntity(
                    segment_id=occurrence.segment_id,
                    exact_text=entity.original_text,
                    entity_type=entity.entity_type,
                    suggested_replacement=entity.suggested_replacement,
                    confidence=entity.confidence,
                    reason=entity.reason,
                )
            )

    target_segments = (
        [segments[segment_id]] if segment_id and segment_id in segments else segments.values()
    )
    found = False
    for segment in target_segments:
        if text in segment.text:
            found = True
            model_entities.append(
                SensitiveEntity(
                    segment_id=segment.segment_id,
                    exact_text=text,
                    entity_type=entity_type,
                    suggested_replacement=replacement,
                    confidence=1.0,
                    reason="用户手动新增",
                )
            )
    if not found:
        return EntityValidationResult(entities, ["手动新增的文字未在指定范围内找到。"], [])

    rebuilt = build_entity_manager(model_entities, segments)
    for entity in rebuilt.entities:
        old = preserved.get(entity.original_text)
        if old is not None:
            entity.replacement = old.replacement
            entity.enabled = old.enabled
            old_occurrences = {
                (occ.segment_id, occ.start, occ.end): occ for occ in old.occurrences
            }
            for occurrence in entity.occurrences:
                old_occurrence = old_occurrences.get(
                    (occurrence.segment_id, occurrence.start, occurrence.end)
                )
                if old_occurrence is not None:
                    occurrence.enabled = old_occurrence.enabled
        elif replacement is not None:
            entity.replacement = replacement
    return rebuilt
