from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from uuid import uuid4

from wenveil.services.document_service import ParsedDocument, parse_document
from wenveil.services.entity_manager import ManagedEntity
from wenveil.services.recognition_service import CancellationToken
from wenveil.utils.temp_files import TemporaryWorkspaceRegistry


@dataclass
class AppSession:
    session_id: str
    workspace: Path
    source_filename: str
    document: ParsedDocument
    entities: list[ManagedEntity] = field(default_factory=list)
    cancellation_token: CancellationToken | None = None


class SessionStore:
    def __init__(self) -> None:
        self._workspaces = TemporaryWorkspaceRegistry()
        self._sessions: dict[str, AppSession] = {}
        self._lock = RLock()

    def create(self, upload_path: str | Path) -> AppSession:
        source = Path(upload_path).resolve()
        workspace = self._workspaces.create()
        local_source = workspace / source.name
        shutil.copy2(source, local_source)
        try:
            document = parse_document(local_source)
        except Exception:
            self._workspaces.cleanup(workspace)
            raise
        session = AppSession(uuid4().hex, workspace, source.name, document)
        with self._lock:
            self._sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> AppSession:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise ValueError("当前会话没有已解析文档，请重新选择文件。")
        return session

    def remove(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is not None:
            if session.cancellation_token:
                session.cancellation_token.cancel()
            self._workspaces.cleanup(session.workspace)

    def cleanup_all(self) -> None:
        with self._lock:
            ids = list(self._sessions)
        for session_id in ids:
            self.remove(session_id)
