from __future__ import annotations

from dataclasses import dataclass

from lxml import etree
from lxml.etree import _Element, _ElementTree

from wenveil.docx.part_discovery import DiscoveredPart, NS, W_NS, discover_text_parts
from wenveil.docx.text_segment import TextPosition, TextSegment
from wenveil.utils.exceptions import XmlPartError


@dataclass
class ParsedPart:
    descriptor: DiscoveredPart
    tree: _ElementTree
    segments: list[TextSegment]
    encoding: str

    def to_bytes(self) -> bytes:
        return etree.tostring(
            self.tree,
            encoding=self.encoding or "UTF-8",
            xml_declaration=True,
        )


@dataclass
class ScanResult:
    parts: dict[str, ParsedPart]
    segments: dict[str, TextSegment]
    parse_errors: dict[str, str]

    @property
    def character_count(self) -> int:
        return sum(len(segment.text) for segment in self.segments.values())


def _nearest_paragraph(node: _Element) -> _Element | None:
    parent = node.getparent()
    paragraph_tag = f"{{{W_NS}}}p"
    while parent is not None:
        if parent.tag == paragraph_tag:
            return parent
        parent = parent.getparent()
    return None


def _is_visible_text_node(node: _Element, paragraph: _Element) -> bool:
    if _nearest_paragraph(node) is not paragraph:
        return False
    deleted_tag = f"{{{W_NS}}}del"
    parent = node.getparent()
    while parent is not None and parent is not paragraph:
        if parent.tag == deleted_tag:
            return False
        parent = parent.getparent()
    return True


def _segment_from_paragraph(
    part_name: str,
    paragraph_index: int,
    paragraph: _Element,
    tree: _ElementTree,
) -> TextSegment:
    nodes = [
        node
        for node in paragraph.xpath(".//w:t", namespaces=NS)
        if _is_visible_text_node(node, paragraph)
    ]
    text_parts: list[str] = []
    char_map: list[TextPosition] = []
    for node_index, node in enumerate(nodes):
        value = node.text or ""
        text_parts.append(value)
        char_map.extend(
            TextPosition(node_index=node_index, char_offset=offset)
            for offset in range(len(value))
        )
    warnings: list[str] = []
    if paragraph.xpath(".//w:ins", namespaces=NS):
        warnings.append("该段包含修订插入内容。")
    if paragraph.xpath(".//w:del | .//w:delText", namespaces=NS):
        warnings.append("该段包含修订删除内容；删除文字未并入可见文本。")
    return TextSegment(
        segment_id=f"{part_name}:p:{paragraph_index}",
        part_name=part_name,
        text="".join(text_parts),
        text_nodes=nodes,
        char_map=char_map,
        xml_path=tree.getpath(paragraph),
        warnings=warnings,
    )


def scan_xml_part(descriptor: DiscoveredPart, data: bytes) -> ParsedPart:
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        recover=False,
        remove_blank_text=False,
    )
    try:
        tree = etree.fromstring(data, parser=parser).getroottree()
    except etree.XMLSyntaxError as exc:
        raise XmlPartError(f"无法解析 XML 部件：{descriptor.name}") from exc
    paragraphs = tree.xpath("//w:p", namespaces=NS)
    segments = [
        _segment_from_paragraph(descriptor.name, index, paragraph, tree)
        for index, paragraph in enumerate(paragraphs)
    ]
    encoding = tree.docinfo.encoding or "UTF-8"
    return ParsedPart(descriptor, tree, segments, encoding)


def scan_package(entries: dict[str, bytes]) -> ScanResult:
    parts: dict[str, ParsedPart] = {}
    segments: dict[str, TextSegment] = {}
    errors: dict[str, str] = {}
    for descriptor in discover_text_parts(entries):
        try:
            part = scan_xml_part(descriptor, entries[descriptor.name])
        except XmlPartError as exc:
            errors[descriptor.name] = str(exc)
            continue
        parts[descriptor.name] = part
        for segment in part.segments:
            if segment.text.strip():
                segments[segment.segment_id] = segment
    return ScanResult(parts=parts, segments=segments, parse_errors=errors)
