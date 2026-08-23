from __future__ import annotations

import hashlib
import json
import shutil

from wenveil.llm.batcher import batch_segments
from wenveil.llm.prompts import SYSTEM_PROMPT
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.docx.text_segment import TextSegment
from wenveil.services.document_service import export_redacted_document, parse_document
from wenveil.services.entity_manager import build_entity_manager
from wenveil.services.filename_service import (
    FILENAME_PART_NAME,
    FILENAME_SEGMENT_ID,
    create_filename_segment,
    redact_output_filename,
)
from wenveil.web.review_view import entities_to_dataframe


def test_filename_segment_contains_only_basename_stem():
    segment = create_filename_segment(r"C:\Users\example-user\张三_示例项目甲.docx")

    assert segment.segment_id == FILENAME_SEGMENT_ID
    assert segment.part_name == FILENAME_PART_NAME
    assert segment.text == "张三_示例项目甲"
    assert "example-user" not in segment.text
    assert not segment.text_nodes
    assert not segment.char_map
    assert FILENAME_SEGMENT_ID in SYSTEM_PROMPT


def test_parsed_filename_is_batched_without_local_path(complex_docx, tmp_path):
    source = tmp_path / "张三_示例项目甲.docx"
    shutil.copy2(complex_docx, source)
    document = parse_document(source)

    segment = document.scan.segments[FILENAME_SEGMENT_ID]
    assert segment.text == "张三_示例项目甲"
    batches = batch_segments(document.scan.segments.values(), 100_000)
    payload = json.dumps(
        [item.to_dict() for batch in batches for item in batch],
        ensure_ascii=False,
    )
    assert '"segment_id": "package:filename"' in payload
    assert "张三_示例项目甲" in payload
    assert str(tmp_path) not in payload


def test_confirmed_filename_entities_redact_export_name(complex_docx, tmp_path):
    source = tmp_path / "张三_示例项目甲.docx"
    shutil.copy2(complex_docx, source)
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    document = parse_document(source)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=FILENAME_SEGMENT_ID,
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.99,
            ),
            SensitiveEntity(
                segment_id=FILENAME_SEGMENT_ID,
                exact_text="示例项目甲",
                entity_type=EntityType.PROJECT,
                confidence=0.98,
            ),
        ],
        document.scan.segments,
    )
    review = entities_to_dataframe(result.entities)
    assert any(FILENAME_PART_NAME in value for value in review["来源部件"])

    artifacts = export_redacted_document(
        document,
        result.entities,
        tmp_path / "张三_示例项目甲_脱敏.docx",
    )

    assert artifacts.docx_path.name == "人员A_项目A_脱敏.docx"
    assert artifacts.docx_path.is_file()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_hash


def test_filename_redaction_respects_disabled_filename_occurrence():
    segment = create_filename_segment("张三_材料.docx")
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=1.0,
            )
        ],
        {segment.segment_id: segment},
    )
    result.entities[0].occurrences[0].enabled = False

    assert redact_output_filename("张三_材料_脱敏.docx", result.entities) == (
        "张三_材料_脱敏.docx"
    )


def test_generic_agreement_title_is_not_a_sensitive_entity():
    segment = create_filename_segment("增资协议之补充协议（二）.docx")
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text="增资协议之补充协议（二）",
                entity_type=EntityType.OTHER_SENSITIVE,
                confidence=0.95,
            )
        ],
        {segment.segment_id: segment},
    )

    assert not result.entities
    assert any("通用文件或协议类型" in message for message in result.rejected)


def test_generic_agreement_title_in_document_text_is_also_ignored():
    segment = TextSegment(
        segment_id="word/document.xml:p:0",
        part_name="word/document.xml",
        text="增资协议之补充协议（二）",
        text_nodes=[],
        char_map=[],
        xml_path="/w:document/w:body/w:p[1]",
    )
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text=segment.text,
                entity_type=EntityType.OTHER_SENSITIVE,
                confidence=0.95,
            )
        ],
        {segment.segment_id: segment},
    )

    assert not result.entities
    assert any("通用文件或协议类型" in message for message in result.rejected)


def test_semantic_filename_keeps_document_purpose_and_removes_parties(
    complex_docx, tmp_path
):
    source_name = "甲方公司v乙方公司补充协议二-示例项目甲0508.docx"
    source = tmp_path / source_name
    shutil.copy2(complex_docx, source)
    document = parse_document(source)
    segment = document.scan.segments[FILENAME_SEGMENT_ID]
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text="甲方公司",
                entity_type=EntityType.COMPANY,
                confidence=0.99,
            ),
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text="乙方公司",
                entity_type=EntityType.COMPANY,
                confidence=0.98,
            ),
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text="示例项目甲",
                entity_type=EntityType.PROJECT,
                confidence=0.97,
            ),
        ],
        document.scan.segments,
    )

    assert redact_output_filename(
        "甲方公司v乙方公司补充协议二-示例项目甲0508_脱敏.docx",
        result.entities,
        source_filename=source_name,
    ) == "补充协议二_脱敏.docx"
    artifacts = export_redacted_document(
        document,
        result.entities,
        tmp_path / "甲方公司v乙方公司补充协议二-示例项目甲0508_脱敏.docx",
    )
    assert artifacts.docx_path.name == "补充协议二_脱敏.docx"
    assert artifacts.docx_path.is_file()


def test_model_whole_filename_with_generic_title_is_rejected():
    segment = create_filename_segment("甲方公司v乙方公司补充协议二-示例项目甲0508.docx")
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment.segment_id,
                exact_text=segment.text,
                entity_type=EntityType.OTHER_SENSITIVE,
                confidence=0.9,
            )
        ],
        {segment.segment_id: segment},
    )

    assert not result.entities
    assert any("完整文件名" in message for message in result.rejected)
