from __future__ import annotations

from pydantic import SecretStr

from wenveil.docx.package_reader import read_docx
from wenveil.docx.text_segment import TextSegment
from wenveil.docx.xml_scanner import scan_package
from wenveil.llm.client import LLMCallResult, ModelConfig
from wenveil.llm.schemas import EntityResponse, EntityType, SensitiveEntity
from wenveil.services.recognition_service import CancellationToken, recognize_segments


class FakeModelClient:
    def __init__(self):
        self.calls = 0

    def recognize(self, batch, **_kwargs):
        self.calls += 1
        first = batch[0]
        entities = []
        if "张三" in first.text:
            entities.append(
                SensitiveEntity(
                    segment_id=first.segment_id,
                    exact_text="张三",
                    entity_type=EntityType.PERSON,
                    confidence=0.9,
                )
            )
        return LLMCallResult(EntityResponse(entities=entities), 0, 0.01)


def test_user_cancellation_keeps_completed_results(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    config = ModelConfig(
        api_key=SecretStr("unused"),
        model_name="fake",
        max_batch_characters=100,
    )
    token = CancellationToken()

    def progress(value):
        if value.status == "批次完成" and value.current_batch == 1:
            token.cancel()

    client = FakeModelClient()
    result = recognize_segments(
        scan.segments,
        config,
        token=token,
        progress_callback=progress,
        client=client,
    )
    assert result.cancelled
    assert result.completed_characters > 0
    assert client.calls == 1


def test_recognition_adds_local_equity_ratio_when_model_returns_none():
    segment = TextSegment(
        segment_id="word/document.xml:p:0",
        part_name="word/document.xml",
        text="工商登记显示甲方持有丙方14.985%股权。",
        text_nodes=[],
        char_map=[],
        xml_path="/w:document/w:body/w:p[1]",
    )
    config = ModelConfig(
        api_key=SecretStr("unused"),
        model_name="fake",
        max_batch_characters=100,
    )
    result = recognize_segments(
        {segment.segment_id: segment},
        config,
        client=FakeModelClient(),
    )
    assert result.validation.entities[0].original_text == "14.985%"
    assert result.validation.entities[0].entity_type == EntityType.EQUITY_RATIO
