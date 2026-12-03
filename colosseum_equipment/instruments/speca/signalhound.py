"""Signal Hound BB60C/SM200C spectrum acquisition through a running Spike server.

Manual: https://signalhound.com/sigdownloads/Spike/docs/html/scpi_programming.html
The resource is the Spike SCPI TCP socket, not a direct USB/device session.
"""

from __future__ import annotations

import math

from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.speca.generic import GenericSpecA
from colosseum_equipment.instruments.speca.trace_csv import parse_trace_amplitudes



_COMMANDS = (
    "set_center_frequency",
    "set_start_frequency",
    "set_stop_frequency",
    "set_span",
    "set_rbw",
    "set_vbw",
    "set_sweep_time",
    "set_reference_level",
    "set_continuous_sweep",
    "arm_sweep",
    "single_sweep",
    "wait_complete",
    "save_trace_data",
    "measure_bw",
    "measure_center_frequency_hz",
    "measure_trace_power_at_frequency",
)


@instrument_model("speca", "signalhound-bb60c-spike", "signalhound-sm200c-spike")
@supported_commands(*_COMMANDS)
@_confirmed_generic_commands(*_COMMANDS)
class SignalHoundSpike(GenericSpecA):
    """Swept SA mode and write traces only; no min/max-pair ambiguity.

    The resource is the Spike application's SCPI TCP socket (default port 5025) on the host
    running Spike, never the analyzer itself. The BB60C reaches that host over USB; the SM200C
    has its own 10 GbE address that Spike uses, which is not the SCPI endpoint. Record the
    hardware model and Spike version with any result. ``wait_complete`` waits on one
    ``*OPC?`` for the acquisition that started it.
    """


    def single_sweep(self) -> None:
        self.arm_sweep()
        self.wait_complete(timeout_s=float(self._config.get("timeout", 60.0)))

    def set_reference_level(self, level_dbm: float) -> None:
        self._scpi.write(f"SENS:POW:RF:RLEV {level_dbm}DBM")

    def _fetch_trace(
        self,
        trace: int,
        *,
        include_frequency: bool = True,
    ) -> tuple[list[float], list[float]]:
        if not 1 <= trace <= 6:
            raise ValueError("Spike trace index must be 1..6")
        with self._scpi.temporary_settings(('TRAC:SEL', f'{trace}'), ('FORM:TRAC', 'ASC')):
            if self._scpi.query("SENS:POW:RF:RLEV:UNIT?").upper() != "DBM":
                raise EquipmentCapabilityError("set reference level in dBm before exporting a dBm trace")
            count = int(self._scpi.query_float("TRAC:POIN?"))
            values = parse_trace_amplitudes(self._scpi.query("TRAC:DATA?"))
            if not values or len(values) != count or any(not math.isfinite(v) for v in values):
                raise EquipmentResponseError("Spike trace length differs from reported point count")
            start = self._scpi.query_float("TRAC:XSTAR?")
            increment = self._scpi.query_float("TRAC:XINC?")
            if not math.isfinite(start) or not math.isfinite(increment) or increment <= 0:
                raise EquipmentResponseError("Spike trace frequency increment must be positive")
            axis = [start + i * increment for i in range(count)] if include_frequency else [float(i) for i in range(count)]
            return axis, values

    def close(self) -> None:
        self._scpi._transport.close()
