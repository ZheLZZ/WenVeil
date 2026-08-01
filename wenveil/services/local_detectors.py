from __future__ import annotations

import re
from collections.abc import Iterable

from wenveil.docx.text_segment import TextSegment
from wenveil.llm.schemas import EntityType, SensitiveEntity


EQUITY_RATIO_PATTERN = re.compile(
    r"(?<![\d.])(?:100(?:\.0+)?|\d{1,2}(?:\.\d+)?)\s*[%％]"
)

EQUITY_CONTEXT_MARKERS = (
    "股权",
    "持股",
    "股份",
    "股比",
    "出资比例",
    "表决权",
    "权益比例",
    "equity",
    "shareholding",
    "ownership",
    "voting right",
)


def detect_equity_ratios(segments: Iterable[TextSegment]) -> list[SensitiveEntity]:
    """Supplement model output with high-confidence equity percentages."""
    entities: list[SensitiveEntity] = []
    for segment in segments:
        text = segment.text
        for match in EQUITY_RATIO_PATTERN.finditer(text):
            context = text[max(0, match.start() - 40) : min(len(text), match.end() + 40)]
            lowered = context.lower()
            if not any(marker in lowered for marker in EQUITY_CONTEXT_MARKERS):
                continue
            entities.append(
                SensitiveEntity(
                    segment_id=segment.segment_id,
                    exact_text=match.group(0),
                    entity_type=EntityType.EQUITY_RATIO,
                    suggested_replacement="股权比例",
                    confidence=0.99,
                    reason="本地补充检测：股权或持股语境中的具体比例",
                )
            )
    return entities
