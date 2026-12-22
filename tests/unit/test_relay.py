"""ControlByWeb relay drivers and HTTP transport."""

from __future__ import annotations

import base64
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentConnectionError,
    EquipmentResponseError,
)
from colosseum_equipment.instruments.factory import build_instrument
from colosseum_equipment.instruments.registry import registered_models
from colosseum_equipment.transports.factory import open_transport, resolve_connection
from colosseum_equipment.transports.http import HttpTransport


class _HttpStub:
    def __init__(self, bodies: dict[str, str] | None = None) -> None:
        self.paths: list[str] = []
        self._bodies = bodies or {}

    def write(self, data: str) -> None:
        self.paths.append(data)

    def query(self, data: str) -> str:
        self.paths.append(data)
        return self._bodies.get(data, self._bodies.get(data.split("?", 1)[0], ""))

    def read(self) -> str:
        return ""

    def close(self) -> None:
        return None


def test_relay_models_registered() -> None:
    models = registered_models("relay")
    assert {"generic", "controlbyweb-webrelay", "controlbyweb-x410"}.issubset(models)


def test_generic_relay_unsupported() -> None:
    instrument = build_instrument(
        "relay",
        1,
        {"model": "generic", "resource": "http://127.0.0.1"},
        _HttpStub(),
    )
    with pytest.raises(EquipmentCapabilityError):
        instrument.set_relay(1, True)


def test_webrelay_set_and_measure_xml() -> None:
    stub = _HttpStub({"state.xml": "<datavalues><relay1>1</relay1></datavalues>"})
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-webrelay", "resource": "http://192.168.1.2"},
        stub,
    )
    instrument.set_relay(1, True)
    instrument.pulse_relay(2, 1.5)
    assert "state.xml?relay1=1" in stub.paths
    assert "state.xml?pulseTime2=1.5&relay2=2" in stub.paths
    assert instrument.measure_relay(1) is True


def test_classic_webrelay_uses_relaystate() -> None:
    stub = _HttpStub({"state.xml": "<datavalues><relaystate>1</relaystate></datavalues>"})
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-webrelay", "resource": "http://192.168.1.2"},
        stub,
    )
    instrument.set_relay(1, True)
    instrument.pulse_relay(1, 5)
    assert "state.xml?relayState=1" in stub.paths
    assert "state.xml?relayState=2&pulseTime=5" in stub.paths
    assert instrument.measure_relay(1) is True
    assert instrument.measure_all() == 0b1


def test_quad_webrelay_uses_relaynstate() -> None:
    stub = _HttpStub(
        {
            "state.xml": (
                "<datavalues>"
                "<relay1state>1</relay1state>"
                "<relay2state>0</relay2state>"
                "<relay3state>1</relay3state>"
                "<relay4state>0</relay4state>"
                "</datavalues>"
            ),
        },
    )
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-webrelay", "resource": "http://192.168.1.2"},
        stub,
    )
    instrument.set_relay(1, False)
    instrument.set_all(0b0101)
    instrument.pulse_relay(3, 10)
    assert "state.xml?relay1State=0" in stub.paths
    assert "state.xml?relay1State=1&relay2State=0&relay3State=1&relay4State=0" in stub.paths
    assert "state.xml?relay3State=2&pulseTime3=10" in stub.paths
    assert instrument.measure_all() == 0b0101


def test_x410_set_and_measure_json() -> None:
    stub = _HttpStub({"state.json": '{"relay1":0,"relay2":1}'})
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-x410", "resource": "http://192.168.1.2"},
        stub,
    )
    instrument.set_relay(1, False)
    assert "state.json?relay1=0" in stub.paths
    assert instrument.measure_relay(2) is True
    assert instrument.measure_all() == 0b10


def test_controlbyweb_rejects_stored_pulse_width() -> None:
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-x410", "resource": "http://192.168.1.2"},
        _HttpStub({"state.json": '{"relay1":0}'}),
    )
    with pytest.raises(EquipmentCapabilityError, match="pulseTime is not stored"):
        instrument.set_pulse_width_s(1, 0.75)


