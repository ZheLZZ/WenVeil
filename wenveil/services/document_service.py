from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from wenveil.docx.package_reader import PackageSnapshot, read_docx
from wenveil.docx.package_writer import write_docx_copy
from wenveil.docx.replacement_engine import apply_replacements
from wenveil.docx.risk_detector import RiskReport, detect_risks
from wenveil.docx.validator import validate_docx_package
from wenveil.docx.xml_scanner import ScanResult, scan_package
from wenveil.services.entity_manager import (
    ManagedEntity,
    build_replacements,
    resolve_overlapping_occurrences,
)
from wenveil.services.filename_service import (
    FILENAME_SEGMENT_ID,
    add_filename_segment,
    redact_output_filename,
)
from wenveil.utils.exceptions import PackageValidationError


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class ParsedDocument:
    package: PackageSnapshot
    scan: ScanResult
    risk: RiskReport
    source_hash: str


@dataclass(frozen=True)
class ExportArtifacts:
    docx_path: Path
    entity_json_path: Path | None = None
    risk_json_path: Path | None = None
    auto_resolved_conflicts: int = 0

    def files(self) -> list[str]:
        return [
            str(path)
            for path in (self.docx_path, self.entity_json_path, self.risk_json_path)
            if path is not None
        ]


def parse_document(path: str | Path) -> ParsedDocument:
    package = read_docx(path)
    scan = scan_package(package.entries)
    risk = detect_risks(package.entries, scan)
    # This is model/review metadata rather than OOXML. Only the basename stem is
    # exposed; the local directory and Windows user name remain private.
    add_filename_segment(scan.segments, package.source_path.name)
    return ParsedDocument(package, scan, risk, file_sha256(package.source_path))


def _entity_export_data(entities: list[ManagedEntity]) -> list[dict[str, object]]:
    data: list[dict[str, object]] = []
    for entity in entities:
        item = asdict(entity)
        item["entity_type"] = entity.entity_type.value
        data.append(item)
    return data


def export_redacted_document(
    document: ParsedDocument,
    entities: list[ManagedEntity],
    output_path: str | Path,
    *,
    export_entities: bool = False,
    export_risk_report: bool = False,
) -> ExportArtifacts:
    source = document.package.source_path
    if file_sha256(source) != document.source_hash:
        raise PackageValidationError("原文件自解析后发生变化，已停止导出。")

    # Always rescan pristine source bytes so repeated exports cannot reuse mutated XML.
    fresh_package = read_docx(source)
    fresh_scan = scan_package(fresh_package.entries)
    auto_resolved_conflicts = resolve_overlapping_occurrences(entities)
    replacements = build_replacements(entities)
    filename_replacements = [
        item for item in replacements if item.segment_id == FILENAME_SEGMENT_ID
    ]
    document_replacements = [
        item for item in replacements if item.segment_id != FILENAME_SEGMENT_ID
    ]
    filename_segment = document.scan.segments.get(FILENAME_SEGMENT_ID)
    for replacement in filename_replacements:
        if (
            filename_segment is None
            or filename_segment.text[replacement.start : replacement.end]
            != replacement.expected_text
        ):
            raise PackageValidationError("至少一个文件名替换项已无法准确定位。")
    for replacement in document_replacements:
        segment = fresh_scan.segments.get(replacement.segment_id)
        if segment is None or segment.text[replacement.start : replacement.end] != replacement.expected_text:
            raise PackageValidationError("至少一个替换项已无法在原文中准确定位。")
    updated_parts = apply_replacements(fresh_scan, document_replacements)
    requested_output = Path(output_path)
    redacted_output = requested_output.with_name(
        redact_output_filename(
            requested_output.name,
            entities,
            source_filename=source.name,
        )
    )
    output = write_docx_copy(source, redacted_output, updated_parts, overwrite=True)
    validation = validate_docx_package(output)
    if not validation.valid:
        raise PackageValidationError("；".join(validation.errors))
    if file_sha256(source) != document.source_hash:
        raise PackageValidationError("导出期间原文件发生变化。")

    entity_path: Path | None = None
    risk_path: Path | None = None
    if export_entities:
        entity_path = output.with_name(output.stem + "_实体清单.json")
        entity_path.write_text(
            json.dumps(_entity_export_data(entities), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if export_risk_report:
        risk_path = output.with_name(output.stem + "_风险报告.json")
        risk_path.write_text(
            json.dumps(document.risk.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return ExportArtifacts(
        output,
        entity_path,
        risk_path,
        auto_resolved_conflicts,
    )
