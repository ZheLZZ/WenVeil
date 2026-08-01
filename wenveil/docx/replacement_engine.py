from __future__ import annotations

from dataclasses import dataclass

from lxml import etree

from wenveil.docx.text_segment import TextSegment
from wenveil.docx.xml_scanner import ScanResult
from wenveil.utils.exceptions import ReplacementConflictError


XML_NS = "http://www.w3.org/XML/1998/namespace"
XML_SPACE = f"{{{XML_NS}}}space"


@dataclass(frozen=True)
class TextReplacement:
    segment_id: str
    start: int
    end: int
    replacement: str
    expected_text: str | None = None


def _sync_xml_space(node: etree._Element) -> None:
    text = node.text or ""
    if text and (text[0].isspace() or text[-1].isspace()):
        node.set(XML_SPACE, "preserve")
    else:
        node.attrib.pop(XML_SPACE, None)


def _validate_replacements(
    segment: TextSegment, replacements: list[TextReplacement]
) -> None:
    ascending = sorted(replacements, key=lambda item: (item.start, item.end))
    previous_end = -1
    for item in ascending:
        if item.segment_id != segment.segment_id:
            raise ReplacementConflictError("替换项与逻辑段落不匹配。")
        if item.start < 0 or item.end <= item.start or item.end > len(segment.text):
            raise ReplacementConflictError("替换范围超出逻辑段落。")
        if item.start < previous_end:
            raise ReplacementConflictError("同一逻辑段落内存在重叠替换。")
        if item.expected_text is not None:
            actual = segment.text[item.start : item.end]
            if actual != item.expected_text:
                raise ReplacementConflictError("替换原文与当前逻辑段落不一致。")
        previous_end = item.end


def apply_segment_replacements(
    segment: TextSegment, replacements: list[TextReplacement]
) -> None:
    """Apply non-overlapping replacements from back to front without deleting runs."""
    if not replacements:
        return
    _validate_replacements(segment, replacements)
    for item in sorted(replacements, key=lambda value: value.start, reverse=True):
        start_position = segment.char_map[item.start]
        end_position = segment.char_map[item.end - 1]
        start_node_index = start_position.node_index
        end_node_index = end_position.node_index
        start_node = segment.text_nodes[start_node_index]
        end_node = segment.text_nodes[end_node_index]

        if start_node_index == end_node_index:
            current = start_node.text or ""
            start_node.text = (
                current[: start_position.char_offset]
                + item.replacement
                + current[end_position.char_offset + 1 :]
            )
            _sync_xml_space(start_node)
            continue

        start_text = start_node.text or ""
        start_node.text = start_text[: start_position.char_offset] + item.replacement
        _sync_xml_space(start_node)

        for node_index in range(start_node_index + 1, end_node_index):
            intermediate_node = segment.text_nodes[node_index]
            intermediate_node.text = ""
            _sync_xml_space(intermediate_node)

        end_text = end_node.text or ""
        end_node.text = end_text[end_position.char_offset + 1 :]
        _sync_xml_space(end_node)


def apply_replacements(
    scan: ScanResult, replacements: list[TextReplacement]
) -> dict[str, bytes]:
    grouped: dict[str, list[TextReplacement]] = {}
    for replacement in replacements:
        grouped.setdefault(replacement.segment_id, []).append(replacement)

    changed_parts: set[str] = set()
    for segment_id, items in grouped.items():
        segment = scan.segments.get(segment_id)
        if segment is None:
            raise ReplacementConflictError(f"找不到逻辑段落：{segment_id}")
        apply_segment_replacements(segment, items)
        changed_parts.add(segment.part_name)

    return {
        part_name: scan.parts[part_name].to_bytes()
        for part_name in sorted(changed_parts)
    }
