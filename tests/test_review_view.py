from __future__ import annotations

from wenveil.docx.package_reader import read_docx
from wenveil.docx.xml_scanner import scan_package
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.services.entity_manager import add_manual_entity, build_entity_manager
from wenveil.web.review_view import (
    REVIEW_COLUMNS,
    REVIEW_MODE_OCCURRENCES,
    apply_dataframe_edits,
    entities_to_dataframe,
)


def test_editable_review_table_updates_global_mapping(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id="word/document.xml:p:1",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.9,
            )
        ],
        scan.segments,
    )
    frame = entities_to_dataframe(
        result.entities,
        view_mode=REVIEW_MODE_OCCURRENCES,
    )
    frame.loc[0, "最终替换值"] = "自定义姓名"
    frame.loc[1, "是否替换"] = False
    apply_dataframe_edits(frame, result.entities)
    assert result.entities[0].replacement == "自定义姓名"
    assert result.entities[0].occurrences[0].enabled
    assert not result.entities[0].occurrences[1].enabled


def test_review_table_defaults_to_one_row_per_sensitive_word(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id="word/document.xml:p:0",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.9,
            )
        ],
        scan.segments,
    )
    frame = entities_to_dataframe(result.entities)
    detail = entities_to_dataframe(
        result.entities,
        view_mode=REVIEW_MODE_OCCURRENCES,
    )
    assert len(frame) == 1
    assert frame.loc[0, "原始文字"] == "张三"
    assert frame.loc[0, "出现次数"] == 4
    assert len(detail) == 4


def test_summary_edit_preserves_existing_per_position_choice(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id="word/document.xml:p:0",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.9,
            )
        ],
        scan.segments,
    )
    result.entities[0].occurrences[1].enabled = False
    frame = entities_to_dataframe(result.entities)
    frame.loc[0, "最终替换值"] = "自定义姓名"
    apply_dataframe_edits(frame, result.entities)
    assert result.entities[0].replacement == "自定义姓名"
    assert result.entities[0].occurrences[0].enabled
    assert not result.entities[0].occurrences[1].enabled

    frame = entities_to_dataframe(result.entities)
    frame.loc[0, "是否替换"] = False
    apply_dataframe_edits(frame, result.entities)
    assert not result.entities[0].enabled
    assert not any(item.enabled for item in result.entities[0].occurrences)


def test_review_table_explains_unified_replacement_without_extra_toggle():
    assert "全文统一" not in REVIEW_COLUMNS
    assert "最终替换值" in REVIEW_COLUMNS


def test_manual_entity_can_target_all_occurrences(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    result = add_manual_entity(
        [],
        scan.segments,
        exact_text="张三",
        entity_type=EntityType.PERSON,
        replacement="某人",
    )
    assert not result.rejected
    assert result.entities[0].replacement == "某人"
    assert len(result.entities[0].occurrences) == 4
