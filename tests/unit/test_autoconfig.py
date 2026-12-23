"""Unit tests for col.equipment.autoconfig()."""

from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import TYPE_CHECKING

import colosseum.context as context_module
import pytest
from colosseum.config.loader import ConfigError
from colosseum.context import get_context
from colosseum_equipment.api._autoconfig import autoconfig
from colosseum_equipment.autoconfig.discovery import discover_equipment_config
from colosseum_equipment.exceptions import EquipmentConnectionError
from colosseum_equipment.network import IPv4NetworkBinding
from colosseum_equipment.transports.http import HttpTransport

if TYPE_CHECKING:
    from pathlib import Path

_BENCH_BINDING = IPv4NetworkBinding(
    interface="eth0",
    address="192.168.100.1",
    network="192.168.100.0",
    prefix=24,
)
_CLASSIC_XML = "<datavalues><relaystate>0</relaystate></datavalues>"
_X410_JSON = '{"relay1":"0","vin":"12.2"}'


@pytest.fixture(autouse=True)
def _isolate_http_relay_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.discovery.list_ipv4_network_bindings",
        lambda: [],
    )


class _RelayHttpStub:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 5.0,
        username: str = "",
        password: str = "",
        bodies: dict[str, str] | None = None,
    ) -> None:
        _ = timeout, username, password
        self.base_url = base_url
        self._bodies = bodies or {}
        self.closed = False

    def query(self, path: str) -> str:
        if path not in self._bodies:
            raise EquipmentConnectionError(f"missing {path} at {self.base_url}")
        return self._bodies[path]

    def close(self) -> None:
        self.closed = True


class _FakeInstrument:
    def __init__(
        self,
        idn: str = "",
        *,
        bare: str = "",
        fail_star: bool = False,
        fail_bare: bool = False,
        qm_ack: str = "",
        qm_data: str = "",
        open_error: Exception | None = None,
    ) -> None:
        self.timeout = 0
        self.baud_rate = 0
        self.read_termination = ""
        self.write_termination = ""
        self._idn = idn
        self._bare = bare
        self._fail_star = fail_star
        self._fail_bare = fail_bare
        self._qm_ack = qm_ack
        self._qm_data = qm_data
        self._qm_stage = 0
        self._open_error = open_error
        self._pending = ""
        self.closed = False
        self.queries: list[str] = []
        self.raw: list[bytes] = []
        self.open_timeouts: list[int] = []

    def query(self, command: str) -> str:
        self.queries.append(command)
        if command == "*IDN?":
            if self._fail_star:
                raise TimeoutError("star timeout")
            return self._idn
        if command == "IDN?":
            if self._fail_bare:
                raise TimeoutError("bare timeout")
            return self._bare
        raise RuntimeError(f"unexpected query: {command}")

    def write_raw(self, payload: bytes) -> None:
        self.raw.append(payload)
        if payload.startswith(b"ADR ") and payload.endswith(b"\r"):
            # Genesys address select; accept default bus address 6.
            token = payload[4:-1].decode("ascii", errors="replace").strip()
            self._pending = "OK\r" if token in {"6", "06"} else "E01\r"
            return
        if payload == b"IDN?\r":
            if self._fail_bare:
                raise TimeoutError("bare timeout")
            # Without a prior ADR, emulate the short reject seen on cold Genesys.
            if (
                not any(p.startswith(b"ADR ") for p in self.raw[:-1])
                and self._bare
                and "LAMBDA" in self._bare.upper()
            ):
                self._pending = "ERR\r"
                return
            self._pending = self._bare + "\r"
            return
        if payload == b"QM\r":
            self._qm_stage = 1
            self._pending = self._qm_ack + "\r"

    def read_raw(self, size: int = 1) -> bytes:
        _ = size
        if self._pending:
            ch = self._pending[:1].encode("ascii")
            self._pending = self._pending[1:]
            return ch
        return b""

    def read(self) -> str:
        if self._qm_stage == 1:
            self._qm_stage = 2
            pending = self._pending or (self._qm_ack + "\r")
            self._pending = self._qm_data + "\r"
            return pending
        if self._qm_stage == 2:
            self._qm_stage = 0
            pending = self._pending or (self._qm_data + "\r")
            self._pending = ""
            return pending
        pending = self._pending
        self._pending = ""
        return pending

    def write_bytes(self, payload: bytes) -> None:
        self.write_raw(payload)

    def read_until(self, terminator: bytes) -> str:
        assert terminator == b"\r"
        return self.read()

    def close(self) -> None:
        self.closed = True


class _FakeResourceManager:
    def __init__(self, resources: dict[str, _FakeInstrument | str]) -> None:
        self._resources = {
            key: (value if isinstance(value, _FakeInstrument) else _FakeInstrument(value))
            for key, value in resources.items()
        }
        self.opened: list[_FakeInstrument] = []
        self.open_kwargs: list[dict[str, object]] = []

    def list_resources(self, query: str) -> tuple[str, ...]:
        _ = query
        return tuple(self._resources)

    def open_resource(self, resource: str, **kwargs: object) -> _FakeInstrument:
        self.open_kwargs.append(dict(kwargs))
        if resource not in self._resources:
            raise RuntimeError(f"unknown resource: {resource}")
        # Return a fresh copy-like instance so baud retries reopen cleanly.
        template = self._resources[resource]
        if template._open_error is not None:
            raise template._open_error
        inst = _FakeInstrument(
            template._idn,
            bare=template._bare,
            fail_star=template._fail_star,
            fail_bare=template._fail_bare,
            qm_ack=template._qm_ack,
            qm_data=template._qm_data,
        )
        self.opened.append(inst)
        return inst


