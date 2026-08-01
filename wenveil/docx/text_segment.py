from __future__ import annotations

from dataclasses import dataclass, field

from lxml.etree import _Element


@dataclass(frozen=True)
class TextPosition:
    node_index: int
    char_offset: int


@dataclass
class TextSegment:
    segment_id: str
    part_name: str
    text: str
    text_nodes: list[_Element]
    char_map: list[TextPosition]
    xml_path: str
    warnings: list[str] = field(default_factory=list)

    def find_all(self, exact_text: str) -> list[tuple[int, int]]:
        """Return all literal, possibly repeated, half-open occurrences."""
        if not exact_text:
            return []
        matches: list[tuple[int, int]] = []
        start = 0
        while True:
            index = self.text.find(exact_text, start)
            if index < 0:
                return matches
            matches.append((index, index + len(exact_text)))
            start = index + 1
