"""Rigol DSA800, DSA800E and DSA1000 spectrum analyzers.

Manuals: DSA800 / DSA800E / DSA1000 programming guides
(https://www.rigolna.com/support/downloads/).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.speca._markers import ModeMarkerSpecA

_ModelT = TypeVar("_ModelT", bound=type)

_COMMANDS = (
    "set_center_frequency",
    "set_start_frequency",
    "set_stop_frequency",
    "set_span",
    "set_rbw",
    "set_vbw",
    "set_reference_level",
    "set_sweep_time",
    "set_sweep_points",
    "set_attenuation_db",
    "set_auto_attenuation",
    "toggle_preamp",
    "set_trigger_source",
    "set_trace_mode",
    "toggle_marker",
    "peak_search",
    "set_marker_frequency",
    "measure_marker_frequency",
    "measure_marker_power",
    "next_peak_right",
    "next_peak_left",
    "next_highest_peak",
    "set_marker_to_center",
    "toggle_delta_marker",
    "measure_marker_delta_frequency",
    "measure_marker_delta_power",
    "preset",
    "set_continuous_sweep",
    "arm_sweep",
    "wait_complete",
    "abort",
    "single_sweep",
    "save_trace_data",
    "measure_bw",
    "measure_center_frequency_hz",
    "measure_trace_power_at_frequency",
    "measure_channel_power_dbm",
    "measure_acpr_db",
    "measure_obw_hz",
)


def rigol_model(slug: str) -> Callable[[_ModelT], _ModelT]:
    """Register a catalog class as ``slug`` with the DSA/RSA command subset."""

    def decorate(cls: _ModelT) -> _ModelT:
        return instrument_model("speca", slug)(
            supported_commands(*_COMMANDS)(_confirmed_generic_commands(*_COMMANDS)(cls)),
        )

    return decorate


class RigolDsa(ModeMarkerSpecA):
    """Swept analyzer subset documented by the DSA programming guides.

    Alignment, detector, averaging, trigger delay, numbered recall, delta-marker
    reference and screenshot are refused: the guides document no matching remote
    command (``MMEM:STOR:SCR`` stores a file on the instrument and does not stream
    it). Preamplifier and the advanced measurements need options (DSA1030 and the
    equipped DSA800 units), so they are verified through the error queue.
    Measurements fetch the existing result: configure and complete the
    measurement, run a sweep, then read.
    """

    _trace_query = "TRAC:DATA? TRACE{trace}"
    _max_trace = 3
    _strict_trace = True
    _points_query = "SWE:POIN?"
    _units_query = "UNIT:POW?"
    _format_setting = ("FORM:DATA", "ASC")
    _trace_modes = frozenset({"WRIT", "MAXH", "MINH", "VIEW", "BLAN"})
    _att_command = "POW:ATT"
    _att_auto_command = "POW:ATT:AUTO"
    _preamp_command = "POW:GAIN"
    _preamp_checked = True
    _trigger_source_command = "TRIG:SEQ:SOUR"
    _trigger_sources = frozenset({"IMM", "VID", "EXT"})
    _native_results = True
    _chp_query: str | None = "FETC:CHP:CHP?"
    _obw_query = "FETC:OBW:OBW?"
    # FETC:ACP? -> main power, upper power, upper dBc, lower power, lower dBc.
    _acp_sources = (("FETC:ACP?", 2), ("FETC:ACP?", 4))

    def set_center_frequency(self, frequency: float) -> None:
        self._scpi.write(f":SENSe:FREQuency:CENTer {frequency}")

    def set_span(self, span: float) -> None:
        self._scpi.write(f":SENSe:FREQuency:SPAN {span}")

    def set_rbw(self, rbw: float) -> None:
        self._scpi.write(f":SENSe:BANDwidth:RESolution {rbw}")

    def set_reference_level(self, level_dbm: float) -> None:
        self._scpi.write(f":DISPlay:WINdow:TRACe:Y:SCALe:RLEVel {level_dbm}")

    def set_marker_frequency(self, marker: int, frequency_hz: float) -> None:
        self._scpi.write(f":CALCulate:MARKer{marker}:X {frequency_hz}")

    def measure_marker_power(self, marker: int = 1) -> float:
        return self._scpi.query_float(f":CALCulate:MARKer{marker}:Y?")

    def peak_search(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker(marker)}:MAX:MAX")
