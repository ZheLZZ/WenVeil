from __future__ import annotations

import pytest

from wenveil.docx.package_reader import read_docx
from wenveil.docx.xml_scanner import scan_package
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.services.entity_manager import (
    build_entity_manager,
    build_replacements,
    resolve_overlapping_occurrences,
)
from wenveil.utils.exceptions import ReplacementConflictError


def _entity(segment_id, text, entity_type=EntityType.PERSON, confidence=0.9):
    return SensitiveEntity(
        segment_id=segment_id,
        exact_text=text,
        entity_type=entity_type,
        confidence=confidence,
    )


def test_rejects_nonexistent_text_and_segment(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [
            _entity("missing", "张三"),
            _entity("word/document.xml:p:0", "不存在的人"),
        ],
        scan.segments,
    )
    assert not result.entities
    assert len(result.rejected) == 2


def test_merges_same_entity_across_segments_and_all_occurrences(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [
            _entity("word/document.xml:p:0", "张三"),
            _entity("word/document.xml:p:1", "张三"),
            _entity("word/footer1.xml:p:0", "张三"),
        ],
        scan.segments,
    )
    assert len(result.entities) == 1
    managed = result.entities[0]
    assert managed.replacement == "人员A"
    assert len(managed.occurrences) == 4
    assert "出现多次" in "".join(managed.conflicts)


def test_one_accepted_entity_discovers_same_literal_globally(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [_entity("word/document.xml:p:0", "张三")],
        scan.segments,
    )
    assert len(result.entities[0].occurrences) == 4
    assert any("全文同词匹配" in "".join(item.conflicts) for item in result.entities[0].occurrences)
    assert not any("重叠" in warning for warning in result.warnings)


def test_duplicates_are_merged_but_marked(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    entity = _entity("word/document.xml:p:0", "张三")
    result = build_entity_manager([entity, entity], scan.segments)
    assert len(result.entities) == 1
    assert "重复" in "".join(result.entities[0].conflicts)
    assert result.warnings


def test_overlapping_and_contained_entities_prefer_longer(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    segment_id = "word/document.xml:p:0"
    result = build_entity_manager(
        [
            _entity(segment_id, "虚构市示例科技有限公司", EntityType.COMPANY),
            _entity(segment_id, "示例科技", EntityType.COMPANY),
            _entity(segment_id, "虚构市", EntityType.ADDRESS),
        ],
        scan.segments,
    )
    by_text = {entity.original_text: entity for entity in result.entities}
    assert by_text["虚构市示例科技有限公司"].occurrences[0].enabled
    assert not by_text["示例科技"].occurrences[0].enabled
    assert not by_text["虚构市"].occurrences[0].enabled
    assert all(entity.occurrences[0].conflicts for entity in result.entities)
    assert any("重叠" in warning for warning in result.warnings)


def test_build_replacements_rejects_user_reenabled_overlap(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    segment_id = "word/document.xml:p:0"
    result = build_entity_manager(
        [
            _entity(segment_id, "虚构市示例科技有限公司", EntityType.COMPANY),
            _entity(segment_id, "示例科技", EntityType.COMPANY),
        ],
        scan.segments,
    )
    for entity in result.entities:
        entity.occurrences[0].enabled = True
    with pytest.raises(ReplacementConflictError):
        build_replacements(result.entities)


def test_overlap_can_be_resolved_automatically_with_longer_entity(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    segment_id = "word/document.xml:p:0"
    result = build_entity_manager(
        [
            _entity(segment_id, "虚构市示例科技有限公司", EntityType.COMPANY),
            _entity(segment_id, "示例科技", EntityType.COMPANY),
        ],
        scan.segments,
    )
    for entity in result.entities:
        entity.enabled = True
        entity.occurrences[0].enabled = True
    assert resolve_overlapping_occurrences(result.entities) == 1
    replacements = build_replacements(result.entities)
    assert [item.expected_text for item in replacements] == ["虚构市示例科技有限公司"]