@dataclass
class _ComPort:
    device: str


class _FakeSerialPort:
    def __init__(
        self,
        *,
        bare: str = "",
        idn: str = "",
        fail_idn: bool = True,
        qm_ack: str = "",
        qm_data: str = "",
        expected_baud: int | None = None,
        gnss_reply: bytes = b"",
    ) -> None:
        self.bare = bare
        self.idn = idn
        self.fail_idn = fail_idn
        self.qm_ack = qm_ack
        self.qm_data = qm_data
        self.expected_baud = expected_baud
        self.gnss_reply = gnss_reply
        self.baudrate = 0
        self._stage = ""
        self._gnss_buf = bytearray()
        self.closed = False

    def reset_input_buffer(self) -> None:
        return None

    def write(self, payload: bytes) -> None:
        if payload.startswith(b"ADR ") and payload.endswith(b"\r"):
            self._stage = "adr"
            token = payload[4:-1].decode("ascii", errors="replace").strip()
            self._adr_ok = token in {"6", "06"}
        elif payload == b"IDN?\r":
            self._stage = "bare"
        elif payload == b"*IDN?\n":
            self._stage = "star"
        elif payload == b"QM\r":
            self._stage = "qm_ack"
        elif self.gnss_reply and payload[:2] == b"\xb5\x62":
            self._stage = "gnss"
            self._gnss_buf = bytearray(self.gnss_reply)
        else:
            self._stage = "other"

    @property
    def in_waiting(self) -> int:
        return len(self._gnss_buf)

    def read(self, size: int = 1) -> bytes:
        if not self._gnss_buf:
            return b""
        chunk = bytes(self._gnss_buf[:size])
        del self._gnss_buf[:size]
        return chunk

    def read_until(self, terminator: bytes) -> bytes:
        _ = terminator
        if self._stage == "adr":
            return b"OK\r" if getattr(self, "_adr_ok", False) else b"E01\r"
        if self._stage == "bare":
            if self.fail_idn and not self.bare:
                raise TimeoutError("bare")
            return (self.bare + "\r").encode("ascii")
        if self._stage == "star":
            if self.fail_idn and not self.idn:
                raise TimeoutError("star")
            return (self.idn + "\n").encode("ascii")
        if self._stage == "qm_ack":
            self._stage = "qm_data"
            return (self.qm_ack + "\r").encode("ascii")
        if self._stage == "qm_data":
            self._stage = ""
            return (self.qm_data + "\r").encode("ascii")
        raise TimeoutError("unexpected read")

    def close(self) -> None:
        self.closed = True


class _LogCapture:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def info(self, msg: str, *args: object) -> None:
        self.messages.append(("info", msg % args if args else msg))

    def debug(self, msg: str, *args: object) -> None:
        self.messages.append(("debug", msg % args if args else msg))

    def warning(self, msg: str, *args: object) -> None:
        self.messages.append(("warning", msg % args if args else msg))


def _discover(rm: _FakeResourceManager, **kwargs: object) -> object:
    kwargs.setdefault("list_comports", lambda: [])
    return discover_equipment_config(resource_manager=rm, **kwargs)  # type: ignore[arg-type]


class _FakeUsbtmcTransport:
    def __init__(self, path: str, *, timeout: float = 5.0) -> None:
        self.path = path
        self.timeout = timeout
        self.closed = False

    def query(self, command: str) -> str:
        _ = command
        return "BK PRECISION,9115,1,1"

    def close(self) -> None:
        self.closed = True


def test_discover_assigns_ids_by_connection_order() -> None:
    rm = _FakeResourceManager(
        {
            "GPIB0::1::INSTR": "TDK-Lambda,GENESYS-28-80,1,1",
            "TCPIP0::192.168.1.29::INSTR": "TDK-Lambda,GENESYS-28-80,2,1",
            "GPIB0::2::INSTR": "Keysight Technologies,EDU34450A,1,1",
        },
    )
    result = _discover(rm)
    psu_rows = result.raw["equipment"]["psu"]
    assert len(psu_rows) == 2
    assert psu_rows[0]["psu_id"] == 1
    assert psu_rows[0]["resource"].startswith("TCPIP")
    assert psu_rows[1]["psu_id"] == 2
    assert psu_rows[1]["resource"].startswith("GPIB")
    assert result.raw["equipment"]["dmm"][0]["dmm_id"] == 1
    assert all(inst.closed for inst in rm.opened)
    assert {inst.timeout for inst in rm.opened} == {500}
    assert {kwargs["open_timeout"] for kwargs in rm.open_kwargs} == {500}


def test_discover_probes_mixed_tcpip_addresses_in_id_order() -> None:
    rm = _FakeResourceManager(
        {
            "TCPIP0::scope.local::INSTR": "TDK-Lambda,GENESYS-28-80,3,1",
            "TCPIP0::192.0.2.1::INSTR": "TDK-Lambda,GENESYS-28-80,1,1",
            "TCPIP0::192.0.2.1::5025::SOCKET": "TDK-Lambda,GENESYS-28-80,2,1",
        },
    )
    rows = _discover(rm).raw["equipment"]["psu"]
    assert [(row["psu_id"], row["resource"]) for row in rows] == [
        (1, "TCPIP0::192.0.2.1::5025::SOCKET"),
        (2, "TCPIP0::192.0.2.1::INSTR"),
        (3, "TCPIP0::scope.local::INSTR"),
    ]


