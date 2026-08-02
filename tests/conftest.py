from __future__ import annotations

from pathlib import Path

import pytest

from tests.fixtures.generate_fixture import create_complex_docx


@pytest.fixture
def complex_docx(tmp_path: Path) -> Path:
    return create_complex_docx(tmp_path / "complex.docx")
