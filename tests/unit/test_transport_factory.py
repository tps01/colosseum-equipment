"""Transport factory defaults when config TOML omits driver."""

from __future__ import annotations

import logging
from unittest.mock import patch

import pytest
from colosseum.exceptions import ProceduralFault
from colosseum_equipment.transports.factory import open_transport
from colosseum_equipment.transports.sim import SimTransport


def _visa_kwargs(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "timeout": 5.0,
        "visa_backend": None,
        "sim_definition": None,
        "visa_library": None,
        "baudrate": None,
        "line_mode": False,
    }
    values.update(overrides)
    return values


def test_open_transport_defaults_to_visa_for_psu() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("psu", 1, {"resource": "GPIB::1::INSTR"})
    visa_cls.assert_called_once_with("GPIB::1::INSTR", **_visa_kwargs())


def test_open_transport_defaults_to_asrl_for_serial_kind() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("serial", 1, {"port": "COM4"})
    visa_cls.assert_called_once_with(
        "ASRL4::INSTR",
        **_visa_kwargs(baudrate=115200, line_mode=True),
    )


def test_open_transport_explicit_serial_driver_uses_pyvisa() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("psu", 1, {"driver": "serial", "port": "COM2", "baudrate": 9600})
    visa_cls.assert_called_once_with(
        "ASRL2::INSTR",
        **_visa_kwargs(baudrate=9600, line_mode=True),
    )


def test_open_transport_explicit_sim() -> None:
    with patch("colosseum_equipment.transports.factory.SimTransport", spec=SimTransport) as sim_cls:
        sim_cls.return_value = object()
        open_transport("psu", 1, {"driver": "sim", "resource": "SIM::1"})
    sim_cls.assert_called_once_with("psu", 1, {"driver": "sim", "resource": "SIM::1"})


def test_open_transport_missing_resource_raises() -> None:
    with pytest.raises(ProceduralFault, match="missing `resource`"):
        open_transport("psu", 1, {})


def test_open_transport_port_without_driver_uses_asrl_for_attn() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("attn", 1, {"port": "COM3"})
    visa_cls.assert_called_once_with(
        "ASRL3::INSTR",
        **_visa_kwargs(baudrate=115200, line_mode=True),
    )


def test_open_transport_gnss_com_uses_9600() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("gnss", 1, {"port": "COM7"})
    visa_cls.assert_called_once_with(
        "ASRL7::INSTR",
        **_visa_kwargs(baudrate=9600, line_mode=True),
    )