def test_discover_blacklist_excludes_tcpip_subnet() -> None:
    rm = _FakeResourceManager(
        {
            "TCPIP0::10.0.0.42::INSTR": "TDK-Lambda,GENESYS-28-80,1,1",
            "GPIB0::1::INSTR": "TDK-Lambda,GENESYS-28-80,2,1",
        },
    )
    bindings = [
        IPv4NetworkBinding(
            interface="eth0",
            address="10.0.0.5",
            network="10.0.0.0",
            prefix=24,
        ),
    ]
    result = _discover(rm, blacklist="eth0", network_bindings=bindings)
    assert len(result.blacklisted) == 1
    assert len(result.assignments) == 1
    assert result.assignments[0].resource.startswith("GPIB")


def test_discover_raises_when_no_classifiable_resources() -> None:
    rm = _FakeResourceManager({"GPIB0::1::INSTR": "UNKNOWN,WIDGET,1,1"})
    with pytest.raises(ConfigError, match="no classifiable"):
        _discover(rm)


def test_asrl_bare_lambda_selects_genesys_serial() -> None:
    rm = _FakeResourceManager(
        {
            "ASRL5::INSTR": _FakeInstrument(
                bare="LAMBDA, GEN30-50",
                fail_star=True,
            ),
        },
    )
    result = _discover(rm)
    row = result.raw["equipment"]["psu"][0]
    assert row["model"] == "tdk-genesys-serial"
    assert row["driver"] == "serial"
    assert row["baudrate"] == 9600
    assert row["port"] == "COM5"
    assert row["resource"] == "ASRL5::INSTR"
    assert row["device_address"] == 6
    assert any(b.startswith(b"ADR 6\r") for b in rm.opened[0].raw)


def test_asrl_bare_fail_falls_back_to_star_idn() -> None:
    rm = _FakeResourceManager(
        {
            "ASRL15::INSTR": _FakeInstrument(
                idn="Keysight Technologies,EDU34450A,1,1",
                fail_bare=True,
            ),
        },
    )
    result = _discover(rm)
    assert result.raw["equipment"]["dmm"][0]["model"] == "keysight-edu34450a"


def test_asrl_probe_sets_cr_termchar() -> None:
    rm = _FakeResourceManager(
        {
            "ASRL5::INSTR": _FakeInstrument(bare="LAMBDA,GEN30-50", fail_star=True),
        },
    )
    _discover(rm)
    assert rm.opened
    assert rm.opened[0].read_termination == "\r"
    assert rm.opened[0].write_termination == "\r"
    assert any("open_timeout" in kwargs for kwargs in rm.open_kwargs)


def test_hard_asrl_open_error_skips_remaining_bauds() -> None:
    from colosseum_equipment.autoconfig.discovery import _IDN_BAUDS

    asrl4_attempts = 0

    class _CountingRM(_FakeResourceManager):
        def open_resource(self, resource: str, **kwargs: object) -> _FakeInstrument:
            nonlocal asrl4_attempts
            if resource.startswith("ASRL4"):
                asrl4_attempts += 1
            return super().open_resource(resource, **kwargs)

    rm = _CountingRM(
        {
            "ASRL4::INSTR": _FakeInstrument(
                open_error=RuntimeError("VI_ERROR_ASRL_PARITY (0xBFFF0060)"),
            ),
            "GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1",
        },
    )
    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [],
    )
    assert asrl4_attempts == 1
    assert asrl4_attempts < len(_IDN_BAUDS)
    assert result.raw["equipment"]["dmm"][0]["model"] == "keysight-edu34450a"


def test_non_asrl_open_passes_open_timeout() -> None:
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )
    discover_equipment_config(
        resource_manager=rm,
        timeout=0.5,
        list_comports=lambda: [],
    )
    assert rm.open_kwargs
    assert rm.open_kwargs[0].get("open_timeout") == 500


def test_com_port_only_genesys_and_dedupe_asrl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = monkeypatch
    rm = _FakeResourceManager(
        {
            "ASRL7::INSTR": _FakeInstrument(bare="LAMBDA,GEN30-80", fail_star=True),
        },
    )
    ports = {"COM8": _FakeSerialPort(bare="LAMBDA,GEN40-15", fail_idn=False)}

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = timeout
        template = ports[port]
        if template.expected_baud is not None and baud != template.expected_baud:
            raise TimeoutError("wrong baud")
        opened = _FakeSerialPort(
            bare=template.bare,
            idn=template.idn,
            fail_idn=template.fail_idn,
            qm_ack=template.qm_ack,
            qm_data=template.qm_data,
        )
        opened.baudrate = baud
        return opened

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM7"), _ComPort("COM8")],
        open_serial=_open,
    )
    psu = result.raw["equipment"]["psu"]
    assert len(psu) == 2
    ports_found = {row.get("port") for row in psu}
    assert ports_found == {"COM7", "COM8"}


def test_com_baud_tries_until_115200() -> None:
    rm = _FakeResourceManager({})

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        if baud != 115200:
            raise TimeoutError("no carrier")
        return _FakeSerialPort(bare="LAMBDA,GEN30-50", fail_idn=False)

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM9")],
        open_serial=_open,
    )
    row = result.raw["equipment"]["psu"][0]
    assert row["baudrate"] == 115200
    assert row["port"] == "COM9"


def test_fluke_qm_after_idn_phase() -> None:
    rm = _FakeResourceManager({})
    state = {"idn_done": False}

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        if not state["idn_done"]:
            if baud == 19200:
                state["idn_done"] = True
            return _FakeSerialPort(fail_idn=True)
        if baud == 9600:
            return _FakeSerialPort(fail_idn=True, qm_ack="0", qm_data="QM, +1.234 VDC")
        raise TimeoutError("no qm")

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM3")],
        open_serial=_open,
        qm=True,
    )
    row = result.raw["equipment"]["dmm"][0]
    assert row["model"] == "fluke-189"
    assert row["driver"] == "serial"
    assert row["baudrate"] == 9600
    assert state["idn_done"] is True


