"""Durable filesystem primitives for room uploads.

The upload protocol has two commit points.  Bytes are first written to a
hidden same-directory temporary file and fsynced.  Only after the database
commit succeeds is that file atomically renamed to its final name.  A crash
therefore leaves either a complete temporary file that reconciliation can
finish publishing, or no visible file at all.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterable

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "uploads"
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB
TEMP_PREFIX = ".tmp-"
_TEMP_TOKEN_LENGTH = 32


class UploadTooLargeError(ValueError):
    """Raised when a stream crosses the configured upload size limit."""
@dataclass(frozen=True)
class UploadDiskScan:
    temporary_files: tuple[Path, ...]
    regular_files: tuple[Path, ...]
def new_stored_name(clean_name: str) -> str:
    _ck(clean_name); return f"{uuid.uuid4().hex}_{clean_name}"
def temp_name_for(stored_name: str) -> str:
    _ck(stored_name); return f"{TEMP_PREFIX}{uuid.uuid4().hex}-{stored_name}"
def stored_name_from_temp(name: str) -> str | None:
    if not isinstance(name, str): return None
    if not name.startswith(TEMP_PREFIX): return None
    token_end = len(TEMP_PREFIX) + _TEMP_TOKEN_LENGTH
    token = name[len(TEMP_PREFIX):token_end]
    if len(token) != _TEMP_TOKEN_LENGTH or any(c not in "0123456789abcdef" for c in token): return None
    if len(name) <= token_end or name[token_end] != "-": return None
    suffix = name[token_end + 1:]
    if not _is_safe_temp_suffix(suffix): return None
    return suffix or None


def _is_safe_temp_suffix(suffix: str) -> bool:
    return bool(suffix) and suffix not in (".", "..") and "/" not in suffix and "\\" not in suffix and "\0" not in suffix and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in suffix) and _nc(suffix)


def _fsync_directory(path: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    fd = os.open(path, flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


async def write_upload_temp(
    temp_path: Path,
    chunks: AsyncIterable[bytes],
    *,
    max_bytes: int = MAX_FILE_SIZE,
) -> int:
    """Write a complete temporary upload, fsync it, and return its size."""
    _check_upload_max_bytes(max_bytes)
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    handle = os.fdopen(fd, "wb")
    total = 0
    try:
        async for chunk in chunks:
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise UploadTooLargeError(f"upload exceeds {max_bytes} bytes")
            await asyncio.to_thread(handle.write, chunk)
            await asyncio.to_thread(os.utime, temp_path, None)
        await asyncio.to_thread(handle.flush)
        await asyncio.to_thread(os.fsync, handle.fileno())
    except BaseException:
        await asyncio.to_thread(handle.close)
        await asyncio.to_thread(temp_path.unlink, True)
        raise
    await asyncio.to_thread(handle.close)
    await asyncio.to_thread(_fsync_directory, temp_path.parent)
    return total


def _finalize_upload_sync(temp_path: Path, final_path: Path, expected_size: int) -> None:
    try:
        os.replace(temp_path, final_path)
    except FileNotFoundError:
        try:
            if final_path.stat().st_size != expected_size:
                raise
        except FileNotFoundError:
            raise
    _fsync_directory(final_path.parent)


async def finalize_upload(temp_path: Path, final_path: Path, expected_size: int) -> None:
    await asyncio.to_thread(_finalize_upload_sync, temp_path, final_path, expected_size)


def scan_upload_tree(upload_dir: Path = UPLOAD_DIR) -> UploadDiskScan:
    """Return direct children of room upload directories without following symlinks."""
    temporary: list[Path] = []
    regular: list[Path] = []
    if not upload_dir.is_dir():
        return UploadDiskScan(tuple(), tuple())
    for room_dir in sorted(upload_dir.iterdir(), key=lambda p: p.name):
        if not room_dir.is_dir() or room_dir.is_symlink():
            continue
        for child in sorted(room_dir.iterdir(), key=lambda p: p.name):
            if not child.is_file() or child.is_symlink():
                continue
            if stored_name_from_temp(child.name) is not None:
                temporary.append(child)
            else:
                regular.append(child)
    return UploadDiskScan(tuple(temporary), tuple(regular))


def _check_upload_max_bytes(max_bytes: int) -> None:
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("max_bytes must be a non-negative integer")


def _ck(name: str) -> None:
    if not isinstance(name, str) or not _is_safe_temp_suffix(name):
        raise ValueError("invalid stored filename")


def _nc(s: str) -> bool:
    return len(s) <= 255 and not any(ord(c) < 32 or ord(c) == 127 for c in s)


def safe_child_path(root: Path, *parts: str) -> Path | None:
    """Join path parts only when the result stays inside root."""
    if not parts or any(
        not isinstance(part, str) or not part or "\0" in part or any(0xD800 <= ord(ch) <= 0xDFFF for ch in part)
        for part in parts
    ):
        return None
    try:
        root_resolved = root.resolve()
        candidate = root.joinpath(*parts).resolve()
        if candidate == root_resolved:
            return None
        if os.path.commonpath((str(root_resolved), str(candidate))) != str(root_resolved):
            return None
        return candidate
    except (OSError, ValueError):
        return None
