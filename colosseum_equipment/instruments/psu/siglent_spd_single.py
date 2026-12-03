"""Siglent SPD1168X / SPD1305X and SPD3303X/X-E/C supply commands.

Command strings from PyMeasure ``siglent_spdbase.SPDChannel``, the SPD1000X
User Manual EN_03B and the SPD3303X/X-E and SPD3303C Quick Starts. Operations
those documents do not cover raise before any command is sent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments._channels import resolve_channel_count
from colosseum_equipment.instruments.psu.generic import GenericPSU
from colosseum_equipment.instruments.registry import _confirmed_generic_commands

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_SPD3303_COMMANDS = (
    "set_voltage",
    "set_current_limit",
    "set_output",
    "get_voltage",
    "get_current_limit",
    "get_output",
    "measure_voltage",
    "measure_current",
    "measure_power_w",
    "measure_output_state",
    "wait_for_voltage",
    "wait_for_current",
    "get_regulation_mode",
    "set_tracking_mode",
)
_SPD1000X_COMMANDS = (
    *(name for name in _SPD3303_COMMANDS if name != "set_tracking_mode"),
    "set_ovp_v",
    "get_ovp_v",
    "set_ocp_a",
    "get_ocp_a",
    "set_remote_sense",
)


@supported_commands(*_SPD1000X_COMMANDS)
@_confirmed_generic_commands("measure_output_state", "wait_for_voltage", "wait_for_current")
class SiglentSpdSingle(GenericPSU):
    """Shared SPD1168X / SPD1305X overrides; catalog classes keep their own slugs.

    SPD1000X User Manual EN_03B: output and CV/CC come from the ``SYSTem:STATus?``
    bitmap, ``OVP``/``OCP`` set thresholds, and ``MODE:SET 2W|4W`` selects sensing.
    Protection reset is not exposed because the manual does not say whether it
    re-enables the output. USBTMC and LAN.
    """

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._channel_count = 1

    def _ch(self, channel: int) -> str:
        ch = self._require_channel(channel)
        return f"CH{ch}"

    def set_voltage(self, voltage: float, *, channel: int = 1) -> None:
        tag = self._ch(channel)
        self._scpi.write(f"{tag}:VOLT {voltage:g}")

    def set_current_limit(self, current: float, *, channel: int = 1) -> None:
        tag = self._ch(channel)
        self._scpi.write(f"{tag}:CURR {current:g}")

    def set_output(self, enabled: bool, *, channel: int = 1) -> None:
        tag = self._ch(channel)
        self._scpi.write(f"OUTP {tag},ON" if enabled else f"OUTP {tag},OFF")

    def get_voltage(self, *, channel: int = 1) -> float:
        tag = self._ch(channel)
        return self._scpi.query_float(f"{tag}:VOLT?")

    def get_current_limit(self, *, channel: int = 1) -> float:
        tag = self._ch(channel)
        return self._scpi.query_float(f"{tag}:CURR?")

    def measure_voltage(self, *, channel: int = 1) -> float:
        tag = self._ch(channel)
        return self._scpi.query_float(f"MEAS:VOLT? {tag}")

    def measure_current(self, *, channel: int = 1) -> float:
        tag = self._ch(channel)
        return self._scpi.query_float(f"MEAS:CURR? {tag}")

    def measure_power_w(self, *, channel: int = 1) -> float:
        tag = self._ch(channel)
        return self._scpi.query_float(f"MEAS:POW? {tag}")

    def _status(self, channel: int) -> int:
        self._ch(channel)
        raw = self._scpi.query("SYST:STAT?").strip()
        try:
            value = int(raw, 16)
            if not 0 <= value <= 0x3FF:
                raise ValueError("out of range")
        except ValueError as exc:
            raise EquipmentResponseError(f"invalid SPD status: {raw!r}") from exc
        return value

    def get_output(self, *, channel: int = 1) -> bool:
        # Output flags occupy bits 4 and 5 (CH1, CH2).
        return bool(self._status(channel) & (1 << (channel + 3)))

    def get_regulation_mode(self, *, channel: int = 1) -> str:
        # Regulation flags occupy bits 0 and 1 (0=CV, 1=CC).
        return "cc" if self._status(channel) & (1 << (channel - 1)) else "cv"

    def set_ovp_v(self, voltage: float, *, channel: int = 1) -> None:
        self._ch(channel)
        self._scpi.write(f"OVP {float(voltage):g}")

    def get_ovp_v(self, *, channel: int = 1) -> float:
        self._ch(channel)
        return self._scpi.query_float("OVP?")

    def set_ocp_a(self, current: float, *, channel: int = 1) -> None:
        self._ch(channel)
        self._scpi.write(f"OCP {float(current):g}")

    def get_ocp_a(self, *, channel: int = 1) -> float:
        self._ch(channel)
        return self._scpi.query_float("OCP?")

    def set_remote_sense(self, enabled: bool, *, channel: int = 1) -> None:
        self._ch(channel)
        self._scpi.write(f"MODE:SET {'4W' if enabled else '2W'}")


@supported_commands(*_SPD3303_COMMANDS)
class SiglentSpd3303(SiglentSpdSingle):
    """SPD3000X Quick Start, pp.29?34: explicit channels and status bitmap.

    https://siglentna.com/wp-content/uploads/dlm_uploads/2017/10/SPD3303X_QuickStart_QS0503X-E01B-1.pdf
    CH3 permits output switching only; it is not an adjustable CH1/CH2. The
    manual lists no adjustable protection, remote sense or slew. USBTMC and LAN.
    """

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        count = resolve_channel_count(config, default=3)
        if count not in (1, 2, 3):
            raise EquipmentCapabilityError("SPD3303X/X-E has three outputs")
        GenericPSU.__init__(self, transport, {**config, "channels": count})

    def _ch(self, channel: int) -> str:
        ch = self._require_channel(channel)
        if ch == 3:
            raise EquipmentCapabilityError("SPD3303 CH3 supports output switching only")
        return f"CH{ch}"

    def set_output(self, enabled: bool, *, channel: int = 1) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"OUTP CH{ch},{'ON' if enabled else 'OFF'}")

    def set_tracking_mode(self, mode: str, *, channel: int = 1) -> None:
        self._ch(channel)
        modes = {"independent": 0, "series": 1, "parallel": 2, "0": 0, "1": 1, "2": 2}
        token = mode.strip().lower()
        if token not in modes:
            raise EquipmentCapabilityError(f"unsupported SPD3303 tracking mode {mode!r}")
        self._scpi.write(f"OUTP:TRACK {modes[token]}")