def test_fluke_289_qm_dialect() -> None:
    rm = _FakeResourceManager({})
    state = {"idn_done": False}

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        if not state["idn_done"]:
            if baud == 19200:
                state["idn_done"] = True
            return _FakeSerialPort(fail_idn=True)
        if baud == 115200:
            return _FakeSerialPort(
                fail_idn=True,
                qm_ack="0",
                qm_data="1.23,VDC,NORMAL,0",
            )
        raise TimeoutError("skip")

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM4")],
        open_serial=_open,
        qm=True,
    )
    assert result.raw["equipment"]["dmm"][0]["model"] == "fluke-289"
    assert result.raw["equipment"]["dmm"][0]["baudrate"] == 115200


def test_qm_and_gnss_skipped_by_default() -> None:
    rm = _FakeResourceManager({})
    opens: list[str] = []

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        opens.append(f"idn:{baud}")
        return _FakeSerialPort(
            fail_idn=True,
            qm_ack="0",
            qm_data="QM, +1.234 VDC",
        )

    with pytest.raises(ConfigError, match="no classifiable"):
        discover_equipment_config(
            resource_manager=rm,
            timeout=1.0,
            list_comports=lambda: [_ComPort("COM3")],
            open_serial=_open,
        )
    assert opens == ["idn:9600", "idn:115200", "idn:19200"]


def test_gnss_probe_after_idn_miss() -> None:
    from colosseum_equipment.instruments.gnss.ubx import CLS_MON, ID_MON_VER, build_ubx

    body = bytearray(70)
    body[40:51] = b"MOD=NEO-M9N"
    frame = build_ubx(CLS_MON, ID_MON_VER, bytes(body))
    rm = _FakeResourceManager({})
    state = {"idn_done": False}

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        if not state["idn_done"]:
            if baud == 19200:
                state["idn_done"] = True
            return _FakeSerialPort(fail_idn=True)
        if baud == 9600:
            return _FakeSerialPort(fail_idn=True, gnss_reply=frame)
        raise TimeoutError("skip")

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM5")],
        open_serial=_open,
        gnss=True,
    )
    row = result.raw["equipment"]["gnss"][0]
    assert row["model"] == "ublox-m9"
    assert row["driver"] == "serial"
    assert row["port"] == "COM5"
    assert row["baudrate"] == 9600
    assert state["idn_done"]


def test_gnss_probe_after_idn_and_qm_miss() -> None:
    from colosseum_equipment.instruments.gnss.ubx import CLS_MON, ID_MON_VER, build_ubx

    body = bytearray(70)
    body[40:51] = b"MOD=NEO-M9N"
    frame = build_ubx(CLS_MON, ID_MON_VER, bytes(body))
    rm = _FakeResourceManager({})
    state = {"idn_done": False, "qm_done": False}

    def _open(port: str, baud: int, timeout: float) -> _FakeSerialPort:
        _ = port, timeout
        if not state["idn_done"]:
            if baud == 19200:
                state["idn_done"] = True
            return _FakeSerialPort(fail_idn=True)
        if not state["qm_done"]:
            if baud == 115200:
                state["qm_done"] = True
            return _FakeSerialPort(fail_idn=True)
        if baud == 9600:
            return _FakeSerialPort(fail_idn=True, gnss_reply=frame)
        raise TimeoutError("skip")

    result = discover_equipment_config(
        resource_manager=rm,
        timeout=1.0,
        list_comports=lambda: [_ComPort("COM5")],
        open_serial=_open,
        qm=True,
        gnss=True,
    )
    row = result.raw["equipment"]["gnss"][0]
    assert row["model"] == "ublox-m9"
    assert row["driver"] == "serial"
    assert row["port"] == "COM5"
    assert row["baudrate"] == 9600
    assert state["idn_done"] and state["qm_done"]


def test_live_log_order() -> None:
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )
    log = _LogCapture()
    _discover(rm, logger=log)
    texts = [msg for _, msg in log.messages]
    assert texts[0].startswith("Autoconfig scan starting")
    assert any(msg.startswith("Autoconfig probing") for msg in texts)
    assert any("assigned" in msg for msg in texts)
    assert texts[-1].startswith("Autoconfig summary")
    assert log.messages[0][0] == "info"
    assert all(level == "debug" for level, msg in log.messages if msg.startswith("Autoconfig probing"))
    assert all(level == "info" for level, msg in log.messages if msg.startswith("Autoconfig assigned"))


def test_serial_probe_log_is_debug() -> None:
    from colosseum_equipment.autoconfig.logging import log_probing

    log = _LogCapture()
    log_probing(log, "COM5", baud=9600)
    assert log.messages == [("debug", "Autoconfig probing COM5 baud=9600")]


