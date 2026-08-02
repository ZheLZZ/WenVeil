from __future__ import annotations

import json
from pathlib import Path

from wenveil.utils.config import load_api_key, load_defaults, save_model_config
from wenveil.web.gradio_app import save_model_configuration


def _clear_environment(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("WENVEIL_MODEL", raising=False)


def test_local_model_config_round_trip_without_api_key(tmp_path: Path, monkeypatch):
    _clear_environment(monkeypatch)
    path = tmp_path / "model_config.local.json"
    save_model_config(
        api_base_url="https://provider.example/v1",
        api_key="secret-must-not-be-saved",
        model_name="example/model",
        temperature=0.2,
        max_batch_characters=2_500,
        max_output_tokens=3_000,
        timeout_seconds=90,
        max_retries=2,
        thinking_mode="off",
        include_api_key=False,
        path=path,
    )

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "api_key" not in payload
    defaults = load_defaults(path)
    assert defaults.api_base_url == "https://provider.example/v1"
    assert defaults.model_name == "example/model"
    assert defaults.max_batch_characters == 2_500
    assert load_api_key(path) == ""


def test_api_key_is_saved_only_after_explicit_opt_in(tmp_path: Path, monkeypatch):
    _clear_environment(monkeypatch)
    path = tmp_path / "model_config.local.json"
    save_model_config(
        api_base_url="https://provider.example/v1",
        api_key="local-secret",
        model_name="example/model",
        temperature=0,
        max_batch_characters=3_000,
        max_output_tokens=4_096,
        timeout_seconds=120,
        max_retries=1,
        thinking_mode="auto",
        include_api_key=True,
        path=path,
    )
    assert load_api_key(path) == "local-secret"

    monkeypatch.setenv("OPENAI_API_KEY", "environment-secret")
    assert load_api_key(path) == "environment-secret"


def test_invalid_local_config_falls_back_safely(tmp_path: Path, monkeypatch):
    _clear_environment(monkeypatch)
    path = tmp_path / "model_config.local.json"
    path.write_text("not-json", encoding="utf-8")
    defaults = load_defaults(path)
    assert defaults.max_batch_characters == 3_000
    assert load_api_key(path) == ""


def test_web_save_handler_uses_private_config_path(tmp_path: Path, monkeypatch):
    path = tmp_path / "model_config.local.json"
    monkeypatch.setenv("WENVEIL_CONFIG_PATH", str(path))
    message = save_model_configuration(
        "https://provider.example/v1",
        "do-not-persist",
        "example/model",
        0,
        3_000,
        4_096,
        120,
        1,
        "auto",
        False,
    )
    assert "已保存" in message
    assert path.is_file()
    assert "api_key" not in json.loads(path.read_text(encoding="utf-8"))
