"""Deterministic properties for the streaming multipart file extractor."""
from __future__ import annotations

import asyncio

from hypothesis import assume, given, strategies as st

from app.files.multipart import MultipartUploadStream

BOUNDARY = b"wave100b-boundary"


class _Headers(dict):
    def get(self, key, default=None):
        return super().get(key.lower(), default)


class ChunkedRequest:
    def __init__(self, chunks: list[bytes]):
        self.headers = _Headers({
            "content-type": f"multipart/form-data; boundary={BOUNDARY.decode()}",
        })
        self._chunks = chunks

    async def stream(self):
        for chunk in self._chunks:
            yield chunk


def _multipart_body(payload: bytes) -> bytes:
    return (
        b"--" + BOUNDARY + b"\r\n"
        b'content-disposition: form-data; name="file"; filename="x.bin"\r\n'
        b"\r\n" + payload + b"\r\n--" + BOUNDARY + b"--\r\n"
    )


@given(
    payload=st.binary(min_size=0, max_size=513),
    sizes=st.lists(st.integers(min_value=1, max_value=97), min_size=1, max_size=12),
)
def test_file_bytes_are_identical_across_multipart_chunk_boundaries(payload, sizes):
    # RFC 2046 reserves the delimiter line; all byte sequences up to that exact
    # delimiter are legitimate file content and must survive arbitrary chunking.
    assume(b"\r\n--" + BOUNDARY not in payload)
    body = _multipart_body(payload)
    chunks = []
    offset = 0
    for size in sizes:
        chunks.append(body[offset:offset + size])
        offset += size
        if offset >= len(body):
            break
    if offset < len(body):
        chunks.append(body[offset:])
    chunks = [chunk for chunk in chunks if chunk]

    async def collect() -> tuple[str | None, bytes]:
        stream = MultipartUploadStream(ChunkedRequest(chunks), max_file_bytes=4096)
        parts = []
        async for chunk in stream.chunks():
            parts.append(chunk)
        return stream.filename, b"".join(parts)

    filename, received = asyncio.run(collect())
    assert filename == "x.bin"
    assert received == payload
