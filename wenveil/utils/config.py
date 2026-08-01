from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


LOCAL_CONFIG_NAME = "model_config.local.json"


@dataclass(frozen=True)
class AppDefaults:
    api_base_url: str = ""
    model_name: str = ""
    temperature: float = 0.0
    max_batch_characters: int = 3_000
    max_output_tokens: int = 4_096
    timeout_seconds: float = 120.0
    max_retries: int = 1
    thinking_mode: str = "auto"


class StoredModelConfig(BaseModel):
    """Validated local settings. The API key is optional and opt-in only."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    version: int = 1
    api_base_url: str = Field(default="", max_length=2_048)
    api_key: str | None = Field(default=None, max_length=8_192)
    model_name: str = Field(default="", max_length=512)
    temperature: float = Field(default=0.0, ge=0, le=2)
    max_batch_characters: int = Field(default=3_000, ge=100, le=1_000_000)
    max_output_tokens: int = Field(default=4_096, ge=1, le=1_000_000)
    timeout_seconds: float = Field(default=120.0, ge=1, le=3_600)
    max_retries: int = Field(default=1, ge=0, le=20)
    thinking_mode: Literal["auto", "off", "on", "unset"] = "auto"


def application_root() -> Path:
    """Return a stable application root in development and PyInstaller builds."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def local_model_config_path() -> Path:
    """Resolve the private, per-machine model configuration path."""
    override = os.getenv("WENVEIL_CONFIG_PATH")
    if override:
        return Path(os.path.expandvars(override)).expanduser().resolve()

    if getattr(sys, "frozen", False):
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data).resolve() / "WenVeil" / LOCAL_CONFIG_NAME

    return application_root() / "config" / LOCAL_CONFIG_NAME


def _read_stored_config(path: Path | None = None) -> StoredModelConfig:
    config_path = path or local_model_config_path()
    if not config_path.is_file():
        return StoredModelConfig()
    data = json.loads(config_path.read_text(encoding="utf-8"))
    return StoredModelConfig.model_validate(data)


def load_defaults(path: Path | None = None) -> AppDefaults:
    """Load safe defaults, with environment variables taking precedence."""
    try:
        stored = _read_stored_config(path)
    except (OSError, ValueError, json.JSONDecodeError, ValidationError):
        stored = StoredModelConfig()

    return AppDefaults(
        api_base_url=os.getenv("OPENAI_BASE_URL", stored.api_base_url),
        model_name=os.getenv("WENVEIL_MODEL", stored.model_name),
        temperature=stored.temperature,
        max_batch_characters=stored.max_batch_characters,
        max_output_tokens=stored.max_output_tokens,
        timeout_seconds=stored.timeout_seconds,
        max_retries=stored.max_retries,
        thinking_mode=stored.thinking_mode,
    )


def load_api_key(path: Path | None = None) -> str:
    """Load an API key from the environment or an explicitly saved local file."""
    environment_key = os.getenv("OPENAI_API_KEY")
    if environment_key is not None:
        return environment_key
    try:
        return _read_stored_config(path).api_key or ""
    except (OSError, ValueError, json.JSONDecodeError, ValidationError):
        return ""


def local_config_status(path: Path | None = None) -> str:
    config_path = path or local_model_config_path()
    if not config_path.exists():
        return f"尚未保存本地模型配置。保存位置：`{config_path}`"
    try:
        stored = _read_stored_config(config_path)
    except (OSError, ValueError, json.JSONDecodeError, ValidationError):
        return f"⚠️ 本地配置文件无法读取，将使用安全默认值：`{config_path}`"
    key_state = "包含 API Key" if stored.api_key else "不包含 API Key"
    return f"✅ 已读取本地模型配置（{key_state}）：`{config_path}`"


def save_model_config(
    *,
    api_base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    max_batch_characters: int,
    max_output_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    thinking_mode: str,
    include_api_key: bool,
    path: Path | None = None,
) -> Path:
    """Atomically save validated settings without logging any secret values."""
    config_path = path or local_model_config_path()
    stored = StoredModelConfig(
        api_base_url=api_base_url or "",
        api_key=(api_key or "") if include_api_key else None,
        model_name=model_name or "",
        temperature=temperature,
        max_batch_characters=max_batch_characters,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        thinking_mode=thinking_mode,
    )
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = config_path.with_name(config_path.name + ".tmp")
    payload = stored.model_dump(mode="json", exclude_none=True)
    try:
        temporary_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, config_path)
        try:
            config_path.chmod(0o600)
        except OSError:
            pass
    finally:
        if temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass
    return config_path
