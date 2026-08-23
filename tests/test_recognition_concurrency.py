from __future__ import annotations

from threading import Event, Thread

import wenveil.web.gradio_app as gradio_app
from wenveil.llm.schemas import EntityType, SensitiveEntity
from wenveil.services.entity_manager import build_entity_manager
from wenveil.services.recognition_service import RecognitionResult
from wenveil.web.review_view import REVIEW_MODE_SUMMARY


def test_older_recognition_cannot_overwrite_newer_result(complex_docx, monkeypatch):
    parsed = gradio_app.parse_upload(str(complex_docx), "")
    session_id = parsed[0]
    first_started = Event()
    release_first = Event()

    def fake_recognize(segments, config, **_kwargs):
        if config.model_name == "first":
            first_started.set()
            assert release_first.wait(3)
            segment_id, text = "word/document.xml:p:0", "张三"
        else:
            segment_id, text = (
                "word/document.xml:p:0",
                "虚构市示例科技有限公司",
            )
        validation = build_entity_manager(
            [
                SensitiveEntity(
                    segment_id=segment_id,
                    exact_text=text,
                    entity_type=EntityType.PERSON,
                    confidence=0.9,
                )
            ],
            segments,
        )
        return RecognitionResult(validation, 1, 1, 0)

    monkeypatch.setattr(gradio_app, "recognize_segments", fake_recognize)
    outputs: dict[str, list[tuple[str, object]]] = {}

    def run(label: str, model_name: str) -> None:
        outputs[label] = list(
            gradio_app.recognize_in_background(
                session_id,
                "",
                "unused",
                model_name,
                0,
                1_000,
                100,
                10,
                0,
                "unset",
                REVIEW_MODE_SUMMARY,
            )
        )

    first = Thread(target=run, args=("first", "first"))
    second = Thread(target=run, args=("second", "second"))
    try:
        first.start()
        assert first_started.wait(3)
        second.start()
        second.join(3)
        assert not second.is_alive()
        release_first.set()
        first.join(3)
        assert not first.is_alive()

        session = gradio_app.STORE.get(session_id)
        assert [entity.original_text for entity in session.entities] == [
            "虚构市示例科技有限公司"
        ]
        assert outputs["first"] == []
        assert "识别完成" in outputs["second"][-1][0]
    finally:
        release_first.set()
        first.join(3)
        second.join(3)
        gradio_app.clear_session(session_id)
