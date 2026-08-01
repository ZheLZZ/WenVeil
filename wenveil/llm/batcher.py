from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from wenveil.docx.text_segment import TextSegment


@dataclass(frozen=True)
class SegmentPayload:
    segment_id: str
    text: str
    source_characters: int = 0

    def to_dict(self) -> dict[str, str]:
        return {"segment_id": self.segment_id, "text": self.text}


def batch_segments(
    segments: Iterable[TextSegment], max_characters: int
) -> list[list[SegmentPayload]]:
    if max_characters < 1:
        raise ValueError("单批最大字符数必须大于 0。")
    batches: list[list[SegmentPayload]] = []
    current: list[SegmentPayload] = []
    current_size = 0
    payloads: list[SegmentPayload] = []
    for segment in segments:
        if not segment.text.strip():
            continue
        if len(segment.text) <= max_characters:
            payloads.append(
                SegmentPayload(segment.segment_id, segment.text, len(segment.text))
            )
            continue
        overlap = min(128, max(1, max_characters // 5))
        start = 0
        previous_end = 0
        while start < len(segment.text):
            end = min(len(segment.text), start + max_characters)
            payloads.append(
                SegmentPayload(
                    segment.segment_id,
                    segment.text[start:end],
                    end - previous_end,
                )
            )
            if end == len(segment.text):
                break
            previous_end = end
            start = end - overlap

    for payload in payloads:
        size = len(payload.text)
        if current and current_size + size > max_characters:
            batches.append(current)
            current = []
            current_size = 0
        current.append(payload)
        current_size += size
        if size == max_characters:
            batches.append(current)
            current = []
            current_size = 0
    if current:
        batches.append(current)
    return batches
