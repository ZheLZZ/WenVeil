from __future__ import annotations

from wenveil.llm.schemas import EntityType
from wenveil.services.entity_manager import ManagedEntity
from wenveil.web.state_manager import SessionStore


def _managed(text: str) -> ManagedEntity:
    return ManagedEntity(
        entity_id=f"entity-{text}",
        original_text=text,
        entity_type=EntityType.PERSON,
        replacement="人员A",
        suggested_replacement=None,
        confidence=0.9,
        reason=None,
    )


def test_new_recognition_cancels_and_rejects_older_job(complex_docx):
    store = SessionStore()
    session = store.create(complex_docx)
    try:
        _, first_token, first_job = store.begin_recognition(session.session_id)
        _, second_token, second_job = store.begin_recognition(session.session_id)

        assert first_token.cancelled
        assert not second_token.cancelled
        assert not store.commit_recognition(
            session.session_id,
            first_job,
            [_managed("旧结果")],
        )
        assert store.commit_recognition(
            session.session_id,
            second_job,
            [_managed("新结果")],
        )
        assert [entity.original_text for entity in session.entities] == ["新结果"]
        assert session.cancellation_token is None
        assert session.recognition_job_id is None
    finally:
        store.cleanup_all()
