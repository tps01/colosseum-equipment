"""HTTP GET transport for ControlByWeb-style instruments."""

from __future__ import annotations

import base64
import io
import socket
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection
from typing import Any, cast
from urllib.parse import SplitResult, urljoin, urlsplit, urlunsplit

from colosseum_equipment.exceptions import EquipmentConnectionError, EquipmentTimeoutError
from colosseum_equipment.transports.base import Transport

_HTTP_PREFIX = b"HTTP/"
_RECV_BYTES = 4096


class HttpTransport(Transport):
    """Issue HTTP GET requests against a base URL.

    ControlByWeb WebRelay / X-410 control is GET-only. ``write`` and ``query``
    both GET ``base + path``; ``query`` returns the response body as text.
    Classic WebRelay ``state.xml`` replies omit HTTP headers (HTTP/0.9); those
    bodies are returned as-is on the same GET.
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 5.0,
        username: str = "",
        password: str = "",
    ) -> None:
        base = base_url.strip().rstrip("/") + "/"
        parsed = _require_http_url(base, purpose="HTTP transport base URL")
        self._base = parsed
        self._timeout = timeout
        self._auth_header = ""
        if username or password:
            token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
            self._auth_header = f"Basic {token}"

    def _get(self, path: str) -> str:
        target = _instrument_url(self._base, path)
        url = urlunsplit(target)
        headers: dict[str, str] = {}
        if self._auth_header:
            headers["Authorization"] = self._auth_header
        request_target = target.path or "/"
        if target.query:
            request_target = f"{request_target}?{target.query}"
        elif path.endswith("?"):
            # A Mini-Circuits command's trailing query marker is significant,
            # even though urlsplit represents it as an empty HTTP query string.
            request_target += "?"
        connection_cls = HTTPSConnection if target.scheme == "https" else HTTPConnection
        port = target.port or (443 if target.scheme == "https" else 80)
        try:
            connection = connection_cls(target.hostname or "", port, timeout=self._timeout)
            try:
                connection.request("GET", request_target, headers=headers)
                raw, status = _read_get_response(connection)
            finally:
                connection.close()
        except TimeoutError as exc:
            raise EquipmentTimeoutError(f"HTTP GET timed out: {url}") from exc
        except (HTTPException, OSError) as exc:
            raise EquipmentConnectionError(f"HTTP GET failed: {url}: {exc}") from exc
        if status >= 400:
            raise EquipmentConnectionError(f"HTTP GET failed ({status}): {url}")
        return raw.decode("utf-8", errors="replace")

    def write(self, data: str) -> None:
        self._get(data)

    def read(self) -> str:
        raise EquipmentConnectionError("HttpTransport has no standalone read; use query()")

    def query(self, data: str) -> str:
        return self._get(data)

    def close(self) -> None:
        return None


def _read_get_response(connection: HTTPConnection) -> tuple[bytes, int]:
    """Return ``(body, status)``. Headerless XML/JSON is treated as HTTP/0.9."""
    sock = connection.sock
    if not isinstance(sock, socket.socket):
        response = connection.getresponse()
        return response.read(), int(response.status)
    reader = _SocketBuffer(sock)
    first = reader.readline()
    if not first:
        raise EquipmentConnectionError("HTTP GET failed: empty response")
    if first.lstrip().upper().startswith(_HTTP_PREFIX):
        replay = _ReplaySocket(first + reader.unread(), sock)
        response = HTTPResponse(cast("Any", replay), method="GET")
        try:
            response.begin()
            return response.read(), int(response.status)
        finally:
            response.close()
    return first + reader.read_until_close(), 200


class _SocketBuffer:
    """Read an instrument socket while retaining bytes after the first line."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._buf = bytearray()

    def readline(self) -> bytes:
        while b"\n" not in self._buf:
            chunk = self._sock.recv(_RECV_BYTES)
            if not chunk:
                line = bytes(self._buf)
                self._buf.clear()
                return line
            self._buf.extend(chunk)
        newline = self._buf.index(b"\n") + 1
        line = bytes(self._buf[:newline])
        del self._buf[:newline]
        return line

    def unread(self) -> bytes:
        leftover = bytes(self._buf)
        self._buf.clear()
        return leftover

    def read_until_close(self) -> bytes:
        data = bytes(self._buf)
        self._buf.clear()
        while True:
            chunk = self._sock.recv(_RECV_BYTES)
            if not chunk:
                return data
            data += chunk


class _ReplaySocket:
    """Socket stand-in that replays bytes already read from the instrument."""

    def __init__(self, prefix: bytes, sock: socket.socket) -> None:
        self._prefix = prefix
        self._sock = sock

    def makefile(
        self,
        mode: str = "rb",
        buffering: int | None = None,
        *args: object,
        **kwargs: object,
    ) -> io.BufferedReader:
        _ = buffering, args, kwargs
        if "b" not in mode:
            raise ValueError("HTTP response replay requires binary mode")
        return io.BufferedReader(_PrefixRawIO(self._prefix, self._sock))


class _PrefixRawIO(io.RawIOBase):
    def __init__(self, prefix: bytes, sock: socket.socket) -> None:
        self._prefix = prefix
        self._sock = sock

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray | memoryview) -> int:  # type: ignore[override]
        view = memoryview(buffer)
        if self._prefix:
            count = min(len(view), len(self._prefix))
            view[:count] = self._prefix[:count]
            self._prefix = self._prefix[count:]
            return count
        data = self._sock.recv(len(view))
        count = len(data)
        view[:count] = data
        return count


def _require_http_url(url: str, *, purpose: str) -> SplitResult:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise EquipmentConnectionError(
            f"{purpose} requires an http(s) URL, got `{url}`",
        )
    return parsed


def _instrument_url(base: SplitResult, path: str) -> SplitResult:
    """Resolve ``path`` on the instrument origin. Absolute URLs to other hosts fail."""
    joined = urljoin(urlunsplit(base), path.lstrip("/"))
    target = _require_http_url(joined, purpose="HTTP instrument URL")
    if target.scheme != base.scheme or target.hostname != base.hostname or (target.port or 0) != (base.port or 0):
        raise EquipmentConnectionError(
            f"HTTP path must stay on {base.hostname}, got `{path}`",
        )
    return target
