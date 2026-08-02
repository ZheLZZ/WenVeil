from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from wenveil.docx.text_segment import TextSegment

if TYPE_CHECKING:
    from wenveil.services.entity_manager import ManagedEntity


FILENAME_SEGMENT_ID = "package:filename"
FILENAME_PART_NAME = "文件名（不含扩展名）"

_INVALID_WINDOWS_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_EMPTY_BRACKETS = re.compile(r"(?:\(\s*\)|（\s*）|\[\s*\]|【\s*】)")
_SEPARATOR_RUN = re.compile(r"[\s_\-—–·.,，。:：;；/\\]+")
_TRAILING_FILE_DATE = re.compile(r"(?:[_-]?)(?:20\d{6}|\d{8}|\d{4})$")
_DOCUMENT_PURPOSE_TERMS = (
    "协议",
    "合同",
    "报告",
    "清单",
    "纪要",
    "决议",
    "备忘录",
    "意见书",
    "承诺书",
    "确认函",
    "说明",
    "方案",
    "申请",
    "通知",
    "材料",
    "附件",
    "文件",
)
_RESERVED_WINDOWS_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}


def create_filename_segment(filename: str) -> TextSegment:
    """Create a model-only segment containing the basename stem, never its path."""
    stem = Path(filename).name
    if stem.lower().endswith(".docx"):
        stem = stem[:-5]
    return TextSegment(
        segment_id=FILENAME_SEGMENT_ID,
        part_name=FILENAME_PART_NAME,
        text=stem,
        text_nodes=[],
        char_map=[],
        xml_path=FILENAME_SEGMENT_ID,
    )


def add_filename_segment(
    segments: dict[str, TextSegment], filename: str
) -> TextSegment:
    segment = create_filename_segment(filename)
    if segment.text.strip():
        existing = list(segments.items())
        segments.clear()
        segments[segment.segment_id] = segment
        segments.update(existing)
    return segment


def _filename_replacement_pairs(
    entities: Iterable[ManagedEntity],
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for entity in entities:
        if not entity.enabled:
            continue
        if not any(
            occurrence.enabled and occurrence.segment_id == FILENAME_SEGMENT_ID
            for occurrence in entity.occurrences
        ):
            continue
        pairs.append((entity.original_text, entity.replacement))
    return sorted(pairs, key=lambda item: (-len(item[0]), item[0]))


def _docx_stem(filename: str) -> str:
    basename = Path(filename or "").name
    return basename[:-5] if basename.lower().endswith(".docx") else basename


def _clean_semantic_filename(text: str) -> str:
    cleaned = _EMPTY_BRACKETS.sub("", text)
    cleaned = _SEPARATOR_RUN.sub("_", cleaned).strip("_ .vV")
    cleaned = re.sub(r"^[vV]+(?=[\u4e00-\u9fff])", "", cleaned)
    if any(term in cleaned for term in _DOCUMENT_PURPOSE_TERMS):
        cleaned = _TRAILING_FILE_DATE.sub("", cleaned).rstrip("_ .")
    return cleaned


def redact_output_filename(
    requested_name: str,
    entities: Iterable[ManagedEntity],
    *,
    source_filename: str | None = None,
) -> str:
    """Redact a DOCX basename while preserving a useful document-purpose label."""
    stem = _docx_stem(requested_name)
    pairs = _filename_replacement_pairs(entities)
    direct_stem = stem
    for original_text, replacement in pairs:
        direct_stem = direct_stem.replace(original_text, replacement)

    source_stem = _docx_stem(source_filename or "")
    is_default_name = bool(source_stem) and stem in {
        source_stem,
        f"{source_stem}_脱敏",
    }
    if pairs and is_default_name:
        semantic_stem = source_stem
        for original_text, _replacement in pairs:
            semantic_stem = semantic_stem.replace(original_text, "")
        semantic_stem = _clean_semantic_filename(semantic_stem)
        if semantic_stem and any(
            term in semantic_stem for term in _DOCUMENT_PURPOSE_TERMS
        ):
            stem = f"{semantic_stem}_脱敏"
        else:
            stem = direct_stem
    else:
        stem = direct_stem

    stem = _INVALID_WINDOWS_FILENAME_CHARS.sub("_", stem).strip(" .")
    if not stem:
        stem = "脱敏文档"
    if stem.upper() in _RESERVED_WINDOWS_NAMES:
        stem = f"_{stem}"
    # Leave margin for temporary workspace paths and optional report suffixes.
    stem = stem[:180].rstrip(" .") or "脱敏文档"
    return f"{stem}.docx"
