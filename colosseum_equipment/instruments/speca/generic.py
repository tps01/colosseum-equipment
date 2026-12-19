from __future__ import annotations

import math
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from colosseum_equipment._paths import resolve_artifact_path
from colosseum_equipment.evidence import record_artifact
from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments._base import ScpiInstrumentMixin
from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.registry import best_effort_commands, instrument_model
from colosseum_equipment.instruments.speca.bandwidth import BandwidthMethod, RefPowerMethod, bandwidth_edges_hz
from colosseum_equipment.instruments.speca.trace_csv import (
    frequency_axis,
    parse_trace_amplitudes,
    read_trace_power_at_frequency,
    write_trace_csv,
)
from colosseum_equipment.instruments.speca.trace_plot import _write_trace_plot, read_trace_csv, write_trace_plot
from colosseum_equipment.protocols.scpi import SCPIHelper, is_no_error

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport


_TRACE_MODE_ALIASES = {
    "WRITE": "WRIT", "MAXHOLD": "MAXH", "MINHOLD": "MINH", "AVERAGE": "AVER", "BLANK": "BLAN",
}


@instrument_model("speca", "generic", extra_optional=("center_freq", "span", "rbw", "window"))
@best_effort_commands
class GenericSpecA(ScpiInstrumentMixin):
    """Generic SCPI spectrum analyzer (vendor models extend).

    Acquisition contract (best-effort SCPI dialect):
    - ``arm_sweep`` / ``single_sweep`` arm acquisition; ``single_sweep`` also waits for OPC
    - ``wait_complete`` blocks with a bounded timeout; ``abort`` cancels in progress
    - ``measure_marker_*`` fetch the last completed sweep (do not re-arm)
    - Trace export and analysis read existing data; acquire explicitly first
    """

    _model = "generic"

    # Trace transfer template. Named families set these attributes; ``generic`` leaves the
    # optional ones unset and keeps its permissive, scalar-ASCII-in-dBm behavior.
    _trace_query = "TRAC:DATA? TRACE{trace}"
    _center_query = "FREQ:CENT?"
    _span_query = "FREQ:SPAN?"
    _points_query: str | None = None
    _units_query: str | None = None
    _format_setting: tuple[str, str] | None = None
    _max_trace: int | None = None
    _strict_trace = False
    # Header, token and result tables. The defaults are the ``generic`` profile's best-effort
    # dialect; named families override them from their programming guide.
    _att_command = "INP:ATT"
    _att_auto_command = "INP:ATT:AUTO"
    _preamp_command = "INP:GAIN:STAT"
    _preamp_checked = False  # option-dependent: verify through the error queue
    _trigger_source_command = "TRIG:SOUR"
    _trigger_sources: frozenset[str] | None = None
    _trace_mode_command = "TRAC{trace}:MODE"
    _trace_modes: frozenset[str] | None = None
    _native_results = False  # named families use only the documented result queries below
    _chp_query: str | None = None
    _obw_query: str | None = None
    # (query, field index) for the upper and lower adjacent channel, relative dB.
    _acp_sources: tuple[tuple[str, int], tuple[str, int]] | None = None
    # Last saved trace CSV and its trace number; cleared when a new sweep is armed.
    _last_trace_path: Path | None = None
    _last_trace_number = 1

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        self._scpi = SCPIHelper(transport)
        self._config = config
        self._model = str(config.get("model", "generic")).lower()
        self._sweep_id = ""
        if "center_freq" in config:
            self.set_center_frequency(float(config["center_freq"]))
        if "span" in config:
            self.set_span(float(config["span"]))
        if "rbw" in config:
            self.set_rbw(float(config["rbw"]))

    def align_all(self) -> None:
        unsupported(self._model, "align_all")

    def set_center_frequency(self, frequency: float) -> None:
        self._scpi.write(f"FREQ:CENT {frequency:.6f}")

    def set_start_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"FREQ:STAR {frequency_hz:.6f}")

    def set_stop_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"FREQ:STOP {frequency_hz:.6f}")

    def set_span(self, span: float) -> None:
        self._scpi.write(f"FREQ:SPAN {span:.6f}")

    def set_rbw(self, rbw: float) -> None:
        self._scpi.write(f"BAND:RES {rbw:.6f}")

    def _marker_command(self, marker: int) -> str:
        return f"CALC:MARK{marker}"

    def toggle_marker(self, marker: int, enabled: bool) -> None:
        self._scpi.write(f"{self._marker_command(marker)}:STAT {'ON' if enabled else 'OFF'}")

    def peak_search(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker_command(marker)}:MAX")

    def next_peak_right(self, marker: int = 1) -> None:
        self._scpi.write(f"CALC:MARK{marker}:MAX:RIGH")

    def next_peak_left(self, marker: int = 1) -> None:
        self._scpi.write(f"CALC:MARK{marker}:MAX:LEFT")

    def next_highest_peak(self, marker: int = 1) -> None:
        """Move the marker to the next-highest peak (distinct from global ``peak_search``)."""
        self._scpi.write(f"CALC:MARK{marker}:MAX:NEXT")

    def set_marker_to_center(self, marker: int = 1) -> None:
        """Place a marker at the current center frequency (the analyzer center does not move)."""
        center = self._scpi.query_float("FREQ:CENT?")
        self._scpi.write(f"CALC:MARK{marker}:X {center:.6f}")

    def toggle_delta_marker(self, marker: int, enabled: bool) -> None:
        self._scpi.write(f"{self._marker_command(marker)}:DELT:STAT {'ON' if enabled else 'OFF'}")

    def set_marker_delta_reference(self, marker: int, reference_marker: int) -> None:
        self._scpi.write(f"CALC:MARK{marker}:DELT:REF {int(reference_marker)}")

    def measure_marker_delta_frequency(self, marker: int = 1) -> float:
        """Read delta-marker frequency offset in hertz (last sweep; does not re-arm)."""
        return self._scpi.query_float(f"{self._marker_command(marker)}:DELT:X?")

    def measure_marker_delta_power(self, marker: int = 1) -> float:
        """Read delta-marker amplitude in dB (last sweep; does not re-arm)."""
        return self._scpi.query_float(f"CALC:MARK{marker}:DELT:Y?")

    def set_attenuation_db(self, attenuation_db: float) -> None:
        if not math.isfinite(attenuation_db) or attenuation_db < 0:
            raise ValueError("attenuation must be a finite, non-negative dB value")
        self._scpi.write(f"{self._att_command} {attenuation_db:.3f}")

    def set_auto_attenuation(self, enabled: bool) -> None:
        self._scpi.write(f"{self._att_auto_command} {'ON' if enabled else 'OFF'}")

    def toggle_preamp(self, enabled: bool) -> None:
        command = f"{self._preamp_command} {'ON' if enabled else 'OFF'}"
        if self._preamp_checked:
            self._checked_write(command)
        else:
            self._scpi.write(command)

    def set_averaging_count(self, count: int) -> None:
        self._scpi.write(f"SWE:COUN {int(count)}")

    def set_average_type(self, average_type: str) -> None:
        self._scpi.write(f"AVER:TYPE {average_type.upper()}")

    def set_sweep_points(self, count: int) -> None:
        self._scpi.write(f"SWE:POIN {int(count)}")

    def toggle_trigger_delay(self, enabled: bool) -> None:
        self._scpi.write(f"TRIG:DEL:STAT {'ON' if enabled else 'OFF'}")

    def set_trigger_delay(self, delay_s: float) -> None:
        self._scpi.write(f"TRIG:DEL {delay_s:.9f}")

    def set_trigger_source(self, source: str) -> None:
        token = source.strip().upper()
        if self._trigger_sources is not None and token not in self._trigger_sources:
            raise ValueError(f"{self._model} trigger source must be one of {sorted(self._trigger_sources)}")
        self._scpi.write(f"{self._trigger_source_command} {token if self._trigger_sources else source}")

    def user_preset(self) -> None:
        self._scpi.write("*RCL 1")
        self._scpi.wait_opc()

    def set_marker_frequency(self, marker: int, frequency_hz: float) -> None:
        self._scpi.write(f"CALC:MARK{marker}:X {frequency_hz:.6f}")

    def measure_marker_power(self, marker: int = 1) -> float:
        """Read marker amplitude in dBm from the last completed sweep."""
        return self._scpi.query_float(f"CALC:MARK{marker}:Y?")

    def measure_marker_frequency(self, marker: int = 1) -> float:
        """Read marker frequency in hertz from the last completed sweep."""
        return self._scpi.query_float(f"{self._marker_command(marker)}:X?")

    def _native_fields(self, query: str) -> list[float]:
        """Read a comma-separated native result; every field must be numeric, so error text never parses."""
        fields = [part.strip() for part in self._scpi.query(query).split(",")]
        try:
            numbers = [float(part) for part in fields]
        except ValueError as exc:
            raise EquipmentResponseError(f"{query} returned an unusable result: {fields!r}") from exc
        if not all(math.isfinite(value) for value in numbers):
            raise EquipmentResponseError(f"{query} returned a non-finite result")
        return numbers

    def _native_field(self, query: str, index: int = 0) -> float:
        numbers = self._native_fields(query)
        if not 0 <= index < len(numbers):
            raise EquipmentResponseError(f"{query} returned {len(numbers)} fields; expected field {index}")
        return numbers[index]

    def _drained_errors(self) -> list[str]:
        return [entry for entry in self._scpi.drain_error_queue() if not is_no_error(entry)]

    def _checked_fields(self, query: str) -> list[float]:
        """``_native_fields`` for option-dependent results; a queued instrument error means absent."""
        self._scpi.drain_error_queue()
        failure: EquipmentResponseError | None = None
        numbers: list[float] = []
        try:
            numbers = self._native_fields(query)
        except EquipmentResponseError as exc:
            failure = exc
        errors = self._drained_errors()
        if errors:
            raise EquipmentCapabilityError(f"speca model `{self._model}` rejected {query}: {errors[0]}")
        if failure is not None:
            raise failure
        return numbers

    def _checked_native(self, query: str, index: int = 0) -> float:
        numbers = self._checked_fields(query)
        if not 0 <= index < len(numbers):
            raise EquipmentResponseError(f"{query} returned {len(numbers)} fields; expected field {index}")
        return numbers[index]

    def _checked_write(self, command: str) -> None:
        """Write an option-dependent setting, then surface a queued instrument error."""
        self._scpi.checked_write(command, label=f"speca model `{self._model}`")

    def _native_result(self, query: str | None, label: str, index: int = 0) -> float:
        if query is None:
            unsupported(self._model, label, detail="no documented fetch-only result")
        return self._checked_native(query, index)

    def _native_acpr(self, side: str) -> float:
        side_key = side.strip().lower()
        if side_key not in ("upper", "lower", "both"):
            raise ValueError(f"unsupported ACPR side: {side}")
        if self._acp_sources is None:
            unsupported(self._model, "measure_acpr_db", detail="no documented fetch-only result")
        wanted = {"upper": (0,), "lower": (1,), "both": (0, 1)}[side_key]
        cache: dict[str, list[float]] = {}
        values = []
        for position in wanted:
            query, index = self._acp_sources[position]
            if query not in cache:
                cache[query] = self._checked_fields(query)
            if index >= len(cache[query]):
                raise EquipmentResponseError(f"{query} returned {len(cache[query])} fields; expected field {index}")
            values.append(cache[query][index])
        return max(values)  # ``both`` is the worse (larger) of the two relative levels

    def _try_query_float(self, command: str) -> float | None:
        try:
            value = self._scpi.query_float(command)
        except Exception:
            return None
        if value != value:  # NaN
            return None
        return value

    def measure_channel_power_dbm(self, marker: int = 1) -> float:
        """Instrument channel-power result when CALC supports it (fetch; no new sweep)."""
        if self._native_results:
            return self._native_result(self._chp_query, "measure_channel_power_dbm")
        for command in (
            f"CALC:MARK{marker}:FUNC:POW:RES?",
            "CALC:POW:CHP:POW?",
            "CALC:POW:CHP?",
        ):
            value = self._try_query_float(command)
            if value is not None:
                return value
        raise EquipmentCapabilityError(
            f"speca model `{self._model}` has no supported channel-power CALC query",
        )

    def measure_acpr_db(self, *, side: str = "both") -> float:
        """Adjacent-channel power ratio in dB when limit/ACP CALC exists (fetch).

        Named families return the relative (dBc) result; ``both`` is the larger of the two sides.
        """
        if self._native_results:
            return self._native_acpr(side)
        side_key = side.strip().lower()
        commands = {
            "upper": ("CALC:LIM:ACP:UPP:ACPower?", "CALC:LIM:ACPower:UPP?"),
            "lower": ("CALC:LIM:ACP:LOW:ACPower?", "CALC:LIM:ACPower:LOW?"),
            "both": ("CALC:LIM:ACP:ACPower?", "CALC:LIM:ACPower?"),
        }
        if side_key not in commands:
            raise ValueError(f"unsupported ACPR side: {side}")
        for command in commands[side_key]:
            value = self._try_query_float(command)
            if value is not None:
                return value
        raise EquipmentCapabilityError(
            f"speca model `{self._model}` has no supported ACPR CALC query",
        )

    def measure_obw_hz(
        self,
        start_hz: float,
        stop_hz: float,
        *,
        threshold_db: float = 3.0,
        smoothing_order: int = 0,
        trace: int = 1,
        trace_path: str | Path | None = None,
    ) -> float:
        """Occupied bandwidth in hertz.

        Named families return the instrument's OBW result or refuse. The ``generic`` profile falls
        back to host ``measure_bw`` (a threshold width, not an occupied bandwidth).
        """
        if self._native_results:
            return self._native_result(self._obw_query, "measure_obw_hz")
        for command in ("CALC:OBW:BWID?", "CALC:OBW:OBW?", "CALC:OBW:WIDTH?"):
            value = self._try_query_float(command)
            if value is not None and value > 0:
                return value
        return self.measure_bw(
            start_hz,
            stop_hz,
            threshold_db=threshold_db,
            smoothing_order=smoothing_order,
            trace=trace,
            trace_path=trace_path,
        )

    def _fetch_trace(
        self,
        trace: int,
        *,
        include_frequency: bool = True,
    ) -> tuple[list[float], list[float]]:
        if self._max_trace is not None and (
            isinstance(trace, bool) or not isinstance(trace, int) or not 1 <= trace <= self._max_trace
        ):
            raise ValueError(f"{self._model} trace number must be 1..{self._max_trace}")
        if self._units_query is not None:
            self._scpi.require_setting(self._units_query, "DBM")
        settings = (self._format_setting,) if self._format_setting is not None else ()
        with self._scpi.temporary_settings(*settings):
            center = self._scpi.query_float(self._center_query)
            span = self._scpi.query_float(self._span_query)
            raw = self._scpi.query(self._trace_command(trace))
            points = int(self._scpi.query_float(self._points_query)) if self._points_query else None
        if self._strict_trace:
            return self._checked_trace(raw, center, span, points, include_frequency)
        amplitudes = parse_trace_amplitudes(raw)
        if include_frequency:
            frequencies = frequency_axis(center, span, len(amplitudes))
        else:
            frequencies = list(range(len(amplitudes)))
        return frequencies, amplitudes

    def _trace_command(self, trace: int) -> str:
        return self._trace_query.format(trace=trace)

    def _checked_trace(
        self, raw: str, center: float, span: float, points: int | None, include_frequency: bool,
    ) -> tuple[list[float], list[float]]:
        try:
            if any(not part.strip() for part in raw.split(",")):
                raise ValueError("empty sample")
            values = parse_trace_amplitudes(raw)
        except ValueError as exc:
            raise EquipmentResponseError(f"malformed {self._model} ASCII trace") from exc
        if len(values) < 2 or any(not math.isfinite(v) or abs(v) >= 9e37 for v in values):
            raise EquipmentResponseError(f"empty or invalid {self._model} trace")
        if points is not None and len(values) != points:
            raise EquipmentResponseError(f"{self._model} trace length differs from the configured sweep points")
        if not math.isfinite(center) or not math.isfinite(span) or span < 0:
            raise EquipmentResponseError(f"invalid {self._model} frequency axis")
        if include_frequency and span == 0:
            raise EquipmentResponseError("zero-span data cannot be exported as frequency CSV")
        axis = frequency_axis(center, span, len(values)) if include_frequency else [float(i) for i in range(len(values))]
        return axis, values

    def save_trace_data(
        self,
        path: str,
        *,
        trace: int = 1,
        include_frequency: bool = True,
        save_plot: bool = False,
        plot_path: str | None = None,
        key: str = "",
        calibration: str | None = None,
    ) -> Path:
        frequencies, amplitudes = self._fetch_trace(trace, include_frequency=include_frequency)
        if calibration is not None:
            from colosseum_equipment import calibration as path_cal

            if not include_frequency:
                raise path_cal.CalibrationError(
                    "save_trace_data with calibration= requires include_frequency=True",
                )
            amplitudes = path_cal.correct_trace_amplitudes(
                frequencies,
                amplitudes,
                key=calibration,
            )
        center = (frequencies[0] + frequencies[-1]) / 2.0 if frequencies else 0.0
        span = frequencies[-1] - frequencies[0] if len(frequencies) > 1 else 0.0
        artifact_path = resolve_artifact_path(path)
        write_trace_csv(
            artifact_path,
            amplitudes,
            center_hz=center if include_frequency else None,
            span_hz=span if include_frequency else None,
            include_frequency=include_frequency,
        )
        self._last_trace_path = artifact_path
        self._last_trace_number = trace

        if save_plot or plot_path is not None:
            png_path = resolve_artifact_path(plot_path or str(Path(path).with_suffix(".png")))
            write_trace_plot(artifact_path, png_path)

        evidence_key = key or f"speca_trace_{trace}"
        record_artifact(
            domain="equipment",
            command="save_trace_data",
            key=evidence_key,
            path=artifact_path,
            value={
                "trace": trace,
                "center_hz": center if include_frequency else None,
                "span_hz": span if include_frequency else None,
                "points": len(amplitudes),
                "sweep_id": self._sweep_id,
            },
        )
        return artifact_path

    def _cached_trace_path(self, trace: int) -> Path | None:
        """Last saved CSV, only for the same trace; ``arm_sweep`` discards it."""
        return self._last_trace_path if self._last_trace_number == trace else None

    def _bandwidth_edges(
        self,
        start_hz: float,
        stop_hz: float,
        *,
        threshold_db: float | None = None,
        smoothing_order: int = 0,
        trace: int = 1,
        trace_path: str | Path | None = None,
        method: BandwidthMethod | None = None,
        occupied_power_pct: float | None = None,
        ref_pwr_meas_method: RefPowerMethod = "max",
        plot_kind: str = "",
        key: str = "",
    ) -> tuple[float, float]:
        path = Path(trace_path) if trace_path is not None else self._cached_trace_path(trace)
        if path is not None:
            frequencies, amplitudes = read_trace_csv(path)
        else:
            frequencies, amplitudes = self._fetch_trace(trace, include_frequency=True)
        left, right = bandwidth_edges_hz(
            frequencies,
            amplitudes,
            start_hz=start_hz,
            stop_hz=stop_hz,
            threshold_db=threshold_db,
            smoothing_order=smoothing_order,
            method=method,
            occupied_power_pct=occupied_power_pct,
            ref_pwr_meas_method=ref_pwr_meas_method,
        )
        if plot_kind:
            token = uuid4().hex
            png_path = resolve_artifact_path(f"plots/speca_{plot_kind}_{token}.png")
            center = (left + right) / 2
            _write_trace_plot(
                frequencies, amplitudes, png_path,
                center_hz=center if plot_kind == "center_frequency" else None,
                edges_hz=(left, right) if plot_kind == "bandwidth" else None,
            )
            record_artifact(
                domain="equipment", command=f"speca_{plot_kind}_plot", key=f"{key}_plot_{token}", path=png_path,
                value={"source_key": key, "method": method or "threshold", "left_hz": left, "right_hz": right,
                       "ref_pwr_meas_method": ref_pwr_meas_method if method is None else None,
                       "threshold_db": (3.0 if threshold_db is None else threshold_db) if method is None else None,
                       "occupied_power_pct": (99.0 if occupied_power_pct is None else occupied_power_pct)
                       if method == "occupied_power" else None,
                       "value": center if plot_kind == "center_frequency" else right - left},
            )
        return left, right

    def measure_bw(
        self, start_hz: float, stop_hz: float, *, threshold_db: float | None = None,
        smoothing_order: int = 0, trace: int = 1, trace_path: str | Path | None = None,
        method: BandwidthMethod | None = None, occupied_power_pct: float | None = None,
        save_plot: bool = False, key: str = "",
        ref_pwr_meas_method: RefPowerMethod = "max",
    ) -> float:
        left, right = self._bandwidth_edges(
            start_hz, stop_hz, threshold_db=threshold_db, smoothing_order=smoothing_order,
            trace=trace, trace_path=trace_path,
            method=method, occupied_power_pct=occupied_power_pct,
            ref_pwr_meas_method=ref_pwr_meas_method,
            plot_kind="bandwidth" if save_plot else "", key=key,
        )
        return max(0.0, right - left)

    def measure_center_frequency_hz(
        self, start_hz: float, stop_hz: float, *, threshold_db: float | None = None,
        smoothing_order: int = 0, trace: int = 1, trace_path: str | Path | None = None,
        method: BandwidthMethod | None = None, occupied_power_pct: float | None = None,
        save_plot: bool = False, key: str = "",
        ref_pwr_meas_method: RefPowerMethod = "max",
    ) -> float:
        left, right = self._bandwidth_edges(
            start_hz, stop_hz, threshold_db=threshold_db, smoothing_order=smoothing_order,
            trace=trace, trace_path=trace_path,
            method=method, occupied_power_pct=occupied_power_pct,
            ref_pwr_meas_method=ref_pwr_meas_method,
            plot_kind="center_frequency" if save_plot else "", key=key,
        )
        return (left + right) / 2.0

    def measure_trace_power_at_frequency(
        self,
        frequency_hz: float,
        *,
        trace_path: str | Path | None = None,
    ) -> tuple[float, float]:
        path = Path(trace_path) if trace_path is not None else self._last_trace_path
        if path is None:
            raise ValueError("no trace CSV; call save_trace_data first or pass trace_path=")
        return read_trace_power_at_frequency(path, frequency_hz)

    def preset(self) -> None:
        self._scpi.write("*RST")
        self._scpi.wait_opc()

    def set_reference_level(self, level_dbm: float) -> None:
        self._scpi.write(f"DISP:WIND:TRAC:Y:SCAL:RLEV {level_dbm}")

    def set_vbw(self, vbw: float) -> None:
        self._scpi.write(f"BAND:VID {vbw}")

    def set_sweep_time(self, seconds: float) -> None:
        self._scpi.write(f"SWE:TIME {seconds}")

    def set_detector(self, detector: str) -> None:
        self._scpi.write(f"DET {detector}")

    def set_trace_mode(self, trace: int, mode: str) -> None:
        if self._trace_modes is not None:
            if self._max_trace is not None and (
                isinstance(trace, bool) or not isinstance(trace, int) or not 1 <= trace <= self._max_trace
            ):
                raise ValueError(f"{self._model} trace number must be 1..{self._max_trace}")
            token = _TRACE_MODE_ALIASES.get(mode.strip().upper(), mode.strip().upper())
            if token not in self._trace_modes:
                raise ValueError(f"{self._model} trace mode must be one of {sorted(self._trace_modes)}")
            mode = token
        self._scpi.write(f"{self._trace_mode_command.format(trace=trace)} {mode}")

    def set_continuous_sweep(self, enabled: bool) -> None:
        self._scpi.write(f"INIT:CONT {1 if enabled else 0}")

    def arm_sweep(self) -> None:
        """Arm a single sweep without blocking for completion."""
        self._sweep_id = f"{time.monotonic():.6f}"
        self._last_trace_path = None
        self._scpi.write("INIT:CONT OFF")
        self._scpi.write("INIT:IMM")

    def wait_complete(self, *, timeout_s: float = 60.0) -> None:
        """Block on one ``*OPC?`` for up to ``timeout_s``; a timed-out query is never retried."""
        self._scpi.wait_opc_within(timeout_s, label=f"speca model `{self._model}` sweep")

    def abort(self) -> None:
        self._scpi.write(":ABOR")

    def single_sweep(self) -> None:
        """Arm a single sweep and wait for completion (OPC)."""
        self.arm_sweep()
        self._scpi.wait_opc()

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        payload = self._scpi.read_binary_block("HCOP:SDUM:DATA?")
        artifact_path = resolve_artifact_path(path)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(payload)
        evidence_key = key or f"speca_screenshot_{self._sweep_id or 'last'}"
        record_artifact(
            domain="equipment",
            command="save_screenshot",
            key=evidence_key,
            path=artifact_path,
            value={"bytes": len(payload), "sweep_id": self._sweep_id},
        )
        return artifact_path
