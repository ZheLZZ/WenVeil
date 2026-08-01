from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path
from threading import RLock


class TemporaryWorkspaceRegistry:
    """Own per-session files until explicit cleanup or process exit."""

    def __init__(self) -> None:
        self._paths: set[Path] = set()
        self._lock = RLock()
        atexit.register(self.cleanup_all)

    def create(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="wenveil_session_"))
        with self._lock:
            self._paths.add(path)
        return path

    def cleanup(self, path: Path) -> None:
        with self._lock:
            self._paths.discard(path)
        shutil.rmtree(path, ignore_errors=True)

    def cleanup_all(self) -> None:
        with self._lock:
            paths = list(self._paths)
            self._paths.clear()
        for path in paths:
            shutil.rmtree(path, ignore_errors=True)
