from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from .core import validate_jpeg_data

UPLOAD_LIFETIME_SECONDS = 24 * 60 * 60


def _token(value: str) -> str:
    parsed = uuid.UUID(value)
    if str(parsed) != value:
        raise ValueError("Invalid upload identifier")
    return value


def _paths(data_dir: Path, token: str) -> tuple[Path, Path]:
    safe_token = _token(token)
    uploads = (data_dir / "uploads").resolve()
    return uploads / f"{safe_token}.jpg", uploads / f"{safe_token}.json"


def cleanup_staged_uploads(data_dir: Path) -> None:
    uploads = data_dir / "uploads"
    if not uploads.is_dir():
        return
    cutoff = time.time() - UPLOAD_LIFETIME_SECONDS
    for path in uploads.iterdir():
        try:
            if path.is_file() and not path.is_symlink() and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            continue


def stage_upload(
    data_dir: Path,
    *,
    scan_job_id: str,
    folder: str,
    original_name: str,
    data: bytes,
    locale: str,
) -> dict[str, object]:
    width, height = validate_jpeg_data(data, locale)
    uploads = data_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True, mode=0o700)
    cleanup_staged_uploads(data_dir)
    token = str(uuid.uuid4())
    image_path, metadata_path = _paths(data_dir, token)
    metadata = {
        "schema": 1,
        "scan_job_id": scan_job_id,
        "folder": folder,
        "original_name": Path(original_name).name[:255],
        "width": width,
        "height": height,
        "bytes": len(data),
    }
    try:
        descriptor = os.open(image_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        descriptor = os.open(metadata_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(metadata, output, ensure_ascii=False)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
    except Exception:
        image_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise
    return {"token": token, **metadata}


def load_staged_upload(
    data_dir: Path,
    token: str,
    *,
    locale: str,
    scan_job_id: str | None = None,
    folder: str | None = None,
) -> tuple[bytes, dict[str, object]]:
    image_path, metadata_path = _paths(data_dir, token)
    if image_path.is_symlink() or metadata_path.is_symlink():
        raise ValueError("Invalid uploaded photo")
    with metadata_path.open(encoding="utf-8") as source:
        metadata = json.load(source)
    if metadata.get("schema") != 1:
        raise ValueError("Invalid uploaded photo")
    if scan_job_id is not None and metadata.get("scan_job_id") != scan_job_id:
        raise ValueError("The uploaded photo does not match this analysis")
    if folder is not None and metadata.get("folder") != folder:
        raise ValueError("The uploaded photo does not match this artist")
    data = image_path.read_bytes()
    width, height = validate_jpeg_data(data, locale)
    metadata["width"] = width
    metadata["height"] = height
    metadata["bytes"] = len(data)
    return data, metadata


def delete_staged_upload(data_dir: Path, token: str) -> None:
    image_path, metadata_path = _paths(data_dir, token)
    image_path.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)
