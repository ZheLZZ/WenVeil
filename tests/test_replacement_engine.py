from __future__ import annotations

import pytest
from lxml import etree

from wenveil.docx.package_reader import read_docx
from wenveil.docx.replacement_engine import (
    XML_SPACE,
    TextReplacement,
    apply_replacements,
    apply_segment_replacements,
)
from wenveil.docx.xml_scanner import scan_package
from wenveil.utils.exceptions import ReplacementConflictError


def _scan(complex_docx):
    return scan_package(read_docx(complex_docx).entries)


def test_replaces_text_inside_one_text_node(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:1"]
    start = segment.text.index("10000000000")
    apply_segment_replacements(
        segment,
        [TextReplacement(segment.segment_id, start, start + 11, "138****5678")],
    )
    assert "138****5678" in "".join(node.text or "" for node in segment.text_nodes)


def test_cross_run_replacement_preserves_run_properties(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:0"]
    runs_before = segment.text_nodes[0].xpath("ancestor::w:r[1]", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"})
    assert runs_before
    start = segment.text.index("张三")
    updated = apply_replacements(
        scan,
        [TextReplacement(segment.segment_id, start, start + 2, "人员A", "张三")],
    )
    root = etree.fromstring(updated["word/document.xml"])
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    runs = root.xpath("//w:body/w:p[1]/w:r", namespaces=ns)
    assert len(runs) == 5
    assert runs[0].xpath("./w:rPr/w:rFonts", namespaces=ns)
    assert runs[1].xpath("./w:rPr/w:b", namespaces=ns)
    assert runs[1].xpath("./w:rPr/w:sz", namespaces=ns)
    assert runs[2].xpath("./w:rPr/w:color", namespaces=ns)
    assert "".join(root.xpath("//w:body/w:p[1]//w:t/text()", namespaces=ns)) == (
        "人员A先生在虚构市示例科技有限公司任职。"
    )
    assert runs[1].xpath("string(./w:t)", namespaces=ns) == ""


def test_replacement_spans_multiple_runs_with_font_bold_size_and_color(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:0"]
    original = "张三先生在虚构市示例科技有限公司"
    updated = apply_replacements(
        scan,
        [TextReplacement(segment.segment_id, 0, len(original), "公司人员A", original)],
    )
    root = etree.fromstring(updated["word/document.xml"])
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    runs = root.xpath("//w:body/w:p[1]/w:r", namespaces=ns)
    assert len(runs) == 5
    assert runs[0].xpath("./w:rPr/w:rFonts", namespaces=ns)
    assert runs[1].xpath("./w:rPr/w:b | ./w:rPr/w:sz", namespaces=ns)
    assert runs[2].xpath("./w:rPr/w:color", namespaces=ns)
    assert "".join(root.xpath("//w:body/w:p[1]//w:t/text()", namespaces=ns)) == "公司人员A任职。"


def test_replaces_longer_shorter_empty_and_mixed_text(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:1"]
    replacements = []
    for occurrence_index, (start, end) in enumerate(segment.find_all("张三")):
        replacements.append(
            TextReplacement(segment.segment_id, start, end, "人员甲乙" if occurrence_index == 0 else "")
        )
    phone_start = segment.text.index("10000000000")
    replacements.append(
        TextReplacement(segment.segment_id, phone_start, phone_start + 11, "电话A")
    )
    apply_segment_replacements(segment, replacements)
    assert "".join(node.text or "" for node in segment.text_nodes) == "人员甲乙联系，电话电话A。"


def test_multiple_replacements_are_applied_back_to_front(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:1"]
    first, second = segment.find_all("张三")
    apply_segment_replacements(
        segment,
        [
            TextReplacement(segment.segment_id, first[0], first[1], "人员A"),
            TextReplacement(segment.segment_id, second[0], second[1], "人员A"),
        ],
    )
    assert "".join(node.text or "" for node in segment.text_nodes) == (
        "人员A联系人员A，电话10000000000。"
    )


def test_overlapping_replacements_are_rejected(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:0"]
    company = segment.text.index("虚构市示例科技有限公司")
    with pytest.raises(ReplacementConflictError):
        apply_segment_replacements(
            segment,
            [
                TextReplacement(segment.segment_id, company, company + 10, "公司A"),
                TextReplacement(segment.segment_id, company + 2, company + 6, "公司B"),
            ],
        )


def test_xml_space_is_added_and_removed(complex_docx):
    scan = _scan(complex_docx)
    segment = scan.segments["word/document.xml:p:1"]
    start = segment.text.index("张三")
    apply_segment_replacements(
        segment,
        [TextReplacement(segment.segment_id, start, start + 2, " 人员A ")],
    )
    assert segment.text_nodes[0].get(XML_SPACE) == "preserve"

    fresh = _scan(complex_docx).segments["word/document.xml:p:1"]
    fresh.text_nodes[0].set(XML_SPACE, "preserve")
    apply_segment_replacements(
        fresh,
        [TextReplacement(fresh.segment_id, 0, 2, "人员A")],
    )
    assert XML_SPACE not in fresh.text_nodes[0].attrib


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("表格地址", "表格位置"),
        ("页眉公司甲", "页眉公司A"),
        ("页脚张三", "页脚人员A"),
        ("脚注李四", "脚注人员B"),
        ("尾注王五", "尾注人员C"),
        ("批注赵六", "批注人员D"),
        ("超链接中的李四", "超链接中的人员B"),
        ("文本框中的王五", "文本框中的人员C"),
    ],
)
def test_replaces_supported_word_locations(complex_docx, original, replacement):
    scan = _scan(complex_docx)
    segment = next(item for item in scan.segments.values() if original in item.text)
    start = segment.text.index(original)
    updated = apply_replacements(
        scan,
        [TextReplacement(segment.segment_id, start, start + len(original), replacement, original)],
    )
    root = etree.fromstring(updated[segment.part_name])
    visible = "".join(root.xpath("//w:t/text()", namespaces={"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}))
    assert replacement in visible
