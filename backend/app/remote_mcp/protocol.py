from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26")
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
SERVER_NAME = "parlor-remote-mcp"
SERVER_VERSION = "2.0.0"


@dataclass(frozen=True)
class JsonRpcRequest:
    request_id: str | int | None
    has_id: bool
    method: str
    params: Any


class JsonRpcProtocolError(Exception):
    def __init__(
        self,
        code: int,
        message: str,
        *,
        status_code: int = 400,
        request_id: str | int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.request_id = request_id


def error_payload(request_id: str | int | None, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def result_payload(request_id: str | int | None, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _contains_nul(value: Any) -> bool:
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                return True
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _valid_id(value: Any) -> bool:
    return value is None or isinstance(value, str) or (type(value) is int)


def parse_jsonrpc_request(body: bytes, max_bytes: int) -> JsonRpcRequest:
    if len(body) > max_bytes:
        raise JsonRpcProtocolError(-32600, "Request body too large", status_code=413)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise JsonRpcProtocolError(-32700, "Parse error") from None
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        raise JsonRpcProtocolError(-32700, "Parse error") from None
    if isinstance(payload, list):
        raise JsonRpcProtocolError(-32600, "Batches are not supported")
    if not isinstance(payload, dict):
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC request")
    if _contains_nul(payload):
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC request")

    request_id = payload.get("id")
    has_id = "id" in payload
    if has_id and not _valid_id(request_id):
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC id")
    if payload.get("jsonrpc") != "2.0":
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC version", request_id=request_id if has_id else None)
    method = payload.get("method")
    if not isinstance(method, str) or not method:
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC method", request_id=request_id if has_id else None)
    params = payload.get("params", {})
    if params is not None and not isinstance(params, (dict, list)):
        raise JsonRpcProtocolError(-32600, "Invalid JSON-RPC params", request_id=request_id if has_id else None)
    return JsonRpcRequest(request_id=request_id, has_id=has_id, method=method, params=params)


def accept_header_allows_json(header_value: str | None) -> bool:
    if header_value is None or not header_value.strip():
        return True
    for item in header_value.split(","):
        media_type = item.split(";", 1)[0].strip().lower()
        if media_type in {"application/json", "text/event-stream", "application/*", "*/*"}:
            return True
    return False


def content_type_is_json(header_value: str | None) -> bool:
    if header_value is None:
        return False
    media_type = header_value.split(";", 1)[0].strip().lower()
    return media_type == "application/json" or media_type.endswith("+json")


def protocol_header_supported(header_value: str | None) -> bool:
    return header_value is None or header_value in SUPPORTED_PROTOCOL_VERSIONS


def negotiate_protocol_version(header_value: str | None, params: Any) -> str:
    if isinstance(params, dict):
        requested = params.get("protocolVersion")
        if requested in SUPPORTED_PROTOCOL_VERSIONS:
            return requested
    if header_value in SUPPORTED_PROTOCOL_VERSIONS:
        return header_value
    return DEFAULT_PROTOCOL_VERSION
