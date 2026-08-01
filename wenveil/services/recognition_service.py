from __future__ import annotations

from dataclasses import dataclass, field
from threading import Event
from typing import Callable

from wenveil.docx.text_segment import TextSegment
from wenveil.llm.batcher import batch_segments
from wenveil.llm.client import LLMProgressEvent, ModelConfig, OpenAICompatibleClient
from wenveil.llm.schemas import SensitiveEntity
from wenveil.services.entity_manager import EntityValidationResult, build_entity_manager
from wenveil.services.local_detectors import detect_equity_ratios
from wenveil.utils.exceptions import TaskCancelledError


@dataclass(frozen=True)
class RecognitionProgress:
    current_batch: int
    total_batches: int
    completed_characters: int
    total_characters: int
    recognized_entities: int
    retry_count: int
    status: str
    attempt: int = 0
    request_elapsed_seconds: float = 0.0
    stream_chunks: int = 0
    response_characters: int = 0
    reasoning_characters: int = 0


@dataclass
class RecognitionResult:
    validation: EntityValidationResult
    raw_entity_count: int
    completed_characters: int
    retry_count: int
    cancelled: bool = False
    batch_errors: list[str] = field(default_factory=list)


class CancellationToken:
    def __init__(self) -> None:
        self._event = Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise TaskCancelledError("识别任务已取消。")


def recognize_segments(
    segments: dict[str, TextSegment],
    config: ModelConfig,
    *,
    token: CancellationToken | None = None,
    progress_callback: Callable[[RecognitionProgress], None] | None = None,
    client: OpenAICompatibleClient | None = None,
) -> RecognitionResult:
    cancellation = token or CancellationToken()
    model_client = client or OpenAICompatibleClient(config)
    batches = batch_segments(segments.values(), config.max_batch_characters)
    total_characters = sum(len(segment.text) for segment in segments.values())
    completed = 0
    retries = 0
    raw_entities: list[SensitiveEntity] = detect_equity_ratios(segments.values())
    batch_errors: list[str] = []

    def report(
        batch_number: int,
        status: str,
        llm_progress: LLMProgressEvent | None = None,
    ) -> None:
        if progress_callback:
            progress_callback(
                RecognitionProgress(
                    current_batch=batch_number,
                    total_batches=len(batches),
                    completed_characters=completed,
                    total_characters=total_characters,
                    recognized_entities=len(raw_entities),
                    retry_count=retries + (llm_progress.retry_count if llm_progress else 0),
                    status=status,
                    attempt=llm_progress.attempt if llm_progress else 0,
                    request_elapsed_seconds=(
                        llm_progress.elapsed_seconds if llm_progress else 0.0
                    ),
                    stream_chunks=llm_progress.stream_chunks if llm_progress else 0,
                    response_characters=(
                        llm_progress.response_characters if llm_progress else 0
                    ),
                    reasoning_characters=(
                        llm_progress.reasoning_characters if llm_progress else 0
                    ),
                )
            )

    report(0, "准备识别")
    batch_number = 0
    try:
        for batch_number, batch in enumerate(batches, start=1):
            cancellation.raise_if_cancelled()
            report(batch_number, "正在请求模型")

            def on_llm_progress(value: LLMProgressEvent) -> None:
                report(batch_number, value.status, value)

            try:
                call_result = model_client.recognize(
                    batch,
                    progress_callback=on_llm_progress,
                    cancelled=lambda: cancellation.cancelled,
                )
            except TaskCancelledError:
                raise
            except Exception as exc:
                batch_errors.append(f"第 {batch_number} 批失败：{type(exc).__name__}")
                raise
            raw_entities.extend(call_result.response.entities)
            retries += call_result.retry_count
            completed += sum(item.source_characters for item in batch)
            report(batch_number, "批次完成")
    except TaskCancelledError:
        validation = build_entity_manager(raw_entities, segments)
        finished_batches = max(0, batch_number - 1)
        report(min(len(batches), finished_batches), "已取消，保留已完成结果")
        return RecognitionResult(
            validation,
            len(raw_entities),
            completed,
            retries,
            cancelled=True,
            batch_errors=batch_errors,
        )

    validation = build_entity_manager(raw_entities, segments)
    report(len(batches), "识别完成")
    return RecognitionResult(
        validation,
        len(raw_entities),
        completed,
        retries,
        batch_errors=batch_errors,
    )
