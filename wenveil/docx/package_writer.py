from __future__ import annotations

import tempfile
from pathlib import Path
from zipfile import ZipFile

from wenveil.docx.package_reader import read_docx
from wenveil.docx.validator import validate_docx_package
from wenveil.utils.exceptions import PackageValidationError


def write_docx_copy(
    source_path: str | Path,
    output_path: str | Path,
    updated_parts: dict[str, bytes],
    *,
    overwrite: bool = False,
) -> Path:
    """Rewrite selected package parts, preserve ZIP metadata, then validate."""
    source = Path(source_path).expanduser().resolve()
    output = Path(output_path).expanduser().resolve()
    read_docx(source)
    if source == output:
        raise PackageValidationError("输出路径不得与原文件相同。")
    if output.exists() and not overwrite:
        raise PackageValidationError("输出文件已存在，请更换文件名。")
    output.parent.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.TemporaryDirectory(prefix="wenveil_") as temp_name:
            temp_root = Path(temp_name)
            candidate = temp_root / "candidate.docx"
            with ZipFile(source, "r") as source_archive:
                infos = source_archive.infolist()
                names = {info.filename for info in infos if not info.is_dir()}
                missing_updates = sorted(set(updated_parts) - names)
                if missing_updates:
                    raise PackageValidationError(
                        "待修改部件不存在：" + "、".join(missing_updates)
                    )

                # Reuse each original ZipInfo object so member order, timestamps,
                # attributes and compression methods stay stable across exports.
                with ZipFile(candidate, "w") as candidate_archive:
                    candidate_archive.comment = source_archive.comment
                    for info in infos:
                        data = (
                            b""
                            if info.is_dir()
                            else updated_parts.get(
                                info.filename,
                                source_archive.read(info),
                            )
                        )
                        candidate_archive.writestr(info, data)

            result = validate_docx_package(candidate)
            if not result.valid:
                raise PackageValidationError("；".join(result.errors))
            output.write_bytes(candidate.read_bytes())
    except PackageValidationError:
        raise
    except (OSError, ValueError) as exc:
        raise PackageValidationError("DOCX 重新打包失败。") from exc
    return output
