from __future__ import annotations

from pathlib import Path

from wenveil.web.gradio_app import (
    clear_session,
    export_files,
    manual_add,
    parse_upload,
)


def test_local_ui_parse_review_and_export_flow(complex_docx):
    parsed = parse_upload(str(complex_docx), "")
    session_id = parsed[0]
    assert session_id
    assert 'class="risk-grid"' in parsed[2]
    assert "可识别字符" in parsed[2]
    assert "文件名" in parsed[2] and "已纳入识别" in parsed[2]
    assert "宏或异常部件" in parsed[2]
    status, frame = manual_add(session_id, "张三", "PERSON", "人员甲", "")
    assert "已新增" in status
    assert not frame.empty
    files, export_status = export_files(
        session_id,
        frame,
        parsed[4],
        True,
        True,
    )
    assert "导出完成" in export_status
    assert files and all(Path(path).is_file() for path in files)
    assert Path(files[0]).name.endswith("_脱敏.docx")
    clear_session(session_id)
