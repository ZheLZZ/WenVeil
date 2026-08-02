from __future__ import annotations

import json
import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Literal
from urllib.parse import urlparse

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from wenveil.llm.batcher import SegmentPayload
from wenveil.llm.prompts import SYSTEM_PROMPT
from wenveil.llm.schemas import EntityResponse, parse_entity_response
from wenveil.utils.exceptions import ModelResponseError, TaskCancelledError, WenVeilError


LOGGER = logging.getLogger("wenveil.llm")


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_base_url: str = ""
    api_key: SecretStr
    model_name: str = Field(min_length=1)
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_batch_characters: int = Field(default=3_000, ge=100, le=200_000)
    max_output_tokens: int = Field(default=4_096, ge=16, le=65_536)
    timeout_seconds: float = Field(default=120.0, ge=1, le=600)
    max_retries: int = Field(default=1, ge=0, le=10)
    thinking_mode: Literal["auto", "off", "on", "unset"] = "auto"
    stream_responses: bool = True


@dataclass(frozen=True)
class LLMCallResult:
    response: EntityResponse
    retry_count: int
    elapsed_seconds: float


@dataclass(frozen=True)
class LLMProgressEvent:
    status: str
    retry_count: int
    attempt: int
    elapsed_seconds: float
    stream_chunks: int = 0
    response_characters: int = 0
    reasoning_characters: int = 0