def test_autoconfig_populates_config_store(monkeypatch: pytest.MonkeyPatch) -> None:
    import colosseum_equipment.api._autoconfig as autoconfig_module

    context_module._ACTIVE_CONTEXT = None
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )

    def _fake_discover(**kwargs: object) -> object:
        return discover_equipment_config(
            resource_manager=rm,
            timeout=float(kwargs.get("timeout", 1.0)),  # type: ignore[arg-type]
            blacklist=kwargs.get("blacklist"),  # type: ignore[arg-type]
            list_comports=lambda: [],
            logger=kwargs.get("logger"),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(autoconfig_module, "discover_equipment_config", _fake_discover)
    store = autoconfig(timeout=1.0)
    ctx = get_context()
    assert ctx is not None
    assert ctx.config_path == "(autoconfig)"
    assert store.require_item("equipment.dmm", 1)["model"] == "keysight-edu34450a"
    assert ctx.logger is not None


def test_autoconfig_preserves_non_equipment_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prior load_config tables outside equipment, and unscanned equipment kinds, survive rediscovery."""
    import colosseum_equipment.api._autoconfig as autoconfig_module
    from colosseum.config.loader import apply_raw_config
    from colosseum.context import init_context

    context_module._ACTIVE_CONTEXT = None
    ctx = init_context(test_case_name="autoconfig_merge", no_artifacts=True)
    apply_raw_config(
        ctx,
        {
            "equipment": {
                "psu": [{"psu_id": 1, "resource": "SIM::OLD", "driver": "sim"}],
                "serial": [{"serial_id": 1, "port": "COM9", "driver": "sim"}],
                "jtag": [{"jtag_id": 1, "driver": "sim"}],
            },
            "io": {
                "i2c": [{"i2c_id": 1, "driver": "sim"}],
            },
            "messaging": {
                "broker": {"host": "10.0.0.5", "port": 1883},
            },
            "colosseum": {"metadata": {"location": "Lab-A"}},
        },
        source_label="prior.toml",
    )
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )

    def _fake_discover(**kwargs: object) -> object:
        return discover_equipment_config(
            resource_manager=rm,
            timeout=float(kwargs.get("timeout", 1.0)),  # type: ignore[arg-type]
            blacklist=kwargs.get("blacklist"),  # type: ignore[arg-type]
            list_comports=lambda: [],
            logger=kwargs.get("logger"),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(autoconfig_module, "discover_equipment_config", _fake_discover)
    store = autoconfig(timeout=1.0)
    assert store.require_item("equipment.dmm", 1)["model"] == "keysight-edu34450a"
    assert store.list_items("equipment.psu") == []
    assert store.require_item("equipment.serial", 1)["port"] == "COM9"
    assert store.require_item("equipment.jtag", 1)["driver"] == "sim"
    assert store.require_item("io.i2c", 1)["driver"] == "sim"
    assert store.get_section("messaging.broker") == {"host": "10.0.0.5", "port": 1883}
    assert store.get_section("colosseum.metadata") == {"location": "Lab-A"}


def test_autoconfig_export_writes_toml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import colosseum_equipment.api._autoconfig as autoconfig_module
    from colosseum.config.toml_io import read_toml
    from colosseum.context import get_context, init_context
    from colosseum.runner.paths import ensure_output_dir

    context_module._ACTIVE_CONTEXT = None
    init_context(test_case_name="export_test")
    ensure_output_dir(get_context())
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )

    def _fake_discover(**kwargs: object) -> object:
        return discover_equipment_config(
            resource_manager=rm,
            timeout=float(kwargs.get("timeout", 1.0)),  # type: ignore[arg-type]
            blacklist=kwargs.get("blacklist"),  # type: ignore[arg-type]
            list_comports=lambda: [],
            logger=kwargs.get("logger"),  # type: ignore[arg-type]
        )

    monkeypatch.setattr(autoconfig_module, "discover_equipment_config", _fake_discover)
    export_path = tmp_path / "config.generated.toml"
    autoconfig(timeout=1.0, export_path=export_path)
    ctx = get_context()
    assert export_path.is_file()
    loaded = read_toml(export_path)
    dmm_section = loaded["equipment"]["dmm"]
    row = dmm_section[0] if isinstance(dmm_section, list) else dmm_section
    assert row["model"] == "keysight-edu34450a"
    metadata = {row.key: row.value for row in ctx.db.fetch_run_metadata()}
    assert metadata["config_export_path"] == str(export_path.resolve())


def test_discover_probes_usbtmc_without_visa_open(monkeypatch) -> None:
    opened: list[_FakeUsbtmcTransport] = []

    def _open(path: str, *, timeout: float = 5.0) -> _FakeUsbtmcTransport:
        transport = _FakeUsbtmcTransport(path, timeout=timeout)
        opened.append(transport)
        return transport

    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.discovery.list_usbtmc_devices",
        lambda: ["/dev/usbtmc0", "/dev/usbtmc0"],
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.discovery.UsbtmcTransport",
        _open,
    )
    rm = _FakeResourceManager({})
    result = _discover(rm)
    assert result.raw["equipment"]["psu"][0]["resource"] == "/dev/usbtmc0"
    assert result.raw["equipment"]["psu"][0]["model"] == "bk-9115"
    assert rm.opened == []
    assert len(opened) == 1
    assert opened[0].closed
    assert opened[0].timeout == 1.0
    assert [(skip.resource, skip.reason) for skip in result.skipped] == [
        ("/dev/usbtmc0", "duplicate_resource"),
    ]


class _HiddenGpibResourceManager(_FakeResourceManager):
    """Board present but ``list_resources`` omits GPIB listeners."""

    def list_resources(self, query: str) -> tuple[str, ...]:
        _ = query
        return ()


def test_gpib_scan_finds_hidden_primary_address() -> None:
    rm = _HiddenGpibResourceManager(
        {"GPIB0::4::INSTR": "TDK-Lambda,GENESYS-28-80,1,1"},
    )
    result = _discover(rm, gpib_scan=True, gpib_board_present=lambda: True)
    assert result.raw["equipment"]["psu"][0]["resource"] == "GPIB0::4::INSTR"
    assert result.raw["equipment"]["psu"][0]["model"] == "tdk-genesys"


def test_gpib_scan_off_does_not_sweep_addresses() -> None:
    rm = _HiddenGpibResourceManager(
        {"GPIB0::4::INSTR": "TDK-Lambda,GENESYS-28-80,1,1"},
    )
    with pytest.raises(ConfigError, match="no classifiable instruments"):
        _discover(rm, gpib_scan=False, gpib_board_present=lambda: True)


def test_gpib_scan_skips_quietly_without_board() -> None:
    rm = _HiddenGpibResourceManager(
        {"GPIB0::4::INSTR": "TDK-Lambda,GENESYS-28-80,1,1"},
    )
    with pytest.raises(ConfigError, match="no classifiable instruments"):
        _discover(rm, gpib_scan=True, gpib_board_present=lambda: False)


def test_gpib_scan_skipped_when_list_resources_already_has_gpib() -> None:
    rm = _FakeResourceManager(
        {"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"},
    )
    probes: list[str] = []
    original_open = rm.open_resource

    def _tracking_open(resource: str, **kwargs: object) -> object:
        probes.append(resource)
        return original_open(resource, **kwargs)

    rm.open_resource = _tracking_open  # type: ignore[method-assign]
    result = _discover(rm, gpib_scan=True, gpib_board_present=lambda: True)
    assert result.raw["equipment"]["dmm"][0]["resource"] == "GPIB0::1::INSTR"
    assert probes == ["GPIB0::1::INSTR"]


@pytest.mark.parametrize("listed", [(), ("ASRL7::INSTR",)])
@pytest.mark.parametrize("subnets", ["192.168.0.8/29", ["192.168.0.10/32", "192.168.0.9/32"]])
def test_tcpip_scan_finds_hidden_vsgs_in_numeric_order(monkeypatch, listed, subnets) -> None:
    first = "TCPIP0::192.168.0.9::inst0::INSTR"
    second = "TCPIP0::192.168.0.10::hislip0::INSTR"
    unclassified = "TCPIP0::192.168.0.10::inst0::INSTR"
    rm = _FakeResourceManager({
        first: "Keysight Technologies,N5182B,1,1",
        second: "Keysight Technologies,N5182B,2,1",
        unclassified: "UNKNOWN,WIDGET,1,1",
        "ASRL7::INSTR": "BK PRECISION,9115,1,1",
    })
    monkeypatch.setattr(rm, "list_resources", lambda query: listed)
    reachable = {("192.168.0.9", 111), ("192.168.0.10", 111), ("192.168.0.10", 4880)}
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: (host, port) in reachable,
    )
    progress = _LogCapture()
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: pytest.fail("an exhaustive scan should not read the ARP cache"),
    )
    result = _discover(rm, subnets=subnets, exhaustive=True, logger=progress)
    assert result.scanned_count == len(listed)
    assert [(row.item_id, row.resource) for row in result.assignments if row.kind == "vsg"] == [
        (1, first), (2, second),
    ]
    assert [(skip.resource, skip.reason) for skip in result.skipped] == [(unclassified, "no_kind_match")]
    assert all(inst.closed for inst in rm.opened)
    assert ("info", f"Autoconfig VISA enumeration returned {len(listed)} resources") in progress.messages
    assert ("info", "Autoconfig TCPIP exhaustive scan found 2 additional instruments") in progress.messages


@pytest.mark.parametrize(("timeout", "connect_timeout"), [(1.0, 0.2), (0.05, 0.05)])
def test_tcpip_scan_skips_blacklisted_and_assigned_addresses(monkeypatch, timeout, connect_timeout) -> None:
    listed = "TCPIP0::192.168.0.98::INSTR"
    rm = _FakeResourceManager({listed: "Keysight Technologies,N5182B,1,1"})
    attempts = []

    def unreachable(host, port, timeout):
        attempts.append((host, port, timeout))
        return False

    monkeypatch.setattr("colosseum_equipment.autoconfig.tcpip_scan._reachable", unreachable)
    assert len(_discover(rm).assignments) == 1
    assert len(_discover(rm, subnets=[]).assignments) == 1
    assert attempts == []
    result = discover_equipment_config(
        resource_manager=rm, list_comports=lambda: [], timeout=timeout,
        subnets=["192.168.0.99/32", "192.168.0.96/29"], exhaustive=True, blacklist="eth1",
        network_bindings=[IPv4NetworkBinding("eth1", "192.168.0.102", "192.168.0.100", 30)],
    )
    assert [row.resource for row in result.assignments] == [listed]
    assert sorted(attempts) == [
        (host, port, connect_timeout)
        for host in ("192.168.0.97", "192.168.0.99")
        for port in (80, 111, 4880)
    ]
    assert rm.open_kwargs[-1]["open_timeout"] == int(timeout * 1000)


@pytest.mark.parametrize("subnet", ["192.168.0.99", "192.168.0.99/24", ["192.168.0.0/24", "2001:db8::/64"]])
def test_tcpip_scan_requires_ipv4_cidr_before_visa_listing(monkeypatch, subnet) -> None:
    rm = _FakeResourceManager({})
    monkeypatch.setattr(rm, "list_resources", lambda query: pytest.fail("unexpected VISA listing"))
    with pytest.raises(ConfigError, match="subnets"):
        _discover(rm, subnets=subnet)


def test_autoconfig_exports_successful_tcpip_fallback(unit_runtime_context, monkeypatch, tmp_path) -> None:
    from ipaddress import IPv4Address

    from colosseum.config.toml_io import read_toml

    resource = "TCPIP0::192.168.0.99::hislip0::INSTR"
    rm = _FakeResourceManager({resource: "Keysight Technologies,N5182B,1,1"})
    monkeypatch.setattr(rm, "list_resources", lambda query: ())
    monkeypatch.setattr("colosseum_equipment.autoconfig.discovery.open_resource_manager", lambda library: rm)
    monkeypatch.setattr("colosseum_equipment.autoconfig.discovery._list_com_ports", lambda list_comports: [])
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {IPv4Address(host) for host in ("192.168.0.99", "192.168.0.103", "192.168.1.1")},
    )
    attempts = []

    def reachable(host, port, timeout):
        attempts.append((host, port))
        return port == 4880

    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        reachable,
    )
    export_path = tmp_path / "tcpip.toml"
    store = autoconfig(subnets=["192.168.0.96/29", "192.168.2.0/30"], export_path=export_path)
    assert store.require_item("equipment.vsg", 1)["resource"] == resource
    assert rm.open_kwargs[-1]["open_timeout"] == 500
    assert rm.opened[-1].timeout == 500
    raw = read_toml(export_path)["equipment"]["vsg"]
    assert (raw[0] if isinstance(raw, list) else raw)["resource"] == resource
    assert attempts == [("192.168.0.99", 111), ("192.168.0.99", 4880)]


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_tcpip_scan_reads_resolved_ipv4_neighbors(monkeypatch, platform) -> None:
    from types import SimpleNamespace

    from colosseum_equipment.autoconfig import tcpip_scan

    monkeypatch.setattr(tcpip_scan, "sys", SimpleNamespace(platform=platform))
    if platform == "linux":
        data = """IP address       HW type  Flags  HW address         Mask  Device
192.168.0.98     0x1      0x0    00:00:00:00:00:00  *     eth0
192.168.0.99     0x1      0x2    02:00:00:00:00:01  *     eth0
"""
        monkeypatch.setattr(tcpip_scan.Path, "read_text", lambda self, **kwargs: data)
    else:
        data = """Interface : 192.168.0.5 --- 0x1
  Internet Address      Physical Address      Type
  192.168.0.99           02-00-00-00-00-01     dynamic
"""
        monkeypatch.setattr(tcpip_scan.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=data))
    assert {str(host) for host in tcpip_scan._cached_ipv4_neighbors()} == {"192.168.0.99"}


@pytest.mark.parametrize("visa", [False, True])
def test_linux_serial_symlinks_share_port_identity_across_discovery_paths(monkeypatch, visa) -> None:
    target, alias, other = "/dev/ttyS0", "/dev/ttyUSB_DIG_PWR_SUPPLY", "/dev/ttyS1"
    idn = "BK PRECISION,9115,1,1"
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.discovery.realpath",
        lambda port: target if port == alias else port,
    )
    resources = {f"ASRL{port}::INSTR": idn for port in (target, alias)} if visa else {}
    rm = _FakeResourceManager(resources)
    serial_opens = []

    def open_serial(port, baud, timeout):
        serial_opens.append(port)
        return _FakeSerialPort(idn=idn, fail_idn=False)

    result = _discover(
        rm, list_comports=lambda: [_ComPort(port) for port in (target, alias, other)], open_serial=open_serial,
    )
    assert [assignment.item_id for assignment in result.assignments] == [1, 2]
    assert result.assignments[1].port == other  # Same IDN, different device.
    if visa:
        assert result.assignments[0].resource == f"ASRL{target}::INSTR"
        assert [(skip.resource, skip.reason) for skip in result.skipped] == [
            (f"ASRL{alias}::INSTR", "duplicate_resource"),
        ]
        assert len(rm.opened) == 1
        assert serial_opens == [other]
    else:
        assert result.assignments[0].port == target
        assert serial_opens == [target, other]


def test_linux_serial_alias_can_succeed_after_visa_target_fails(monkeypatch) -> None:
    target, alias = "/dev/ttyS0", "/dev/ttyUSB_DIG_PWR_SUPPLY"
    monkeypatch.setattr("colosseum_equipment.autoconfig.discovery.realpath", lambda port: target)
    rm = _FakeResourceManager({f"ASRL{target}::INSTR": _FakeInstrument(open_error=OSError("open failed"))})
    result = _discover(
        rm,
        list_comports=lambda: [_ComPort(alias)],
        open_serial=lambda *args: _FakeSerialPort(idn="BK PRECISION,9115,1,1", fail_idn=False),
    )
    assert len(result.assignments) == 1
    assert result.assignments[0].port == alias


def test_default_open_serial_sets_read_and_write_timeouts(monkeypatch) -> None:
    import serial
    from colosseum_equipment.autoconfig.discovery import _default_open_serial

    seen: dict[str, object] = {}

    class _Port:
        def __init__(self, **kwargs: object) -> None:
            seen.update(kwargs)

    monkeypatch.setattr(serial, "Serial", _Port)
    assert isinstance(_default_open_serial("COM3", 115200, 0.5), _Port)
    assert seen == {"port": "COM3", "baudrate": 115200, "timeout": 0.5, "write_timeout": 0.5}


def test_unresponsive_com_port_is_skipped_instead_of_hanging(monkeypatch) -> None:
    import threading

    import serial

    release = threading.Event()

    class _HungPort:
        def __init__(self, **kwargs: object) -> None:
            release.wait(30)

        def close(self) -> None:
            pass

    monkeypatch.setattr(serial, "Serial", _HungPort)
    done: list[object] = []

    def run() -> None:
        try:
            _discover(
                _FakeResourceManager({"GPIB0::1::INSTR": "Keysight Technologies,EDU34450A,1,1"}),
                list_comports=lambda: [_ComPort("COM33"), _ComPort("COM34")],
                timeout=0.05,
            )
            done.append("ok")
        except Exception as exc:  # noqa: BLE001
            done.append(exc)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(10)
    release.set()
    assert not worker.is_alive(), "autoconfig blocked on a COM port that never opened"
    assert done == ["ok"]


def _patch_relay_http(monkeypatch: pytest.MonkeyPatch, bodies_by_host: dict[str, dict[str, str]]) -> None:
    def factory(base_url: str, **kwargs: object) -> _RelayHttpStub:
        host = base_url.removeprefix("http://").rstrip("/")
        return _RelayHttpStub(base_url, bodies=bodies_by_host.get(host, {}), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("colosseum_equipment.autoconfig.discovery.HttpTransport", factory)


def test_default_http_scan_finds_classic_webrelay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {IPv4Address("192.168.100.200")},
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: port == 80,
    )
    _patch_relay_http(monkeypatch, {"192.168.100.200": {"state.xml": _CLASSIC_XML}})
    result = _discover(_FakeResourceManager({}), network_bindings=[_BENCH_BINDING])
    row = result.raw["equipment"]["relay"]
    row = row[0] if isinstance(row, list) else row
    assert row["model"] == "controlbyweb-webrelay"
    assert row["resource"] == "http://192.168.100.200"
    assert row["relay_id"] == 1


def test_http_scan_finds_x410_from_state_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {IPv4Address("192.168.100.201")},
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: port == 80,
    )
    _patch_relay_http(monkeypatch, {"192.168.100.201": {"state.json": _X410_JSON}})
    result = _discover(_FakeResourceManager({}), network_bindings=[_BENCH_BINDING])
    row = result.raw["equipment"]["relay"]
    row = row[0] if isinstance(row, list) else row
    assert row["model"] == "controlbyweb-x410"
    assert row["resource"] == "http://192.168.100.201"


def test_http_scan_skips_unrelated_html(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {IPv4Address("192.168.100.202")},
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: port == 80,
    )
    _patch_relay_http(
        monkeypatch,
        {"192.168.100.202": {"state.json": "<html>ui</html>", "state.xml": "<html>ui</html>"}},
    )
    with pytest.raises(ConfigError, match="no classifiable instruments"):
        _discover(_FakeResourceManager({}), network_bindings=[_BENCH_BINDING])


def test_http_scan_skips_blacklisted_and_assigned_tcpip(monkeypatch: pytest.MonkeyPatch) -> None:
    listed = "TCPIP0::192.168.100.10::INSTR"
    attempts: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {
            IPv4Address("192.168.100.10"),
            IPv4Address("192.168.100.20"),
            IPv4Address("192.168.100.200"),
        },
    )

    def reachable(host: str, port: int, timeout: float) -> bool:
        _ = timeout
        attempts.append((host, port))
        return port == 80

    monkeypatch.setattr("colosseum_equipment.autoconfig.tcpip_scan._reachable", reachable)
    _patch_relay_http(monkeypatch, {"192.168.100.200": {"state.xml": _CLASSIC_XML}})
    result = _discover(
        _FakeResourceManager({listed: "Keysight Technologies,N5182B,1,1"}),
        network_bindings=[
            _BENCH_BINDING,
            IPv4NetworkBinding("eth1", "192.168.100.20", "192.168.100.20", 32),
        ],
        blacklist="eth1",
    )
    assert result.raw["equipment"]["vsg"][0]["resource"] == listed
    relay = result.raw["equipment"]["relay"]
    relay = relay[0] if isinstance(relay, list) else relay
    assert relay["resource"] == "http://192.168.100.200"
    assert ("192.168.100.10", 80) not in attempts
    assert ("192.168.100.20", 80) not in attempts
    assert ("192.168.100.200", 80) in attempts


def test_exhaustive_http_scan_uses_subnet_hosts_not_only_arp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: pytest.fail("an exhaustive scan should not read the ARP cache"),
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: host == "192.168.100.200" and port == 80,
    )
    _patch_relay_http(monkeypatch, {"192.168.100.200": {"state.xml": _CLASSIC_XML}})
    result = _discover(
        _FakeResourceManager({}),
        subnets="192.168.100.200/32",
        exhaustive=True,
    )
    row = result.raw["equipment"]["relay"]
    row = row[0] if isinstance(row, list) else row
    assert row["resource"] == "http://192.168.100.200"


def test_http_scan_accepts_headerless_webrelay_xml(monkeypatch: pytest.MonkeyPatch) -> None:
    xml = b'<?xml version="1.0" encoding="utf-8"?>\n<datavalues><relaystate>1</relaystate></datavalues>\n'
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    port = server.getsockname()[1]

    def serve() -> None:
        while True:
            try:
                conn, _addr = server.accept()
            except OSError:
                return
            conn.recv(4096)
            conn.sendall(xml)
            conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._cached_ipv4_neighbors",
        lambda: {IPv4Address("192.168.100.200")},
    )
    monkeypatch.setattr(
        "colosseum_equipment.autoconfig.tcpip_scan._reachable",
        lambda host, port, timeout: port == 80,
    )

    def factory(base_url: str, **kwargs: object) -> HttpTransport:
        _ = base_url
        return HttpTransport(f"http://127.0.0.1:{port}", timeout=float(kwargs.get("timeout", 2.0)))

    monkeypatch.setattr("colosseum_equipment.autoconfig.discovery.HttpTransport", factory)
    try:
        result = _discover(_FakeResourceManager({}), network_bindings=[_BENCH_BINDING])
    finally:
        server.close()
        thread.join(timeout=2.0)
    row = result.raw["equipment"]["relay"]
    row = row[0] if isinstance(row, list) else row
    assert row["model"] == "controlbyweb-webrelay"
    assert row["resource"] == "http://192.168.100.200"
