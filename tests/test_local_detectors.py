from __future__ import annotations

from wenveil.docx.text_segment import TextSegment
from wenveil.llm.schemas import EntityType
from wenveil.services.local_detectors import detect_equity_ratios


def _segment(text: str) -> TextSegment:
    return TextSegment(
        segment_id="word/document.xml:p:0",
        part_name="word/document.xml",
        text=text,
        text_nodes=[],
        char_map=[],
        xml_path="/w:document/w:body/w:p[1]",
    )


def test_detects_equity_ratio_from_holding_context():
    entities = detect_equity_ratios(
        [_segment("工商登记显示甲方持有丙方14.985%股权。")]
    )
    assert len(entities) == 1
    assert entities[0].exact_text == "14.985%"
    assert entities[0].entity_type == EntityType.EQUITY_RATIO


def test_does_not_treat_unrelated_percentage_as_equity_ratio():
    entities = detect_equity_ratios([_segment("本年度毛利率为14.985%。")])
    assert entities == []
