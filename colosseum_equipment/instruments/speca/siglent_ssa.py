"""Siglent SSA3000X, SSA3000X Plus and SSA5000A analyzers in spectrum-analyzer (SA) mode.

Manuals: SSA3000X programming guide (PG0703X), SSA3000X Plus programming guide
(PG0703P) and SSA5000A user manual (https://siglentna.com/resources/documents/spectrum-analyzers/).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.speca._markers import ModeMarkerSpecA

_ModelT = TypeVar("_ModelT", bound=type)

_SA_COMMANDS = (
    "set_center_frequency",
    "set_start_frequency",
    "set_stop_frequency",
    "set_span",
    "set_rbw",
    "set_vbw",
    "set_reference_level",
    "set_sweep_time",
    "set_sweep_points",
    "toggle_marker",
    "peak_search",
    "set_marker_frequency",
    "measure_marker_frequency",
    "measure_marker_power",
    "next_peak_right",
    "next_peak_left",
    "next_highest_peak",
    "set_marker_to_center",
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
_SSA3000X_COMMANDS = (
    *_SA_COMMANDS,
    "set_attenuation_db",
    "set_auto_attenuation",
    "toggle_preamp",
    "set_trigger_source",
    "set_trace_mode",
    "toggle_delta_marker",
    "measure_marker_delta_frequency",
    "measure_marker_delta_power",
)
_ORIGINAL_COMMANDS = (*_SSA3000X_COMMANDS, "set_averaging_count", "save_screenshot")


def _family(commands: tuple[str, ...]) -> Callable[[str], Callable[[_ModelT], _ModelT]]:
    def factory(slug: str) -> Callable[[_ModelT], _ModelT]:
        def decorate(cls: _ModelT) -> _ModelT:
            return instrument_model("speca", slug)(
                supported_commands(*commands)(_confirmed_generic_commands(*commands)(cls)),
            )

        return decorate

    return factory


ssa3000x_model = _family(_ORIGINAL_COMMANDS)
ssa3000x_plus_model = _family(_SSA3000X_COMMANDS)
ssa5000a_model = _family(_SA_COMMANDS)


class SiglentSsa3000x(ModeMarkerSpecA):
    """SSA3000X SA mode: ASCII traces selected by number, dBm only, 1 to 4 markers and traces.

    Detector, averaging type, trigger delay, alignment and numbered recall are refused (no
    documented mapping). Averaging count is the trace 1 count (``AVER:TRAC1:COUN``).
    Native results (``MEAS:CHP``, ``MEAS:ACPR`` relative fields, ``MEAS:OBW``) fetch what the
    selected measurement already holds; select and complete it first.
    """

    _trace_query = "TRAC:DATA? {trace}"
    _max_trace = 4
    _strict_trace = True
    _units_query = "UNIT:POW?"
    _format_setting = ("FORM", "ASC")
    _trace_modes = frozenset({"WRIT", "MAXH", "MINH", "VIEW", "BLAN", "AVER"})
    _att_command = "POW:ATT"
    _att_auto_command = "POW:ATT:AUTO"
    _preamp_command = "POW:GAIN"
    _preamp_checked = True
    _trigger_sources = frozenset({"IMM", "VID", "EXT"})
    _native_results = True
    _chp_query = "MEAS:CHP:CHP?"
    _obw_query = "MEAS:OBW:OBW?"
    _acp_sources = (("MEAS:ACPR:UPP?", 0), ("MEAS:ACPR:LOW?", 0))

    def set_averaging_count(self, count: int) -> None:
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            raise ValueError("average count must be a positive integer")
        self._scpi.write(f"AVER:TRAC1:COUN {count}")

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        """The SSA3000X returns a bitmap; the file is saved as received, so it must be ``.bmp``."""
        if Path(path).suffix.lower() != ".bmp":
            raise ValueError("the SSA3000X screen dump is a bitmap; use a .bmp path")
        return super().save_screenshot(path, key=key)


class SiglentSsa3000xPlus(SiglentSsa3000x):
    """SSA3000X Plus SA mode (RTSA is a separate command set). No screenshot or averaging count."""

    _points_query = "SWE:POIN?"


class SiglentSsa5000aBase(ModeMarkerSpecA):
    """SSA5000A SA mode: per-trace ``TRAC<n>:DATA?`` and a channel-power result.

    Attenuation, preamp, trigger, detector, averaging, trace type, delta markers, ACPR and
    OBW are refused until their SA-mode headers and tokens are pinned from the user manual.
    """

    _trace_query = "TRAC{trace}:DATA?"
    _max_trace = 4
    _strict_trace = True
    _points_query = "SWE:POIN?"
    _units_query = "UNIT:POW?"
    _format_setting = ("FORM:DATA", "ASC")
    _native_results = True
    _chp_query = "CHP:MEAS:CHP:CHP?"
