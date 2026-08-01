from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from wenveil.utils.exceptions import InvalidDocxError


REQUIRED_PACKAGE_PARTS = {
    "[Content_Types].xml",
    "_rels/.rels",
    "word/document.xml",
}


@dataclass(frozen=True)
class PackageSnapshot:
    source_path: Path
    entries: dict[str, bytes]


def _safe_member_name(name: str) -> bool:
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in name


def read_docx(
    source_path: str | Path,
    *,
    max_entries: int = 20_000,
    max_uncompressed_bytes: int = 1_000_000_000,
) -> PackageSnapshot:
    """Read a DOCX package without extracting it to an unsafe path."""
    path = Path(source_path).expanduser().resolve()
    if path.suffix.lower() != ".docx":
        raise InvalidDocxError("仅支持 .docx 文件。")
    if not path.is_file():
        raise InvalidDocxError("找不到所选 DOCX 文件。")

    try:
        with ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > max_entries:
                raise InvalidDocxError("DOCX 包含过多文件，已拒绝处理。")
            if any(info.flag_bits & 0x1 for info in infos):
                raise InvalidDocxError("DOCX 已加密，当前版本无法处理。")
            if any(not _safe_member_name(info.filename) for info in infos):
                raise InvalidDocxError("DOCX 包含不安全的内部路径。")
            total_size = sum(info.file_size for info in infos)
            if total_size > max_uncompressed_bytes:
                raise InvalidDocxError("DOCX 解压后体积过大，已拒绝处理。")
            file_infos = [info for info in infos if not info.is_dir()]
            names = {info.filename for info in file_infos}
            if len(names) != len(file_infos):
                raise InvalidDocxError("DOCX 包含重复部件名，已拒绝处理。")
            missing = REQUIRED_PACKAGE_PARTS - names
            if missing:
                raise InvalidDocxError(
                    "DOCX 包结构不完整，缺少：" + "、".join(sorted(missing))
                )
            entries = {
                info.filename: archive.read(info)
                for info in file_infos
            }
    except BadZipFile as exc:
        raise InvalidDocxError("文件不是有效的 DOCX/ZIP 包，可能已损坏。") from exc
    except OSError as exc:
        raise InvalidDocxError("无法读取 DOCX 文件。") from exc

    return PackageSnapshot(source_path=path, entries=entries)
