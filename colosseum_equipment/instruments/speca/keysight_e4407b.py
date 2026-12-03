"""Agilent / Keysight E4407B ESA-E spectrum analyzer.

Manual: ESA-E series programmer's reference (Volume 1 and 2) and the E4407B user guide.
Link options: A4H adds GPIB with a parallel port; 1AX adds RS-232 in its place (9600 baud,
8 data bits, 1 stop bit, no parity by default). A serial message needs an explicit
terminator; on GPIB keep EOI. Select ASCII trace format before reading on either link
(this driver selects it temporarily).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from colosseum_equipment._paths import resolve_artifact_path
from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.speca._markers import ModeMarkerSpecA

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_COMMANDS = (
    "align_all",
    "set_center_frequency",
    "set_start_frequency",
    "set_stop_frequency",
    "set_span",
    "set_rbw",
    "set_vbw",
    "set_reference_level",
    "set_sweep_time",
    "set_sweep_points",
    "set_detector",
    "set_attenuation_db",
    "set_auto_attenuation",
    "toggle_preamp",
    "set_averaging_count",
    "set_average_type",
    "set_trigger_source",
    "toggle_trigger_delay",
    "set_trigger_delay",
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
    "user_preset",
    "set_continuous_sweep",
    "arm_sweep",
    "wait_complete",
    "abort",
    "single_sweep",
    "save_trace_data",
    "save_screenshot",
    "measure_bw",
    "measure_center_frequency_hz",
    "measure_trace_power_at_frequency",
)
_DETECTORS = {"NORMAL": "NORM", "AVERAGE": "AVER", "POSITIVE": "POS", "SAMPLE": "SAMP", "NEGATIVE": "NEG"}


@instrument_model("speca", "keysight-e4407b")
@supported_commands(*_COMMANDS)
@_confirmed_generic_commands(*_COMMANDS)
class KeysightE4407BSpecA(ModeMarkerSpecA):
    """ESA-E subset. Power Suite measurements (``CONF``/``FETC``) start a measurement and are refused.

    ``user_preset`` recalls numbered state register 1 (``*RCL 1``); it does not select the
    persistent preset type. ``align_all`` runs ``CAL:ALL?`` (RF alignment needs the reference
    output cabled to the input; the query can report success after a subset). Trigger delay
    applies to the external, line and TV trigger sources.
    """

    _marker_count = 4
    _center_query = "SENS:FREQ:CENT?"
    _span_query = "SENS:FREQ:SPAN?"
    _points_query = "SENS:SWE:POIN?"
    _units_query = "UNIT:POW?"
    _format_setting = ("FORM:DATA", "ASC")
    _max_trace = 3
    _strict_trace = True
    _trace_modes = frozenset({"WRIT", "MAXH", "MINH", "VIEW", "BLAN"})
    _att_command = "SENS:POW:ATT"
    _att_auto_command = "SENS:POW:ATT:AUTO"
    _preamp_command = "SENS:POW:GAIN:STAT"
    _preamp_checked = True
    _trigger_sources = frozenset({"IMM", "VID", "LINE", "EXT", "RFB", "TV"})

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._model = "keysight-e4407b"

    def align_all(self) -> None:
        self._scpi.align_all("CAL:ALL?", success_code=0)

    def set_center_frequency(self, frequency: float) -> None:
        self._scpi.write(f"SENS:FREQ:CENT {frequency:.6f}")

    def set_start_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"SENS:FREQ:STAR {frequency_hz:.6f}")

    def set_stop_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"SENS:FREQ:STOP {frequency_hz:.6f}")

    def set_span(self, span: float) -> None:
        self._scpi.write(f"SENS:FREQ:SPAN {span:.6f}")

    def set_rbw(self, rbw: float) -> None:
        self._scpi.write(f"SENS:BAND:RES {rbw:.6f}")

    def set_vbw(self, vbw: float) -> None:
        self._scpi.write(f"SENS:BAND:VID {vbw}")

    def set_sweep_time(self, seconds: float) -> None:
        self._scpi.write(f"SENS:SWE:TIME {seconds}")

    def set_sweep_points(self, count: int) -> None:
        self._scpi.write(f"SENS:SWE:POIN {int(count)}")

    def set_detector(self, detector: str) -> None:
        token = detector.strip().upper()
        token = _DETECTORS.get(token, token)
        if token not in _DETECTORS.values():
            raise ValueError(f"E4407B detector must be one of {sorted(_DETECTORS)}")
        self._scpi.write(f"SENS:DET {token}")

    def set_averaging_count(self, count: int) -> None:
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 8192:
            raise ValueError("E4407B average count must be 1..8192")
        self._scpi.write(f"SENS:AVER:COUN {count}")
        self._scpi.write("SENS:AVER:STAT ON")

    def set_average_type(self, average_type: str) -> None:
        token = average_type.strip().upper()
        token = {"SCALAR": "SCAL"}.get(token, token)
        if token not in {"LOG", "RMS", "SCAL"}:
            raise ValueError("E4407B average type must be LOG, RMS or SCAL")
        self._scpi.write(f"SENS:AVER:TYPE {token}")

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        from colosseum_equipment.evidence import record_artifact

        remote = "SCREEN.PNG"
        self._scpi.write(f'MMEM:STOR:SCR "{remote}"')
        payload = self._scpi.read_binary_block(f'MMEM:DATA? "{remote}"')
        artifact_path = resolve_artifact_path(path)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(payload)
        evidence_key = key or "speca_screenshot_last"
        record_artifact(
            domain="equipment",
            command="save_screenshot",
            key=evidence_key,
            path=artifact_path,
            value={"bytes": len(payload)},
        )
        return artifact_path

