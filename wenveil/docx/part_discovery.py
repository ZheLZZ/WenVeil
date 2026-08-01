from __future__ import annotations

import re
from dataclasses import dataclass

from lxml import etree


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}

_KNOWN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^word/document\.xml$"), "document"),
    (re.compile(r"^word/header\d*\.xml$"), "header"),
    (re.compile(r"^word/footer\d*\.xml$"), "footer"),
    (re.compile(r"^word/footnotes\.xml$"), "footnotes"),
    (re.compile(r"^word/endnotes\.xml$"), "endnotes"),
    (re.compile(r"^word/comments\.xml$"), "comments"),
)


@dataclass(frozen=True)
class DiscoveredPart:
    name: str
    kind: str
    known: bool
    text_node_count: int


def classify_part(name: str) -> tuple[str, bool]:
    for pattern, kind in _KNOWN_PATTERNS:
        if pattern.match(name):
            return kind, True
    return "other_word_xml", False


def discover_text_parts(entries: dict[str, bytes]) -> list[DiscoveredPart]:
    """Find known Word text parts plus cautious unknown word/*.xml text parts."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    discovered: list[DiscoveredPart] = []
    for name in sorted(entries):
        if not name.startswith("word/") or not name.lower().endswith(".xml"):
            continue
        kind, known = classify_part(name)
        try:
            root = etree.fromstring(entries[name], parser=parser)
        except etree.XMLSyntaxError:
            continue
        count = int(root.xpath("count(.//w:t)", namespaces=NS))
        if count or known:
            discovered.append(
                DiscoveredPart(
                    name=name,
                    kind=kind,
                    known=known,
                    text_node_count=count,
                )
            )
    kind_order = {
        "document": 0,
        "header": 1,
        "footer": 2,
        "footnotes": 3,
        "endnotes": 4,
        "comments": 5,
        "other_word_xml": 6,
    }
    return sorted(discovered, key=lambda part: (kind_order[part.kind], part.name))
