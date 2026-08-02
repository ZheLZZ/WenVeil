from __future__ import annotations

import multiprocessing
import os
import socket
import threading
import webbrowser
from typing import Any, Callable

from wenveil.utils.secure_logging import configure_logging
from wenveil.web.gradio_app import CSS, STORE, THEME, build_app


def _select_port() -> int:
    configured = int(os.getenv("WENVEIL_PORT", "0") or "0")
    if configured:
        return configured
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _tray_image() -> Any:
    from PIL import Image, ImageDraw

    scale = 4
    image = Image.new("RGBA", (64 * scale, 64 * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (3 * scale, 3 * scale, 61 * scale, 61 * scale),
        radius=15 * scale,
        fill="#10233F",
    )
    draw.rounded_rectangle(
        (15 * scale, 9 * scale, 45 * scale, 55 * scale),
        radius=5 * scale,
        fill="#F8FAFC",
    )
    draw.polygon(
        [(35 * scale, 9 * scale), (45 * scale, 19 * scale), (35 * scale, 19 * scale)],
        fill="#BFDBFE",
    )
    draw.line(
        (21 * scale, 27 * scale, 38 * scale, 27 * scale),
        fill="#2563EB",
        width=3 * scale,
    )
    draw.line(
        (21 * scale, 34 * scale, 34 * scale, 34 * scale),
        fill="#60A5FA",
        width=3 * scale,
    )
    draw.polygon(
        [
            (8 * scale, 48 * scale),
            (56 * scale, 20 * scale),
            (61 * scale, 31 * scale),
            (15 * scale, 58 * scale),
        ],
        fill="#14B8A6",
    )
    draw.line(
        (19 * scale, 49 * scale, 27 * scale, 53 * scale, 44 * scale, 39 * scale),
        fill="white",
        width=4 * scale,
        joint="curve",
    )
    return image.resize((64, 64), Image.Resampling.LANCZOS)


def _create_tray_icon(
    open_page: Callable[[], None],
    request_shutdown: Callable[[], None],
) -> Any:
    import pystray

    menu = pystray.Menu(
        pystray.MenuItem("打开文隐匣", lambda _icon, _item: open_page(), default=True),
        pystray.MenuItem("退出并清理临时文件", lambda _icon, _item: request_shutdown()),
    )
    return pystray.Icon("WenVeil", _tray_image(), "文隐匣 · WenVeil（正在运行）", menu)


def main() -> None:
    print("文隐匣 · WenVeil 正在启动，请稍候……", flush=True)
    multiprocessing.freeze_support()
    configure_logging()
    shutdown_event = threading.Event()
    print("正在初始化本地界面与文档处理模块……", flush=True)
    app = build_app(shutdown_callback=shutdown_event.set)
    app.queue(default_concurrency_limit=4, max_size=32)
    port = _select_port()
    local_url = f"http://127.0.0.1:{port}"
    app.launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        inbrowser=False,
        show_error=False,
        quiet=False,
        footer_links=[],
        theme=THEME,
        css=CSS,
        ssr_mode=False,
        prevent_thread_lock=True,
    )

    tray_holder: dict[str, Any] = {}
    cleanup_lock = threading.Lock()
    cleanup_finished = threading.Event()

    def open_page() -> None:
        webbrowser.open(local_url)

    def shutdown_services() -> None:
        with cleanup_lock:
            if cleanup_finished.is_set():
                return
            try:
                STORE.cleanup_all()
                app.close()
            finally:
                tray = tray_holder.get("icon")
                if tray is not None:
                    tray.stop()
                cleanup_finished.set()

    watcher = threading.Thread(
        target=lambda: (shutdown_event.wait(), shutdown_services()),
        daemon=True,
        name="wenveil-shutdown-watcher",
    )
    watcher.start()

    if os.getenv("WENVEIL_NO_BROWSER", "0") != "1":
        open_page()

    print(f"文隐匣 · WenVeil 正在运行：{local_url}", flush=True)
    print(
        "关闭网页不会停止服务。请使用系统托盘菜单、网页内“关闭程序”按钮或 Ctrl+C 退出。",
        flush=True,
    )

    try:
        if os.getenv("WENVEIL_NO_TRAY", "0") == "1":
            shutdown_event.wait()
        else:
            tray = _create_tray_icon(open_page, shutdown_event.set)
            tray_holder["icon"] = tray
            tray.run()
    except KeyboardInterrupt:
        shutdown_event.set()
    except Exception as exc:
        print(f"系统托盘启动失败：{type(exc).__name__}。请通过网页按钮或 Ctrl+C 退出。")
        try:
            shutdown_event.wait()
        except KeyboardInterrupt:
            shutdown_event.set()
    finally:
        shutdown_event.set()
        watcher.join(timeout=5)
        shutdown_services()


if __name__ == "__main__":
    main()
