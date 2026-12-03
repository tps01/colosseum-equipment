"""Rigol DP700 and DP800 supplies, plus the protection dialect they share with DP900/DP2000.

Command strings from python-ivi ``ivi.scpi.dcpwr`` / ``ivi.rigol.rigolDP800``
and the DP700 / DP900 / DP2000 programming guides. Output, OVP and OCP state
queries reply ``ON``/``OFF`` on DP700 and DP800 and ``1``/``0`` on DP900 and
DP2000. Protection trips reply ``YES``/``NO`` (DP700) or ``1``/``0`` (DP900).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments._capabilities import public_commands, supported_commands
from colosseum_equipment.instruments._channels import resolve_channel_count
from colosseum_equipment.instruments.psu.generic import GenericPSU
from colosseum_equipment.instruments.psu.multi_range import _binary
from colosseum_equipment.instruments.registry import _confirmed_generic_commands

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport


def _tripped(raw: str, label: str) -> bool:
    value = raw.strip().upper()
    if value in ("1", "YES"):
        return True
    if value in ("0", "NO"):
        return False
    raise EquipmentResponseError(f"invalid {label}: {raw!r}")


def _on_off(mode: str) -> str:
    token = mode.strip().upper()
    if token not in ("ON", "OFF"):
        raise EquipmentCapabilityError(f"unsupported tracking mode {mode!r}; use ON or OFF")
    return token


_SHARED = (
    "set_voltage",
    "get_voltage",
    "set_current_limit",
    "get_current_limit",
    "set_output",
    "measure_voltage",
    "measure_current",
    "measure_output_state",
    "get_regulation_mode",
    "set_ovp_v",
    "get_ovp_v",
    "set_ocp_a",
    "get_ocp_a",
    "toggle_ovp",
    "toggle_ocp",
    "wait_for_voltage",
    "wait_for_current",
)


@_confirmed_generic_commands(*_SHARED)
class _RigolPSU(GenericPSU):
    """Fixed-output Rigol supply. ``INST:NSEL`` selects an output on multi-output models.

    Protection clears use the ``:OUTPut:OVP|OCP:CLEar`` form, which clears the
    event without enabling the output (the ``:SOURce`` clears also enable it).
    """

    _outputs = 1
    _clear = "CLE"

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        count = resolve_channel_count(config, default=self._outputs)
        if not 1 <= count <= self._outputs:
            raise EquipmentCapabilityError(
                f"{config.get('model', 'psu')} has {self._outputs} output(s), not {count}",
            )
        self._always_select_channel = self._outputs > 1
        super().__init__(transport, {**config, "channels": count})

    def _apply_channel(self, channel: int) -> int:
        ch = self._require_channel(channel)
        if self._outputs > 1:
            self._scpi.write(f"{self._channel_command} {ch}")
        return ch

    def _require_feature(self, channel: int, allowed: tuple[int, ...], feature: str) -> int:
        ch = self._require_channel(channel)
        if ch not in allowed:
            raise EquipmentCapabilityError(
                f"psu model `{self._model}` does not support {feature} on channel {ch}",
            )
        return ch

    def get_output(self, *, channel: int = 1) -> bool:
        with self._selected_channel(channel):
            return _binary(self._scpi.query("OUTP?"), "output state", textual=True)

    def measure_power_w(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("MEAS:POW?")

    def get_ovp_enabled(self, *, channel: int = 1) -> bool:
        with self._selected_channel(channel):
            return _binary(self._scpi.query("VOLT:PROT:STAT?"), "OVP state", textual=True)

    def get_ocp_enabled(self, *, channel: int = 1) -> bool:
        with self._selected_channel(channel):
            return _binary(self._scpi.query("CURR:PROT:STAT?"), "OCP state", textual=True)

    def clear_protection(self, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:OVP:{self._clear}")
        self._scpi.write(f"OUTP:OCP:{self._clear}")

    def get_fault_status(self, *, channel: int = 1) -> str:
        with self._selected_channel(channel):
            ovp = _tripped(self._scpi.query("VOLT:PROT:TRIP?"), "OVP trip state")
            ocp = _tripped(self._scpi.query("CURR:PROT:TRIP?"), "OCP trip state")
        return f"ovp={int(ovp)},ocp={int(ocp)}"


@supported_commands(
    *public_commands(
        GenericPSU, "set_remote_sense", "set_slew_voltage", "set_slew_current", "set_tracking_mode",
    ),
)
class RigolDp700(_RigolPSU):
    """DP700 programming guide: one output, ``OUTPut:OVP|OCP:CLEAR``, YES/NO trip replies.

    DP700 RS-232 uses LF line ends. The guide does not say whether a clear
    re-enables the output.
    """

    _clear = "CLEAR"


@supported_commands(*public_commands(GenericPSU, "set_slew_voltage", "set_slew_current"))
class RigolDp800(_RigolPSU):
    """Shared DP800 overrides; catalog classes keep their own slugs and output counts.

    Remote sense and tracking exist only on the channels a catalog class lists.
    RS-232 uses CRLF line ends.
    """

    _channel_command = "instrument:nselect"
    _sense_channels: tuple[int, ...] = ()
    _tracking_channels: tuple[int, ...] = ()

    def set_voltage(self, voltage: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"source:voltage:level {voltage:.6f}")

    def set_current_limit(self, current: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"source:current:level {current:.6f}")

    def set_output(self, enabled: bool, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write("output on" if enabled else "output off")

    def get_voltage(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("source:voltage:level?")

    def get_current_limit(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("source:current:level?")

    def measure_voltage(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("measure:voltage?")

    def measure_current(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("measure:current?")

    def set_ovp_v(self, voltage: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"source:voltage:protection:level {voltage:.6f}")

    def set_ocp_a(self, current: float, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(f"source:current:protection:level {current:.6f}")

    def toggle_ovp(self, enabled: bool, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(
            "source:voltage:protection:state on" if enabled else "source:voltage:protection:state off",
        )

    def toggle_ocp(self, enabled: bool, *, channel: int = 1) -> None:
        self._apply_channel(channel)
        self._scpi.write(
            "source:current:protection:state on" if enabled else "source:current:protection:state off",
        )

    def get_ovp_v(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("source:voltage:protection:level?")

    def get_ocp_a(self, *, channel: int = 1) -> float:
        with self._selected_channel(channel):
            return self._scpi.query_float("source:current:protection:level?")

    def set_remote_sense(self, enabled: bool, *, channel: int = 1) -> None:
        ch = self._require_feature(channel, self._sense_channels, "remote sense")
        self._scpi.write(f"OUTP:SENS CH{ch},{'ON' if enabled else 'OFF'}")

    def set_tracking_mode(self, mode: str, *, channel: int = 1) -> None:
        self._require_feature(channel, self._tracking_channels, "tracking")
        state = _on_off(mode)
        self._apply_channel(channel)
        self._scpi.write(f"OUTP:TRAC {state}")
