from __future__ import annotations

import hashlib
import json

from wenveil.docx.package_reader import read_docx
from wenveil.docx.xml_scanner import scan_package
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.services.document_service import export_redacted_document, parse_document
from wenveil.services.entity_manager import build_entity_manager


def test_end_to_end_export_and_optional_reports(complex_docx, tmp_path):
    original_hash = hashlib.sha256(complex_docx.read_bytes()).hexdigest()
    document = parse_document(complex_docx)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id="word/document.xml:p:0",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.99,
            ),
            SensitiveEntity(
                segment_id="word/document.xml:p:1",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=0.98,
            ),
        ],
        document.scan.segments,
    )
    output = tmp_path / "result.docx"
    artifacts = export_redacted_document(
        document,
        result.entities,
        output,
        export_entities=True,
        export_risk_report=True,
    )
    assert hashlib.sha256(complex_docx.read_bytes()).hexdigest() == original_hash
    assert artifacts.docx_path.is_file()
    assert artifacts.entity_json_path and artifacts.entity_json_path.is_file()
    assert artifacts.risk_json_path and artifacts.risk_json_path.is_file()
    assert json.loads(artifacts.entity_json_path.read_text(encoding="utf-8"))[0]["replacement"] == "人员A"
    exported = scan_package(read_docx(output).entries)
    assert "人员A" in exported.segments["word/document.xml:p:0"].text
    assert exported.segments["word/document.xml:p:1"].text.count("人员A") == 2


def test_repeated_export_rescans_pristine_source(complex_docx, tmp_path):
    document = parse_document(complex_docx)
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id="word/document.xml:p:0",
                exact_text="张三",
                entity_type=EntityType.PERSON,
                confidence=1,
            )
        ],
        document.scan.segments,
    )
    first = export_redacted_document(document, result.entities, tmp_path / "first.docx")
    second = export_redacted_document(document, result.entities, tmp_path / "second.docx")
    assert first.docx_path.read_bytes() == second.docx_path.read_bytes()


def test_export_auto_resolves_reenabled_overlap(complex_docx, tmp_path):
    document = parse_document(complex_docx)
    segment_id = "word/document.xml:p:0"
    result = build_entity_manager(
        [
            SensitiveEntity(
                segment_id=segment_id,
                exact_text="虚构市示例科技有限公司",
                entity_type=EntityType.COMPANY,
                confidence=0.98,
            ),
            SensitiveEntity(
                segment_id=segment_id,
                exact_text="示例科技",
                entity_type=EntityType.COMPANY,
                confidence=0.9,
            ),
        ],
        document.scan.segments,
    )
    for entity in result.entities:
        entity.enabled = True
        for occurrence in entity.occurrences:
            occurrence.enabled = True
    artifacts = export_redacted_document(
        document, result.entities, tmp_path / "auto-resolved.docx"
    )
    assert artifacts.auto_resolved_conflicts == 1
    assert artifacts.docx_path.is_file()
