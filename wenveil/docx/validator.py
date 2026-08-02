from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from lxml import etree

from wenveil.docx.package_reader import REQUIRED_PACKAGE_PARTS


@dataclass
class PackageValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    xml_part_count: int = 0


def validate_docx_package(path: str | Path) -> PackageValidationResult:
    errors: list[str] = []
    xml_count = 0
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    try:
        with ZipFile(path, "r") as archive:
            corrupt = archive.testzip()
            if corrupt:
                errors.append(f"ZIP CRC 校验失败：{corrupt}")
            names = set(archive.namelist())
            for required in sorted(REQUIRED_PACKAGE_PARTS - names):
                errors.append(f"缺少必要部件：{required}")
            for name in sorted(names):
                internal = PurePosixPath(name)
                if internal.is_absolute() or ".." in internal.parts:
                    errors.append(f"存在不安全内部路径：{name}")
                    continue
                if not name.lower().endswith((".xml", ".rels")):
                    continue
                xml_count += 1
                try:
                    etree.fromstring(archive.read(name), parser=parser)
                except etree.XMLSyntaxError:
                    errors.append(f"XML 无法解析：{name}")
    except (BadZipFile, OSError) as exc:
        errors.append(f"DOCX 无法解压：{type(exc).__name__}")
    return PackageValidationResult(not errors, errors, xml_count)
