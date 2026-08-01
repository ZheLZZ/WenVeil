from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from wenveil.llm.batcher import SegmentPayload, batch_segments
from wenveil.llm.client import ModelConfig, OpenAICompatibleClient
from wenveil.llm.schemas import EntityResponse, ModelResponseError, parse_entity_response


def test_parses_valid_response():
    response = parse_entity_response(
        '{"entities":[{"segment_id":"s1","exact_text":"张三","entity_type":"PERSON","suggested_replacement":"人员A","confidence":0.9,"reason":"姓名"}]}'
    )
    assert response.entities[0].exact_text == "张三"


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '```json\n{"entities":[]}\n```',
        '{"entities":[{"segment_id":"s","exact_text":"张三"}]}',
        "",
    ],
)
def test_rejects_untrusted_model_output(content):
    with pytest.raises(ModelResponseError):
        parse_entity_response(content)


def test_batcher_respects_character_budget(complex_docx):
    from wenveil.docx.package_reader import read_docx
    from wenveil.docx.xml_scanner import scan_package

    scan = scan_package(read_docx(complex_docx).entries)
    batches = batch_segments(scan.segments.values(), 30)
    assert batches
    assert all(sum(len(item.text) for item in batch) <= 30 for batch in batches)


def test_batcher_splits_oversize_segment_with_overlap(complex_docx):
    from wenveil.docx.package_reader import read_docx
    from wenveil.docx.xml_scanner import scan_package

    scan = scan_package(read_docx(complex_docx).entries)
    segment = next(iter(scan.segments.values()))
    segment.text = "甲" * 250
    batches = batch_segments([segment], 100)
    payloads = [item for batch in batches for item in batch]
    assert all(len(item.text) <= 100 for item in payloads)
    assert sum(item.source_characters for item in payloads) == 250
    assert len(payloads) == 3


class _FakeClient(OpenAICompatibleClient):
    def __init__(self, failures, *, max_retries=3):
        config = ModelConfig(
            api_key=SecretStr("test-secret"),
            model_name="test-model",
            max_retries=max_retries,
            max_batch_characters=100,
            stream_responses=False,
        )
        super().__init__(config, sleep=lambda _: None, random_value=lambda: 0)
        self.failures = list(failures)
        self.json_modes = []

    def _call_chat(self, payload: str, *, json_mode: bool = True):
        self.json_modes.append(json_mode)
        if self.failures:
            raise self.failures.pop(0)
        message = SimpleNamespace(content='{"entities":[]}')
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class RateLimitFailure(Exception):
    status_code = 429


class JsonModeFailure(Exception):
    status_code = 400


def test_retries_timeout_and_rate_limit():
    client = _FakeClient([TimeoutError("timeout"), RateLimitFailure("limited")])
    result = client.recognize([SegmentPayload("s1", "张三")])
    assert result.response == EntityResponse(entities=[])
    assert result.retry_count == 2


def test_json_mode_fallback_does_not_consume_failure_retry_budget():
    client = _FakeClient(
        [JsonModeFailure("response_format unsupported"), TimeoutError("timeout")],
        max_retries=1,
    )
    result = client.recognize([SegmentPayload("s1", "张三")])
    assert result.response == EntityResponse(entities=[])
    assert result.retry_count == 2
    assert client.json_modes == [True, False, False]


def test_json_mode_fallback_is_available_when_failure_retries_are_disabled():
    client = _FakeClient(
        [JsonModeFailure("response_format unsupported")],
        max_retries=0,
    )
    result = client.recognize([SegmentPayload("s1", "张三")])
    assert result.response == EntityResponse(entities=[])
    assert result.retry_count == 1
    assert client.json_modes == [True, False]


def test_siliconflow_auto_disables_thinking():
    config = ModelConfig(
        api_base_url="https://api.siliconflow.cn/v1",
        api_key=SecretStr("test-secret"),
        model_name="deepseek-ai/DeepSeek-V4-Flash",
    )
    client = OpenAICompatibleClient(config)
    assert client._provider_extra_body() == {"enable_thinking": False}


def test_other_provider_does_not_receive_siliconflow_parameter():
    config = ModelConfig(
        api_base_url="https://example.com/v1",
        api_key=SecretStr("test-secret"),
        model_name="example-model",
    )
    client = OpenAICompatibleClient(config)
    assert client._provider_extra_body() is None


class _StreamingClient(OpenAICompatibleClient):
    def __init__(self):
        config = ModelConfig(
            api_key=SecretStr("test-secret"),
            model_name="test-model",
            max_batch_characters=100,
            stream_responses=True,
        )
        super().__init__(config)

    def _call_chat(self, payload: str, *, json_mode: bool = True):
        del payload, json_mode
        values = ['{"entities":', "[]}"]
        return iter(
            [
                SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(content=value, reasoning_content=None)
                        )
                    ]
                )
                for value in values
            ]
        )


def test_streaming_response_reports_received_characters():
    progress = []
    client = _StreamingClient()
    result = client.recognize(
        [SegmentPayload("s1", "张三")], progress_callback=progress.append
    )
    assert result.response == EntityResponse(entities=[])
    assert progress[-1].response_characters == len('{"entities":[]}')
    assert progress[-1].stream_chunks == 2
