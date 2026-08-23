from threading import Event
import json

from app import _tray_image
from wenveil.web.gradio_app import build_app, request_program_shutdown


def test_gradio_blocks_builds_without_launching():
    app = build_app()
    assert app is not None
    assert "文隐匣 · WenVeil" in (app.title or "")
    config = json.dumps(app.get_config_file(), ensure_ascii=False, default=str)
    assert "关闭程序" in config
    assert "思考模式" in config
    assert "保存模型配置" in config
    assert "同时保存 API Key" in config
    assert "最大输出 Token" in config
    assert "文件名（不含本机目录）" in config
    assert "来源部件" in config
    assert "自动处理重叠项" in config
    assert "默认一词一行" in config
    assert "按敏感词汇总" in config
    assert "按出现位置" in config
    assert "原文件永不覆盖" in config


def test_shutdown_request_runs_callback_after_response():
    stopped = Event()
    message = request_program_shutdown(stopped.set)
    assert "正在关闭" in message
    assert stopped.wait(2)


def test_tray_icon_image_is_valid():
    image = _tray_image()
    assert image.size == (64, 64)
    assert image.mode == "RGBA"