def test_open_transport_either_port_and_resource_prefers_serial(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
            open_transport(
                "gnss",
                1,
                {"port": "COM5", "resource": "TCPIP0::192.0.2.1::28785::SOCKET"},
            )
    visa_cls.assert_called_once_with(
        "ASRL5::INSTR",
        **_visa_kwargs(baudrate=9600, line_mode=True),
    )
    assert "ignoring resource" in caplog.text


def test_open_transport_gnss_resource_only_uses_visa() -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport(
            "gnss",
            1,
            {"resource": "TCPIP0::192.0.2.1::28785::SOCKET"},
        )
    visa_cls.assert_called_once_with(
        "TCPIP0::192.0.2.1::28785::SOCKET",
        **_visa_kwargs(),
    )


def test_open_transport_serial_kind_without_port_raises() -> None:
    with pytest.raises(ProceduralFault, match="missing `port`"):
        open_transport("serial", 1, {})


def test_open_transport_both_fields_uses_visa_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
            open_transport("psu", 1, {"resource": "GPIB::1::INSTR", "port": "COM1"})
    visa_cls.assert_called_once()
    assert visa_cls.call_args.args[0] == "GPIB::1::INSTR"
    assert "ignoring port" in caplog.text


def test_open_transport_usbtmc_path_bypasses_visa() -> None:
    with (
        patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls,
        patch("colosseum_equipment.transports.usbtmc.UsbtmcTransport") as usbtmc_cls,
    ):
        usbtmc_cls.return_value = object()
        open_transport("psu", 1, {"resource": "/dev/usbtmc0"})
    usbtmc_cls.assert_called_once_with("/dev/usbtmc0", timeout=5.0)
    visa_cls.assert_not_called()


def test_open_transport_asrl_wrapped_usbtmc_bypasses_visa() -> None:
    with (
        patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls,
        patch("colosseum_equipment.transports.usbtmc.UsbtmcTransport") as usbtmc_cls,
    ):
        usbtmc_cls.return_value = object()
        open_transport("psu", 1, {"resource": "ASRL/dev/usbtmc1::INSTR"})
    usbtmc_cls.assert_called_once_with("/dev/usbtmc1", timeout=5.0)
    visa_cls.assert_not_called()


def _psu_open(config: dict[str, object]) -> dict[str, object]:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("psu", 1, config)
    return {**visa_cls.call_args.kwargs, "resource": visa_cls.call_args.args[0]}


@pytest.mark.parametrize(
    ("config", "baudrate", "line_ending"),
    [
        ({"model": "rigol-dp711", "port": "COM3", "driver": "serial"}, 9600, "\n"),
        ({"model": "rigol-dp712", "resource": "ASRL3::INSTR"}, 9600, "\n"),
        ({"model": "rigol-dp711", "port": "COM3", "driver": "serial", "baudrate": 19200, "line_ending": "crlf"}, 19200, "\r\n"),
        ({"model": "rigol-dp832", "port": "COM3", "driver": "serial"}, 115200, "\r\n"),
        ({"model": "bk-9115", "port": "COM3", "driver": "serial"}, 115200, "\r\n"),
        ({"model": "bk-9115", "resource": "ASRL3::INSTR"}, None, "\r\n"),
        ({"model": "rigol-dp2000", "port": "COM3", "driver": "serial", "baudrate": 9600, "line_ending": "lf"}, 9600, "\n"),
    ],
)
def test_psu_serial_profile_sets_documented_baud_and_line_ending(
    config: dict[str, object], baudrate: int | None, line_ending: str,
) -> None:
    opened = _psu_open(config)
    assert opened["baudrate"] == baudrate
    assert opened["line_ending"] == line_ending


@pytest.mark.parametrize(
    "config",
    [
        {"model": "bk-9115", "resource": "GPIB0::5::INSTR"},
        {"model": "bk-9115", "resource": "TCPIP0::192.0.2.1::INSTR"},
        {"model": "keithley-2260b", "resource": "TCPIP0::192.0.2.1::2268::INSTR"},
        {"model": "rigol-dp932a", "resource": "TCPIP0::192.0.2.1::INSTR"},
    ],
)
def test_psu_profile_leaves_non_serial_sessions_alone(config: dict[str, object]) -> None:
    assert "line_ending" not in _psu_open(config)


def test_keithley_2260b_raw_socket_uses_lf() -> None:
    opened = _psu_open({"model": "keithley-2260b", "resource": "TCPIP0::192.0.2.1::2268::SOCKET"})
    assert opened["line_ending"] == "\n"
    assert opened["line_mode"] is False


@pytest.mark.parametrize(
    "config",
    [
        {"model": "rigol-dp2000", "port": "COM3", "driver": "serial"},
        {"model": "rigol-dp2000", "port": "COM3", "driver": "serial", "baudrate": 9600},
        {"model": "rigol-dp2000", "resource": "ASRL3::INSTR", "line_ending": "lf"},
        {"model": "bk-9115", "port": "COM3", "driver": "serial", "line_ending": "cr"},
    ],
)
def test_psu_serial_without_stated_framing_or_with_bad_line_ending_fails_closed(
    config: dict[str, object],
) -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls, pytest.raises(ProceduralFault):
        open_transport("psu", 1, config)
    visa_cls.assert_not_called()

def _vsg_open(config: dict[str, object]) -> dict[str, object]:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls:
        visa_cls.return_value = object()
        open_transport("vsg", 1, config)
    return {**visa_cls.call_args.kwargs, "resource": visa_cls.call_args.args[0]}


@pytest.mark.parametrize(
    ("config", "baudrate", "line_ending"),
    [
        ({"model": "keysight-esg", "port": "COM3", "driver": "serial"}, 9600, "\n"),
        ({"model": "rohde-smiq04b", "resource": "ASRL3::INSTR"}, 9600, None),
        ({"model": "keysight-esg", "port": "COM3", "driver": "serial", "baudrate": 19200, "line_ending": "crlf"}, 19200, "\r\n"),
        ({"model": "rigol-dsg3030", "port": "COM3", "driver": "serial", "baudrate": 115200, "line_ending": "lf"}, 115200, "\n"),
        ({"model": "siglent-ssg5000x", "resource": "ASRL3::INSTR", "baudrate": 9600, "line_ending": "crlf"}, 9600, "\r\n"),
    ],
)
def test_vsg_serial_profile_sets_documented_baud_and_line_ending(
    config: dict[str, object], baudrate: int, line_ending: str | None,
) -> None:
    opened = _vsg_open(config)
    assert opened["baudrate"] == baudrate
    assert opened.get("line_ending") == line_ending


@pytest.mark.parametrize(
    "model",
    [
        "rigol-dsg3030", "rigol-dsg3060", "rigol-dsg3060b", "rigol-dsg3136b", "rigol-dsg800",
        "rigol-dsg5000", "siglent-ssg3000x", "siglent-ssg5000x", "siglent-ssg6000a",
    ],
)
@pytest.mark.parametrize("framing", [{}, {"baudrate": 9600}, {"line_ending": "lf"}])
def test_dsg_and_ssg_serial_fail_closed_without_stated_framing(model: str, framing: dict[str, object]) -> None:
    with patch("colosseum_equipment.transports.visa.VISATransport") as visa_cls, pytest.raises(ProceduralFault):
        open_transport("vsg", 1, {"model": model, "port": "COM3", "driver": "serial", **framing})
    visa_cls.assert_not_called()


def test_dsg_network_sessions_ignore_serial_profile() -> None:
    assert "line_ending" not in _vsg_open({"model": "rigol-dsg3030", "resource": "TCPIP0::192.0.2.1::INSTR"})
