from pathlib import Path
from zipfile import ZipFile

import pytest

from wenveil.docx.package_reader import read_docx
from wenveil.utils.exceptions import InvalidDocxError


def test_rejects_non_docx_extension(tmp_path: Path):
    path = tmp_path / "document.doc"
    path.write_bytes(b"not-docx")
    with pytest.raises(InvalidDocxError):
        read_docx(path)


def test_rejects_corrupt_docx(tmp_path: Path):
    path = tmp_path / "corrupt.docx"
    path.write_bytes(b"not-a-zip")
    with pytest.raises(InvalidDocxError):
        read_docx(path)


def test_rejects_missing_required_package_parts(tmp_path: Path):
    path = tmp_path / "incomplete.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
    with pytest.raises(InvalidDocxError):
        read_docx(path)


def test_rejects_duplicate_package_parts(tmp_path: Path):
    path = tmp_path / "duplicate.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("_rels/.rels", "<Relationships/>")
        archive.writestr("word/document.xml", "<document/>")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("word/document.xml", "<other/>")

    with pytest.raises(InvalidDocxError, match="重复部件名"):
        read_docx(path)