class OpenAICompatibleClient:
    def __init__(
        self,
        config: ModelConfig,
        *,
        sleep: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        self.config = config
        self._sleep = sleep
        self._random = random_value
        kwargs: dict[str, Any] = {
            "api_key": config.api_key.get_secret_value(),
            "timeout": config.timeout_seconds,
            "max_retries": 0,
        }
        if config.api_base_url.strip():
            kwargs["base_url"] = config.api_base_url.strip().rstrip("/")
        self._client = OpenAI(**kwargs)

    def _provider_extra_body(self) -> dict[str, Any] | None:
        mode = self.config.thinking_mode
        if mode == "unset":
            return None
        if mode == "auto":
            hostname = urlparse(self.config.api_base_url).hostname or ""
            if hostname != "siliconflow.cn" and not hostname.endswith(".siliconflow.cn"):
                return None
            return {"enable_thinking": False}
        return {"enable_thinking": mode == "on"}

    def test_connection(self) -> str:
        started = time.monotonic()
        try:
            models = self._client.models.list()
            available = {item.id for item in models.data}
            if available and self.config.model_name not in available:
                raise WenVeilError("密钥有效，但模型名称不在服务商模型列表中。")
            kwargs: dict[str, Any] = {
                "model": self.config.model_name,
                "messages": [
                    {"role": "system", "content": "只返回合法 JSON 对象。"},
                    {"role": "user", "content": '返回 {"result":"OK"}'},
                ],
                "temperature": 0,
                "max_tokens": min(32, self.config.max_output_tokens),
                "response_format": {"type": "json_object"},
                "stream": False,
            }
            extra_body = self._provider_extra_body()
            if extra_body:
                kwargs["extra_body"] = extra_body
            response = self._client.chat.completions.create(**kwargs)
            if not self._extract_content(response):
                raise ModelResponseError("模型连通测试返回空内容。")
        except Exception as exc:  # SDK/provider-specific hierarchy varies.
            if isinstance(exc, WenVeilError):
                raise
            raise WenVeilError(f"模型服务连接失败：{type(exc).__name__}") from exc
        return f"连接及模型调用成功，耗时 {time.monotonic() - started:.2f} 秒。"

    def _call_chat(self, payload: str, *, json_mode: bool = True) -> Any:
        kwargs: dict[str, Any] = {
            "model": self.config.model_name,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": payload},
            ],
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "stream": self.config.stream_responses,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        extra_body = self._provider_extra_body()
        if extra_body:
            kwargs["extra_body"] = extra_body
        return self._client.chat.completions.create(**kwargs)

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        status = getattr(exc, "status_code", None)
        return isinstance(exc, (TimeoutError, ConnectionError)) or status == 429 or (
            isinstance(status, int) and status >= 500
        ) or type(exc).__name__ in {
            "APITimeoutError",
            "APIConnectionError",
            "RateLimitError",
            "InternalServerError",
        }

    @staticmethod
    def _extract_content(response: Any) -> str | None:
        try:
            return response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise ModelResponseError("模型响应中缺少消息正文。") from exc

    @staticmethod
    def _emit(
        callback: Callable[[LLMProgressEvent], None] | None,
        *,
        status: str,
        retries: int,
        started: float,
        chunks: int = 0,
        response_characters: int = 0,
        reasoning_characters: int = 0,
    ) -> None:
        if callback:
            callback(
                LLMProgressEvent(
                    status=status,
                    retry_count=retries,
                    attempt=retries + 1,
                    elapsed_seconds=time.monotonic() - started,
                    stream_chunks=chunks,
                    response_characters=response_characters,
                    reasoning_characters=reasoning_characters,
                )
            )

    def _consume_stream(
        self,
        response: Any,
        *,
        retries: int,
        started: float,
        progress_callback: Callable[[LLMProgressEvent], None] | None,
        cancelled: Callable[[], bool] | None,
    ) -> str:
        content_parts: list[str] = []
        response_characters = 0
        chunks = 0
        reasoning_characters = 0
        last_report = 0.0
        self._emit(
            progress_callback,
            status="已连接模型，正在接收流式响应",
            retries=retries,
            started=started,
        )
        for chunk in response:
            if cancelled and cancelled():
                close = getattr(response, "close", None)
                if callable(close):
                    close()
                raise TaskCancelledError("识别任务已取消。")
            chunks += 1
            try:
                choice = chunk.choices[0]
                delta = choice.delta
            except (AttributeError, IndexError, TypeError):
                continue
            content = getattr(delta, "content", None) or ""
            reasoning = getattr(delta, "reasoning_content", None) or ""
            content_parts.append(content)
            response_characters += len(content)
            reasoning_characters += len(reasoning)
            now = time.monotonic()
            if now - last_report >= 0.4:
                last_report = now
                self._emit(
                    progress_callback,
                    status="正在接收模型输出",
                    retries=retries,
                    started=started,
                    chunks=chunks,
                    response_characters=response_characters,
                    reasoning_characters=reasoning_characters,
                )
        content = "".join(content_parts)
        self._emit(
            progress_callback,
            status="模型输出接收完成，正在校验 JSON",
            retries=retries,
            started=started,
            chunks=chunks,
            response_characters=len(content),
            reasoning_characters=reasoning_characters,
        )
        return content

    def recognize(
        self,
        segments: list[SegmentPayload],
        *,
        progress_callback: Callable[[LLMProgressEvent], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> LLMCallResult:
        payload = json.dumps(
            {"segments": [segment.to_dict() for segment in segments]},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        started = time.monotonic()
        retries = 0
        failure_retries = 0
        json_mode = True
        while True:
            try:
                if cancelled and cancelled():
                    raise TaskCancelledError("识别任务已取消。")
                self._emit(
                    progress_callback,
                    status="请求已发送，等待模型首个响应",
                    retries=retries,
                    started=started,
                )
                response = self._call_chat(payload, json_mode=json_mode)
                if self.config.stream_responses:
                    content = self._consume_stream(
                        response,
                        retries=retries,
                        started=started,
                        progress_callback=progress_callback,
                        cancelled=cancelled,
                    )
                else:
                    content = self._extract_content(response)
                parsed = parse_entity_response(content)
                return LLMCallResult(parsed, retries, time.monotonic() - started)
            except Exception as exc:
                if isinstance(exc, TaskCancelledError):
                    raise
                # Some compatible providers reject response_format. Retry once without it.
                status = getattr(exc, "status_code", None)
                if json_mode and status in {400, 404, 422}:
                    json_mode = False
                    retries += 1
                    self._emit(
                        progress_callback,
                        status="服务商不接受 JSON 模式参数，正在兼容重试",
                        retries=retries,
                        started=started,
                    )
                    continue
                if failure_retries >= self.config.max_retries or not (
                    self._is_retryable(exc) or isinstance(exc, ModelResponseError)
                ):
                    if isinstance(exc, ModelResponseError):
                        raise
                    raise WenVeilError(
                        f"模型请求失败：{type(exc).__name__}"
                    ) from exc
                failure_retries += 1
                retries += 1
                delay = min(30.0, (2 ** (failure_retries - 1)) + self._random())
                self._emit(
                    progress_callback,
                    status=f"请求失败，{delay:.1f} 秒后进行第 {retries + 1} 次尝试",
                    retries=retries,
                    started=started,
                )
                LOGGER.info(
                    "model_request_retry retry=%d error_type=%s",
                    retries,
                    type(exc).__name__,
                )
                self._sleep(delay)
