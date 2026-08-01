from __future__ import annotations

import hashlib
from zipfile import ZipFile

import pytest
from lxml import etree

from wenveil.docx.package_reader import read_docx
from wenveil.docx.package_writer import write_docx_copy
from wenveil.docx.replacement_engine import TextReplacement, apply_replacements
from wenveil.docx.validator import validate_docx_package
from wenveil.docx.xml_scanner import scan_package
from wenveil.utils.exceptions import PackageValidationError


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_writes_valid_copy_without_changing_original(complex_docx, tmp_path):
    before = _sha256(complex_docx)
    package = read_docx(complex_docx)
    scan = scan_package(package.entries)
    segment = scan.segments["word/document.xml:p:0"]
    start = segment.text.index("张三")
    updated = apply_replacements(
        scan,
        [TextReplacement(segment.segment_id, start, start + 2, "人员A", "张三")],
    )
    output = tmp_path / "complex_脱敏.docx"
    write_docx_copy(complex_docx, output, updated)

    assert _sha256(complex_docx) == before
    assert output.is_file()
    result = validate_docx_package(output)
    assert result.valid, result.errors
    with ZipFile(output) as archive:
        names = set(archive.namelist())
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "word/document.xml" in names
        assert "word/media/image1.png" in names
        for name in names:
            if name.endswith((".xml", ".rels")):
                etree.fromstring(archive.read(name))


def test_never_overwrites_source(complex_docx):
    with pytest.raises(PackageValidationError):
        write_docx_copy(complex_docx, complex_docx, {})
