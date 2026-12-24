"""Rohde & Schwarz FSW signal and spectrum analyzer, Spectrum application.

Manual: R&S FSW User Manual (free PDF on rohde-schwarz.com).
Remote control is the LAN instrument service or GPIB; a raw socket needs LF framing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import EquipmentResponseError
from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.speca._markers import ModeMarkerSpecA

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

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
    "set_marker_delta_reference",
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


@instrument_model("speca", "rohde-fsw")
@supported_commands(*_COMMANDS)
@_confirmed_generic_commands(*_COMMANDS)
class RohdeFswSpecA(ModeMarkerSpecA):
    """FSW Spectrum application, measurement window ``window`` (config key, default 1).

    Delta markers use the ``CALC<w>:DELT<m>`` branch with a reference marker; the frequency
    read is the relative ``X:REL?``. Power results come from ``CALC:MARK:FUNC:POW:RES?``
    for the selected measurement (``CPOW``, ``ACP`` or ``OBW``); select it and run a sweep
    first. Detector, averaging, trace mode, trigger delay (the FSW uses ``TRIG:HOLD``),
    alignment, numbered recall and screenshot are refused (no mapping pinned).
    """

    _marker_count = 16
    _max_trace = 6
    _strict_trace = True
    _points_query = "SWE:POIN?"
    _units_query = "UNIT:POW?"
    _format_setting = ("FORM", "ASC")
    _trigger_sources = frozenset({"IMM", "EXT", "EXT2", "EXT3", "IFP", "RFP", "VID"})

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._model = "rohde-fsw"
        self._spectrum_checked = False

    @property
    def _window(self) -> int:
        window = self._config.get("window", 1)
        if isinstance(window, bool) or not isinstance(window, int) or not 1 <= window <= 16:
            raise ValueError("FSW window must be an integer 1..16")
        return int(window)

    def _marker(self, marker: int) -> str:
        super()._marker(marker)
        return f"CALC{self._window}:MARK{marker}"

    def _require_spectrum(self) -> None:
        """The Spectrum application must be active; other applications use other results."""
        if not self._spectrum_checked:
            self._scpi.require_setting("INST:SEL?", "SAN")
            self._spectrum_checked = True

    def _trace_command(self, trace: int) -> str:
        return f"TRAC{self._window}:DATA? TRACE{trace}"

    def _fetch_trace(self, trace: int, *, include_frequency: bool = True) -> tuple[list[float], list[float]]:
        self._require_spectrum()
        return super()._fetch_trace(trace, include_frequency=include_frequency)

    def set_rbw(self, rbw: float) -> None:
        self._scpi.write(f"BAND {rbw:.6f}")

    def set_vbw(self, vbw: float) -> None:
        self._scpi.write(f"BAND:VID {vbw:.6f}")

    def set_reference_level(self, level_dbm: float) -> None:
        self._scpi.write(f"DISP:TRAC:Y:RLEV {level_dbm:.3f}")

    def toggle_marker(self, marker: int, enabled: bool) -> None:
        self._scpi.write(f"{self._marker(marker)}:STAT {'ON' if enabled else 'OFF'}")

    def peak_search(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker(marker)}:MAX")

    def set_marker_frequency(self, marker: int, frequency_hz: float) -> None:
        self._scpi.write(f"{self._marker(marker)}:X {frequency_hz:.6f}")

    def measure_marker_power(self, marker: int = 1) -> float:
        return self._scpi.query_float(f"{self._marker(marker)}:Y?")

    def measure_marker_frequency(self, marker: int = 1) -> float:
        return self._scpi.query_float(f"{self._marker(marker)}:X?")

    def _delta(self, marker: int) -> str:
        self._marker(marker)
        return f"CALC{self._window}:DELT{marker}"

    def toggle_delta_marker(self, marker: int, enabled: bool) -> None:
        self._scpi.write(f"{self._delta(marker)}:STAT {'ON' if enabled else 'OFF'}")

    def set_marker_delta_reference(self, marker: int, reference_marker: int) -> None:
        command = self._delta(marker)
        self._marker(reference_marker)
        self._scpi.write(f"{command}:MREF {reference_marker}")

    def measure_marker_delta_frequency(self, marker: int = 1) -> float:
        """Frequency offset from the reference marker in hertz (relative ``X:REL?``, not absolute)."""
        self._require_spectrum()
        return self._scpi.query_float(f"{self._delta(marker)}:X:REL?")

    def measure_marker_delta_power(self, marker: int = 1) -> float:
        """Level difference from the reference marker in dB."""
        self._require_spectrum()
        return self._scpi.query_float(f"{self._delta(marker)}:Y?")

    def _power_result(self, selector: str) -> list[float]:
        self._require_spectrum()
        calc = f"CALC{self._window}"
        self._scpi.require_setting(f"{calc}:MARK:FUNC:POW:SEL?", selector)
        return self._checked_fields(f"{calc}:MARK:FUNC:POW:RES? {selector}")

    def measure_channel_power_dbm(self, marker: int = 1) -> float:
        """Channel power in dBm of the selected ``CPOW`` measurement (fetch; no new sweep)."""
        return self._power_result("CPOW")[0]

    def measure_obw_hz(self, start_hz: float, stop_hz: float, **_options: object) -> float:
        """Occupied bandwidth in hertz of the selected ``OBW`` measurement (fetch; no new sweep)."""
        return self._power_result("OBW")[0]

    def measure_acpr_db(self, *, side: str = "both") -> float:
        """Relative adjacent-channel power in dB from the selected ``ACP`` measurement.

        Fields are: transmit power, then lower and upper adjacent (dB). ``both`` is the larger
        of the two relative levels.
        """
        side_key = side.strip().lower()
        if side_key not in ("upper", "lower", "both"):
            raise ValueError(f"unsupported ACPR side: {side}")
        fields = self._power_result("ACP")
        if len(fields) < 3:
            raise EquipmentResponseError("FSW ACP result has no adjacent-channel fields")
        wanted = {"lower": (fields[1],), "upper": (fields[2],), "both": (fields[1], fields[2])}[side_key]
        return max(wanted)
