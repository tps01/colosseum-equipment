"""Rigol DP900, DP2031 and DP1116A supplies.

DP900 programming guide and DP2000 programming guide: after an ``APPLy``, an
``OUTPut`` command with no channel acts on every previously applied output, so
output state always names its channel. DP1116A programming guide: one output
with a distinct ``OUTPut:OVP|OCP`` protection tree.
"""

from __future__ import annotations

from colosseum_equipment.instruments._capabilities import public_commands, supported_commands
from colosseum_equipment.instruments.psu.generic import GenericPSU
from colosseum_equipment.instruments.psu.multi_range import _binary
from colosseum_equipment.instruments.psu.rigol_dp800 import _on_off, _RigolPSU


class _RigolDp900Family(_RigolPSU):
    """Three outputs. Voltage, current and measurements follow the ``INST:NSEL`` selection."""

    _outputs = 3

    def _tag(self, channel: int) -> str:
        return f"CH{self._require_channel(channel)}"

    def set_output(self, enabled: bool, *, channel: int = 1) -> None:
        tag = self._tag(channel)
        self._scpi.write(f"OUTP {tag},{'ON' if enabled else 'OFF'}")

    def get_output(self, *, channel: int = 1) -> bool:
        tag = self._tag(channel)
        return _binary(self._scpi.query(f"OUTP? {tag}"), "output state", textual=True)

    def set_tracking_mode(self, mode: str, *, channel: int = 1) -> None:
        # OUTP:TRAC links CH1 and CH2 as a pair; the channel does not select one of them.
        self._require_feature(channel, (1, 2), "tracking")
        self._scpi.write(f"OUTP:TRAC {_on_off(mode)}")


@supported_commands(
    *public_commands(GenericPSU, "set_remote_sense", "set_slew_voltage", "set_slew_current"),
)
class RigolDp900(_RigolDp900Family):
    """DP932A / DP932U. The guide documents no remote-sense command."""


@supported_commands(*public_commands(GenericPSU, "set_slew_voltage", "set_slew_current"))
class RigolDp2031(_RigolDp900Family):
    """DP2031. Remote sense is ``SYST:SENS CHn,ON|OFF``."""

    def set_remote_sense(self, enabled: bool, *, channel: int = 1) -> None:
        tag = self._tag(channel)
        self._scpi.write(f"SYST:SENS {tag},{'ON' if enabled else 'OFF'}")


@supported_commands(
    *public_commands(
        GenericPSU,
        "get_regulation_mode",
        "clear_protection",
        "get_fault_status",
        "set_remote_sense",
        "set_slew_voltage",
        "set_slew_current",
        "set_tracking_mode",
    ),
)
class RigolDp1116(_RigolPSU):
    """DP1116A. One output; 16 V/10 A and 32 V/5 A are ranges, not channels."""

    def set_ovp_v(self, voltage: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:OVP {float(voltage):.6f}")

    def set_ocp_a(self, current: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:OCP {float(current):.6f}")

    def toggle_ovp(self, enabled: bool, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:OVP:STAT {'ON' if enabled else 'OFF'}")

    def toggle_ocp(self, enabled: bool, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:OCP:STAT {'ON' if enabled else 'OFF'}")

    def get_ovp_v(self, *, channel: int = 1) -> float:
        self._require_channel(channel)
        return self._scpi.query_float("OUTP:OVP?")

    def get_ocp_a(self, *, channel: int = 1) -> float:
        self._require_channel(channel)
        return self._scpi.query_float("OUTP:OCP?")

    def get_ovp_enabled(self, *, channel: int = 1) -> bool:
        self._require_channel(channel)
        return _binary(self._scpi.query("OUTP:OVP:STAT?"), "OVP state", textual=True)

    def get_ocp_enabled(self, *, channel: int = 1) -> bool:
        self._require_channel(channel)
        return _binary(self._scpi.query("OUTP:OCP:STAT?"), "OCP state", textual=True)
