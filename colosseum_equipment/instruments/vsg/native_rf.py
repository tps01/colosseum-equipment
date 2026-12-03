"""Shared native sweep, list, pulse and modulation dialect of Rigol DSG and Siglent SSG.

Both vendors use ``FREQ``, ``SWE:STEP:*``, ``SWE:LIST:ADDL``, ``SWE:STAT``,
``PULM:*`` and per-type ``<TYPE>:STAT`` switches. Vendor classes set only
attributes and refuse the operations their guides do not document.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import EquipmentResponseError
from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.vsg.generic import GenericVSG
from colosseum_equipment.protocols.scpi import SCPIHelper, wait_opc

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_MODULATION_TYPES = {"AM": "AM", "FM": "FM", "PM": "PM", "PHASE": "PM", "PHAS": "PM", "PULSE": "PULM", "PULM": "PULM"}


NATIVE_COMMANDS = (
    "set_frequency",
    "measure_frequency",
    "set_power",
    "measure_power_dbm",
    "set_output",
    "measure_output_state",
    "preset",
    "wait_complete",
    "set_pulsemod_output",
    "set_pulsegen_output",
    "set_pulse_period",
    "set_pulse_width",
    "pulse_source",
    "freq_sweep",
    "amplitude_sweep",
    "step_power",
    "configure_list",
    "set_modulation",
)


class NativeSweepVsg(GenericVSG):
    """Undecorated base; concrete catalog classes apply ``supported_commands``."""

    _level_header = "LEV"
    _level_unit = ""
    _level_digits = 3
    _alc_header: str | None = None
    _both_axes_state = "LEV,FREQ"
    _modulation_gate = "MOD:STAT"

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        self._scpi = SCPIHelper(transport)
        self._config = config
        self._model = str(config.get("model", "generic")).lower()
        self._validate_config(config)
        super().__init__(transport, config)

    def _validate_config(self, config: dict[str, Any]) -> None:
        """Construction hook run before any configured setpoint is written."""

    def _h(self, command: str) -> str:
        """Header hook; multi-output families prefix the RF channel here."""
        return command

    def _synchronize(self) -> None:
        wait_opc(self._scpi)

    # --- carrier ---
    def set_frequency(self, frequency: float) -> None:
        if not math.isfinite(frequency) or frequency <= 0:
            raise ValueError("frequency must be finite and positive")
        self._scpi.write(self._h(f"FREQ {frequency:.6f}HZ"))

    def measure_frequency(self) -> float:
        return self._scpi.query_float(self._h("FREQ?"))

    def set_power(self, power_dbm: float) -> None:
        if not math.isfinite(power_dbm):
            raise ValueError("power must be finite")
        self._scpi.write(self._h(f"{self._level_header} {self._level(power_dbm)}"))

    def measure_power_dbm(self) -> float:
        return self._scpi.query_float(self._h(f"{self._level_header}?"))

    def _level(self, level_dbm: float) -> str:
        return f"{level_dbm:.{self._level_digits}f}{self._level_unit}"

    def set_output(self, enabled: bool) -> None:
        self._scpi.write(self._h(f"OUTP:STAT {'ON' if enabled else 'OFF'}"))

    def measure_output_state(self) -> bool:
        return bool(int(float(self._scpi.query(self._h("OUTP:STAT?")))))

    def preset(self) -> None:
        self._scpi.write("*RST")
        self._synchronize()

    def wait_complete(self) -> None:
        self._synchronize()

    def set_alc(self, enabled: bool) -> None:
        if self._alc_header is None:
            unsupported(self._model, "set_alc")
        self._scpi.write(self._h(f"{self._alc_header} {'ON' if enabled else 'OFF'}"))

    def set_phase(self, phase_deg: float) -> None:
        if not math.isfinite(phase_deg):
            raise ValueError("phase must be finite")
        self._scpi.write(self._h(f"PHAS {phase_deg:.3f}"))

    # --- pulse ---
    def set_pulsemod_output(self, enabled: bool) -> None:
        self._scpi.write(self._h(f"PULM:STAT {'ON' if enabled else 'OFF'}"))

    def set_pulsegen_output(self, enabled: bool) -> None:
        self._scpi.write(self._h(f"PULM:OUT:STAT {'ON' if enabled else 'OFF'}"))

    def set_pulse_period(self, period_s: float) -> None:
        if not math.isfinite(period_s) or period_s <= 0:
            raise ValueError("pulse period must be finite and positive")
        self._scpi.write(self._h(f"PULM:PER {period_s:.9f}"))

    def set_pulse_width(self, width_s: float) -> None:
        if not math.isfinite(width_s) or width_s <= 0:
            raise ValueError("pulse width must be finite and positive")
        self._scpi.write(self._h(f"PULM:WIDT {width_s:.9f}"))

    def pulse_source(self, source: str) -> None:
        token = {"PULSE": "INT", "EXT1": "EXT"}.get(source.strip().upper())
        if token is None:
            raise ValueError("pulse source must be PULSE or EXT1")
        self._scpi.write(self._h(f"PULM:SOUR {token}"))

    # --- sweeps ---
    def _step_sweep(self, start: float, stop: float, points: int, dwell_s: float, *, frequency: bool) -> None:
        if not all(math.isfinite(v) for v in (start, stop, dwell_s)) or dwell_s <= 0:
            raise ValueError("sweep values must be finite with a positive dwell")
        if isinstance(points, bool) or not isinstance(points, int) or points < 2:
            raise ValueError("step sweep needs at least 2 points")
        if frequency and min(start, stop) <= 0:
            raise ValueError("sweep frequencies must be positive")
        axis = "FREQ" if frequency else "LEV"
        low, high = min(start, stop), max(start, stop)
        value = (lambda v: f"{v:.6f}HZ") if frequency else self._level
        self._scpi.write(self._h("SWE:TYPE STEP"))
        if frequency:
            self._scpi.write(self._h("SWE:STEP:SPAC LIN"))
        self._scpi.write(self._h(f"SWE:STEP:STAR:{axis} {value(low)}"))
        self._scpi.write(self._h(f"SWE:STEP:STOP:{axis} {value(high)}"))
        self._scpi.write(self._h(f"SWE:DIR {'FWD' if stop >= start else 'REV'}"))
        self._scpi.write(self._h(f"SWE:STEP:POIN {points}"))
        self._scpi.write(self._h(f"SWE:STEP:DWEL {dwell_s:.9f}"))
        self._scpi.write(self._h("SWE:MODE CONT"))
        self._scpi.write(self._h("SWE:SWE:TRIG:TYPE AUTO"))
        self._scpi.write(self._h(f"SWE:STAT {axis}"))

    def freq_sweep(self, start_hz: float, stop_hz: float, points: int, dwell_s: float) -> None:
        self._step_sweep(start_hz, stop_hz, points, dwell_s, frequency=True)

    def amplitude_sweep(self, start_dbm: float, stop_dbm: float, points: int, dwell_s: float) -> None:
        self._step_sweep(start_dbm, stop_dbm, points, dwell_s, frequency=False)

    def step_power(self, start_dbm: float, stop_dbm: float, step_db: float, interval_s: float) -> None:
        if not all(math.isfinite(v) for v in (start_dbm, stop_dbm, step_db, interval_s)) or step_db <= 0:
            raise ValueError("power steps must be finite with a positive step")
        steps = abs(stop_dbm - start_dbm) / step_db
        if not math.isclose(steps, round(steps), abs_tol=1e-9):
            raise ValueError("power span must be a whole number of step_db increments")
        self.amplitude_sweep(start_dbm, stop_dbm, round(steps) + 1, interval_s)

    def _list_points(self) -> int:
        return int(self._scpi.query_float(self._h("SWE:LIST:CPOint?")))

    def _add_list_rows(self, rows: list[str]) -> None:
        for row in rows:
            self._scpi.write(self._h(f"SWE:LIST:ADDL {row}"))

    def configure_list(self, frequencies: list[float], powers: list[float] | None = None) -> None:
        """Load a native list sweep; rows share the config ``list_dwell_s``."""
        dwell = self._config.get("list_dwell_s")
        if isinstance(dwell, bool) or not isinstance(dwell, (int, float)) or not math.isfinite(dwell) or dwell <= 0:
            raise ValueError("configure_list needs a positive list_dwell_s in the equipment config")
        if not frequencies or any(not math.isfinite(v) or v <= 0 for v in frequencies):
            raise ValueError("frequency list must contain finite positive values")
        if powers is not None and (len(powers) != len(frequencies) or any(not math.isfinite(v) for v in powers)):
            raise ValueError("power list must be finite and match frequency list length")
        levels = powers if powers is not None else [self.measure_power_dbm()] * len(frequencies)
        self._scpi.write(self._h("SWE:TYPE LIST"))
        self._scpi.write(self._h("SWE:LIST:INIT:PRES"))
        self._add_list_rows(
            [
                f"{frequency:.6f}HZ,{self._level(level)},{dwell:.9f}s"
                for frequency, level in zip(frequencies, levels, strict=True)
            ],
        )
        # The cleared list keeps a factory row; remove whatever precedes the new rows.
        extra = self._list_points() - len(frequencies)
        if extra < 0:
            raise EquipmentResponseError("sweep list holds fewer rows than were added")
        for _ in range(extra):
            self._scpi.write(self._h("SWE:LIST:DEL 1"))
        self._scpi.write(self._h("SWE:MODE CONT"))
        self._scpi.write(self._h("SWE:SWE:TRIG:TYPE AUTO"))
        self._scpi.write(self._h(f"SWE:STAT {self._both_axes_state}"))

    # --- modulation ---
    def _set_digital_modulation(self, enabled: bool) -> None:
        unsupported(self._model, "set_modulation", detail="digital modulation is not available")

    def set_modulation(self, enabled: bool, modulation_type: str = "none") -> None:
        token = modulation_type.strip().upper()
        if token in {"", "NONE", "OFF"}:
            self._scpi.write(self._h(f"{self._modulation_gate} {'ON' if enabled else 'OFF'}"))
            return
        if token in {"DM", "DIGITAL", "IQ"}:
            self._set_digital_modulation(enabled)
            return
        kind = _MODULATION_TYPES.get(token)
        if kind is None:
            raise ValueError("modulation type must be none, AM, FM, PM, PULSE or DM")
        self._scpi.write(self._h(f"{kind}:STAT {'ON' if enabled else 'OFF'}"))
        if enabled:
            self._scpi.write(self._h(f"{self._modulation_gate} ON"))