def test_resolve_http_driver_for_relay_kind() -> None:
    driver, address = resolve_connection(
        "relay",
        {"resource": "http://10.0.0.5", "model": "controlbyweb-x410"},
    )
    assert driver == "http"
    assert address == "http://10.0.0.5"


def test_webrelay_rejects_doctype() -> None:
    stub = _HttpStub(
        {
            "state.xml": (
                "<!DOCTYPE datavalues [<!ENTITY xxe SYSTEM 'file:///secret'>]>"
                "<datavalues><relay1>&xxe;</relay1></datavalues>"
            ),
        },
    )
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-webrelay", "resource": "http://192.168.1.2"},
        stub,
    )
    with pytest.raises(EquipmentResponseError, match="forbidden declaration"):
        instrument.measure_relay(1)


def _http_server(handler: type[BaseHTTPRequestHandler]) -> HTTPServer:
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_http_transport_basic_auth_header() -> None:
    seen: dict[str, str] = {}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen["header"] = self.headers.get("Authorization", "")
            seen["target"] = self.path
            body = b'{"relay1":1}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            _ = fmt, args

    server = _http_server(_Handler)
    try:
        host, port = server.server_address[:2]
        transport = HttpTransport(
            f"http://{host}:{port}",
            username="admin",
            password="secret",
            timeout=2.0,
        )
        body = transport.query("state.json")
    finally:
        server.shutdown()
        server.server_close()
    assert body == '{"relay1":1}'
    expected = "Basic " + base64.b64encode(b"admin:secret").decode("ascii")
    assert seen["header"] == expected
    assert seen["target"] == "/state.json"


def test_http_transport_accepts_headerless_xml() -> None:
    xml = b'<?xml version="1.0" encoding="utf-8"?>\n<datavalues><relaystate>1</relaystate></datavalues>\n'
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    requests: list[bytes] = []

    def _serve() -> None:
        conn, _addr = server.accept()
        requests.append(conn.recv(4096))
        conn.sendall(xml)
        conn.close()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    transport = HttpTransport(f"http://127.0.0.1:{port}", timeout=2.0)
    try:
        body = transport.query("state.xml?relay1=1")
    finally:
        transport.close()
        server.close()
        thread.join(timeout=2.0)
    assert body.startswith('<?xml version="1.0" encoding="utf-8"?>')
    assert b"GET /state.xml?relay1=1 " in requests[0]


def test_http_transport_headerless_xml_drives_classic_webrelay() -> None:
    xml = b'<?xml version="1.0" encoding="utf-8"?>\n<datavalues><relaystate>1</relaystate></datavalues>\n'
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def _serve() -> None:
        while True:
            try:
                conn, _addr = server.accept()
            except OSError:
                return
            conn.recv(4096)
            conn.sendall(xml)
            conn.close()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    transport = HttpTransport(f"http://127.0.0.1:{port}", timeout=2.0)
    instrument = build_instrument(
        "relay",
        1,
        {"model": "controlbyweb-webrelay", "resource": f"http://127.0.0.1:{port}"},
        transport,
    )
    try:
        instrument.set_relay(1, True)
        assert instrument.measure_relay(1) is True
    except EquipmentConnectionError as exc:
        raise AssertionError(f"headerless WebRelay GET failed: {exc}") from exc
    finally:
        instrument.close()
        server.close()
        thread.join(timeout=2.0)


def test_open_transport_http(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[object] = []

    class _FakeHttp:
        def __init__(self, *args: object, **kwargs: object) -> None:
            created.append(kwargs)

        def close(self) -> None:
            return None

    monkeypatch.setattr("colosseum_equipment.transports.factory.HttpTransport", _FakeHttp)
    open_transport(
        "relay",
        1,
        {
            "resource": "http://192.168.1.2",
            "username": "u",
            "password": "p",
            "model": "controlbyweb-x410",
        },
    )
    assert created
    assert created[0]["username"] == "u"
