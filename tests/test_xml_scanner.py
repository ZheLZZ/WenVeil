from __future__ import annotations

from wenveil.docx.package_reader import read_docx
from wenveil.docx.risk_detector import detect_risks
from wenveil.docx.xml_scanner import scan_package


def test_scans_known_parts_and_builds_character_map(complex_docx):
    package = read_docx(complex_docx)
    scan = scan_package(package.entries)
    assert {
        "word/document.xml",
        "word/header1.xml",
        "word/footer1.xml",
        "word/footnotes.xml",
        "word/endnotes.xml",
        "word/comments.xml",
    } <= set(scan.parts)
    first = scan.segments["word/document.xml:p:0"]
    assert first.text == "张三先生在虚构市示例科技有限公司任职。"
    assert len(first.char_map) == len(first.text)
    assert first.char_map[0].node_index == 0
    assert first.char_map[1].node_index == 1
    assert first.char_map[2].node_index == 2


def test_scans_tables_headers_notes_comments_hyperlinks_and_textboxes(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    texts = {segment.text for segment in scan.segments.values()}
    assert "表格地址：虚构市示例区测试路88号" in texts
    assert "页眉公司甲" in texts
    assert "页脚张三" in texts
    assert "脚注李四" in texts
    assert "尾注王五" in texts
    assert "批注赵六" in texts
    assert "超链接中的李四" in texts
    assert "文本框中的王五" in texts
    assert "图形：文本框中的王五" not in texts


def test_excludes_deleted_revision_text_and_warns(complex_docx):
    scan = scan_package(read_docx(complex_docx).entries)
    revision = next(segment for segment in scan.segments.values() if "新增赵六" in segment.text)
    assert revision.text == "新增赵六"
    assert "已删除孙七" not in revision.text
    assert len(revision.warnings) == 2


def test_risk_detector_reports_unscanned_and_structural_content(complex_docx):
    package = read_docx(complex_docx)
    scan = scan_package(package.entries)
    risk = detect_risks(package.entries, scan)
    assert risk.table_count == 1
    assert risk.header_footer_count == 2
    assert risk.footnote_endnote_count == 2
    assert risk.comment_count == 1
    assert risk.image_count == 1
    assert risk.embedded_object_count == 1
    assert risk.ole_object_count == 1
    assert risk.chart_count == 1
    assert risk.smartart_count == 1
    assert risk.textbox_count == 1
    assert risk.hyperlink_count == 1
    assert risk.content_control_count == 1
    assert risk.has_revisions
    assert risk.external_link_count == 1
    assert risk.custom_xml_count == 1
    assert risk.macro_part_count == 1
    assert risk.legacy_content_count == 1
    assert risk.unknown_text_parts == ["word/glossary/document.xml"]
    assert risk.warnings


def test_risk_detector_records_unparseable_xml_part(complex_docx):
    package = read_docx(complex_docx)
    entries = dict(package.entries)
    entries["word/broken.xml"] = b"<broken"
    scan = scan_package(entries)
    risk = detect_risks(entries, scan)
    assert "word/broken.xml" in risk.unparseable_xml_parts
    assert risk.has_macros_or_abnormal_parts
