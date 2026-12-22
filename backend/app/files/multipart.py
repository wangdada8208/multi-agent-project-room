"""Streaming multipart upload extraction for the room file route.

Starlette's convenient ``UploadFile`` form parser materializes file bytes in a
spooled temporary file before route code runs.  This module keeps the trust
boundary inside the route: authorization happens first, then the network body
is parsed incrementally and only the selected file part is yielded.
"""
from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator

from fastapi import HTTPException, Request

try:
    from python_multipart.exceptions import FormParserError
    from python_multipart.multipart import MultipartParser, parse_options_header
except ModuleNotFoundError:  # pragma: no cover - compatibility with the legacy import name
    from multipart.exceptions import FormParserError
    from multipart.multipart import MultipartParser, parse_options_header

_MAX_MULTIPART_PARTS = 8
_MAX_NON_FILE_BYTES = 64 * 1024
_MAX_HEADER_BYTES = 16 * 1024
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024


def _decode_header_value(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("latin-1")


def _chk_cl_ct(request: Request) -> None:
    if hasattr(request.headers, "getlist") and len(request.headers.getlist("content-type")) > 1:
        raise HTTPException(status_code=422, detail="No file provided")
    cl = request.headers.get("content-length")
    if cl and (len(cl) > 18 or (len(cl) > 1 and cl.startswith("0"))):
        raise HTTPException(status_code=400, detail="Invalid content length")
    raw_ct = request.headers.get("content-type", "")
    if not isinstance(raw_ct, str) or len(raw_ct) > 4096 or "\0" in raw_ct:
        raise HTTPException(status_code=422, detail="No file provided")


class MultipartUploadStream:
    """Incrementally expose only the ``file`` part of a multipart request."""

    def __init__(self, request: Request, *, max_file_bytes: int) -> None:
        if type(max_file_bytes) is not int or max_file_bytes < 0:
            raise ValueError("max_file_bytes must be a non-negative integer")
        self._request = request
        _chk_cl_ct(request)
        if hasattr(request.headers, "getlist") and len(request.headers.getlist("content-length")) > 1:
            raise HTTPException(status_code=400, detail="Invalid content length")
        self._max_scan_bytes = max_file_bytes + _MULTIPART_OVERHEAD_BYTES
        content_length = request.headers.get("content-length")
        if content_length:
            if not (content_length.isascii() and content_length.isdigit()):
                raise HTTPException(status_code=400, detail="Invalid content length")
            try:
                declared_length = int(content_length)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid content length") from None
            if declared_length > self._max_scan_bytes:
                raise HTTPException(status_code=413, detail="File too large (max 50MB)")
            if declared_length < 0:
                raise HTTPException(status_code=400, detail="Invalid content length")

        media_type, options = parse_options_header(request.headers.get("content-type", ""))
        boundary = options.get(b"boundary")
        if media_type != b"multipart/form-data" or not boundary:
            raise HTTPException(status_code=422, detail="No file provided")
        if len(boundary) > 200 or any(b in boundary for b in b"\r\n\0"): raise HTTPException(422, "No file provided")

        self.filename: str | None = None
        self._pending: deque[bytes] = deque()
        self._partial_header_name, self._partial_header_value = bytearray(), bytearray()
        self._content_disposition: bytes | None = None
        self._part_count = 0
        self._non_file_bytes = 0
        self._scanned_bytes = 0
        self._in_file_part = False
        self._file_seen = False
        self._file_done = False
        self._end_seen = False
        self._announced = False

        callbacks = {
            "on_part_begin": self._on_part_begin,
            "on_part_data": self._on_part_data,
            "on_part_end": self._on_part_end,
            "on_header_field": self._on_header_field,
            "on_header_value": self._on_header_value,
            "on_header_end": self._on_header_end,
            "on_headers_finished": self._on_headers_finished,
            "on_end": self._on_end,
        }
        self._parser = MultipartParser(boundary, callbacks)

    def _on_part_begin(self) -> None:
        self._part_count += 1
        if self._part_count > _MAX_MULTIPART_PARTS:
            raise HTTPException(status_code=400, detail="Too many multipart parts")
        self._content_disposition = None
        self._partial_header_name.clear()
        self._partial_header_value.clear()
        self._in_file_part = False

    def _on_header_field(self, data: bytes, start: int, end: int) -> None:
        self._append_header(self._partial_header_name, data[start:end])

    def _on_header_value(self, data: bytes, start: int, end: int) -> None:
        self._append_header(self._partial_header_value, data[start:end])

    def _on_header_end(self) -> None:
        if bytes(self._partial_header_name).lower() == b"content-disposition":
            self._content_disposition = bytes(self._partial_header_value)
        self._partial_header_name.clear()
        self._partial_header_value.clear()

    def _on_headers_finished(self) -> None:
        if self._content_disposition is None:
            raise HTTPException(status_code=400, detail="Multipart part is missing a name")
        _, options = parse_options_header(self._content_disposition)
        raw_name = options.get(b"name")
        if raw_name is None:
            raise HTTPException(status_code=400, detail="Multipart part is missing a name")
        field_name = _decode_header_value(raw_name)
        raw_filename = options.get(b"filename")
        if field_name != "file" or raw_filename is None:
            return
        if self._file_seen:
            raise HTTPException(status_code=400, detail="Multiple file parts are not supported")
        self._file_seen = True
        self._in_file_part = True
        self.filename = _decode_header_value(raw_filename)

    def _on_part_data(self, data: bytes, start: int, end: int) -> None:
        chunk = data[start:end]
        if self._in_file_part:
            self._pending.append(bytes(chunk))
            return
        self._non_file_bytes += len(chunk)
        if self._non_file_bytes > _MAX_NON_FILE_BYTES:
            raise HTTPException(status_code=413, detail="Multipart metadata too large")

    def _on_part_end(self) -> None:
        if self._in_file_part:
            self._file_done = True
            self._in_file_part = False

    def _on_end(self) -> None:
        self._end_seen = True

    @staticmethod
    def _append_header(buf: bytearray, chunk: bytes) -> None:
        if len(buf) + len(chunk) > _MAX_HEADER_BYTES:
            raise HTTPException(status_code=400, detail="Multipart header too large")
        buf += chunk

    async def chunks(self) -> AsyncIterator[bytes]:
        """Yield a zero-length filename-ready sentinel, then file bytes.

        The sentinel lets the route validate the filename and choose the final
        hidden temporary name before any file byte is written to Hub storage.
        """
        async for chunk in self._request.stream():
            if not chunk:
                continue
            self._scanned_bytes += len(chunk)
            if self._scanned_bytes > self._max_scan_bytes:
                raise HTTPException(status_code=413, detail="File too large (max 50MB)")
            try:
                self._parser.write(chunk)
            except FormParserError as exc:
                raise HTTPException(status_code=400, detail="Invalid multipart data") from exc

            if self._file_seen and not self._announced:
                self._announced = True
                yield b""
            while self._pending:
                yield self._pending.popleft()
            if self._end_seen:
                break

        try:
            self._parser.finalize()
        except FormParserError as exc:
            raise HTTPException(status_code=400, detail="Invalid multipart data") from exc
        if not self._file_seen:
            raise HTTPException(status_code=422, detail="No file provided")
        if not self._end_seen or not self._file_done:
            raise HTTPException(status_code=400, detail="Incomplete multipart data")
