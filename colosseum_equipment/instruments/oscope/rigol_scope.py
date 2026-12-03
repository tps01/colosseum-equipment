"""Rigol DS1000Z/MSO1000Z, DHO800/900/1000, DS2000A, DS4000, MSO5000, MSO8000 and DS70000.

Manuals: the per-series programming guides listed in the audit. ``TRIG:MODE`` selects the trigger
*type* and ``TRIG:SWE`` the sweep, so edge setters select EDGE first. Measurements use
``MEAS:ITEM?``. ``WAV:FORM ASC`` samples are already engineering values and are never rescaled.
Screen capture (``DISP:DATA?``) takes model-specific format arguments and is refused.
Averaging, impedance, bandwidth and ``HRES`` are limited to what each guide documents.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentResponseError,
)
from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.oscope._family import analog_source
from colosseum_equipment.instruments.oscope.generic import GenericOscope, _parse_ascii_waveform
if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport


class RigolScope(GenericOscope):
    """Attribute-driven Rigol family; catalog classes set only the attributes."""

    _evidence_gate = True
    _measure_template = "MEAS:ITEM? {name},CHAN{ch}"
    _measure_names = {**GenericOscope._measure_names, "rise": "RTIM", "fall": "FTIM"}
    _fixed_channels: int | None = None
    #: ``None``: fixed 1 MOhm input. A dict maps ohms to the documented token; empty means refused.
    _impedance: dict[float, str] | None = None
    #: Token that enables the 20 MHz limit; ``None`` refuses the bandwidth limit.
    _bandwidth_token: str | None = None
    _hres = False

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        fixed = self._fixed_channels
        if fixed is not None:
            requested = config.get("channels") or config.get("channel_count")
            if requested is not None and int(requested) != fixed:
                raise EquipmentCapabilityError(f"{config.get('model')} has {fixed} analog channels")
            config = {**config, "channels": fixed}
        super().__init__(transport, config)

    def _checked(self, command: str) -> None:
        self._scpi.checked_write(command, label=f"oscope model `{self._model}`")

    # --- Channel -----------------------------------------------------------

    def set_channel_probe_attenuation(self, channel: int, attenuation: float) -> None:
        ch = self._require_channel(channel)
        if not math.isfinite(attenuation) or attenuation <= 0:
            raise ValueError("probe attenuation must be positive")
        self._checked(f"CHAN{ch}:PROB {attenuation:g}")

    def set_channel_bandwidth_limit(self, channel: int, enabled: bool) -> None:
        ch = self._require_channel(channel)
        if self._bandwidth_token is None:
            unsupported(self._model, "set_channel_bandwidth_limit", detail="no documented 20M limit token")
        self._scpi.write(f"CHAN{ch}:BWL {self._bandwidth_token if enabled else 'OFF'}")

    def get_channel_bandwidth_limit(self, channel: int) -> bool:
        ch = self._require_channel(channel)
        if self._bandwidth_token is None:
            unsupported(self._model, "get_channel_bandwidth_limit", detail="no documented 20M limit token")
        raw = self._scpi._setting_value(f"CHAN{ch}:BWL?").strip().upper()
        if raw == "OFF":
            return False
        if raw == self._bandwidth_token:
            return True
        raise EquipmentResponseError(f"CHAN{ch}:BWL? returned {raw!r}; expected OFF or {self._bandwidth_token}")

    def set_channel_impedance(self, channel: int, ohms: float) -> None:
        ch = self._require_channel(channel)
        if self._impedance is None:
            if abs(ohms - 1e6) >= 1.0:
                unsupported(self._model, "set_channel_impedance", detail="the input is fixed at 1 MOhm")
            return
        token = next((tok for value, tok in self._impedance.items() if abs(ohms - value) < 1e-6 * max(value, 1)), None)
        if token is None:
            unsupported(self._model, "set_channel_impedance", detail=f"{ohms:g} ohm is not documented")
        self._scpi.write(f"CHAN{ch}:IMP {token}")

    def get_channel_impedance(self, channel: int) -> float:
        ch = self._require_channel(channel)
        if self._impedance is None:
            return 1e6
        if not self._impedance:
            unsupported(self._model, "get_channel_impedance", detail="no documented impedance query")
        raw = self._scpi._setting_value(f"CHAN{ch}:IMP?").strip().upper()
        for value, token in self._impedance.items():
            if raw == token:
                return value
        raise EquipmentResponseError(f"CHAN{ch}:IMP? returned an unrecognized impedance {raw!r}")

    # --- Timebase ----------------------------------------------------------

    def set_timebase_scale(self, seconds_per_div: float) -> None:
        self._scpi.write(f":TIM:MAIN:SCAL {seconds_per_div:g}")

    def set_timebase_position_s(self, position_s: float) -> None:
        self._scpi.write(f":TIM:MAIN:OFFS {position_s:g}")

    def set_record_length(self, points: int) -> None:
        if isinstance(points, bool) or int(points) < 1:
            raise ValueError("record length must be a positive point count")
        self._checked(f"ACQ:MDEP {int(points)}")

    # --- Trigger -----------------------------------------------------------

    def set_trigger_mode(self, mode: str) -> None:
        key = mode.strip().lower()
        if key == "stop":
            self.stop()
            return
        token = {"auto": "AUTO", "normal": "NORM", "single": "SING"}.get(key)
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger mode `{mode}`")
        self._scpi.write(f"TRIG:SWE {token}")

    def set_trigger_source(self, source: str) -> None:
        ch = analog_source(source, self._channel_count, self._model, ("CHAN", "CH", "C"))
        self._scpi.write("TRIG:MODE EDGE")
        self._scpi.write(f"TRIG:EDGE:SOUR CHAN{ch}")

    def set_trigger_level_v(self, level_v: float) -> None:
        if not math.isfinite(level_v):
            raise ValueError("trigger level must be finite")
        self._scpi.write("TRIG:MODE EDGE")
        self._scpi.write(f"TRIG:EDGE:LEV {level_v}")

    def set_trigger_slope(self, slope: str) -> None:
        token = {"rising": "POS", "pos": "POS", "falling": "NEG", "neg": "NEG"}.get(slope.strip().lower())
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger slope `{slope}`")
        self._scpi.write("TRIG:MODE EDGE")
        self._scpi.write(f"TRIG:EDGE:SLOP {token}")

    def force_trigger(self) -> None:
        self._scpi.write("TFOR")

    # --- Acquisition -------------------------------------------------------

    def set_acquire_mode(self, mode: str) -> None:
        if mode.strip().lower() == "hres" and not self._hres:
            unsupported(self._model, "set_acquire_mode", detail="HRES is not documented for this family")
        super().set_acquire_mode(mode)

    def set_acquire_averages(self, count: int) -> None:
        if isinstance(count, bool) or int(count) != count or not 2 <= count <= 65536 or count & (count - 1):
            raise ValueError("average count must be a power of two from 2 to 65536")
        self._checked(f"ACQ:AVER {int(count)}")

    def arm_single(self) -> None:
        self._start_capture("STOP", "SING", single=True)
        sweep = self._scpi._setting_value("TRIG:SWE?").strip().upper()
        if not sweep.startswith("SING"):
            self._invalidate_capture()
            raise EquipmentResponseError(f"TRIG:SWE? returned {sweep!r} after arming a single acquisition")

    def wait_complete(self, *, timeout_s: float) -> None:
        """Poll ``TRIG:STAT?`` for ``STOP`` after a driver-armed single acquisition."""
        self._wait_for_stop(timeout_s)

    # --- Waveform ----------------------------------------------------------

    def _read_waveform_points(self, channel: int) -> tuple[list[float], dict[str, Any]]:
        ch = self._require_channel(channel)
        with self._scpi.temporary_settings(
            ("WAV:SOUR", f"CHAN{ch}"), ("WAV:MODE", "NORM"), ("WAV:FORM", "ASC"),
        ):
            raw = self._scpi._setting_value("WAV:PRE?")
            fields = raw.split(",")
            try:
                if len(fields) != 10 or (int(fields[0]), int(fields[1])) != (2, 0):
                    raise ValueError("expected an ASCII normal-mode preamble")
                count = int(fields[2])
                interval, origin, reference = map(float, fields[4:7])
            except ValueError as exc:
                raise EquipmentResponseError(f"invalid {self._model} waveform preamble: {raw!r}") from exc
            start = origin - reference * interval
            if count < 1 or not math.isfinite(interval) or interval <= 0 or not math.isfinite(start):
                raise EquipmentResponseError(f"invalid {self._model} waveform point count or time axis")
            volts = _parse_ascii_waveform(self._scpi._setting_value("WAV:DATA?"), points_expected=count)
            if len(volts) != count:
                raise EquipmentResponseError(f"invalid {self._model} waveform samples or point count")
        return volts, {
            "channel": ch,
            "points": count,
            "points_expected": count,
            "xinc_s": interval,
            "xorigin_s": start,
            "capture_id": self._capture_id,
            "vertical_units": "V",
            "encoding": "ascii",
        }


class RigolDs1000z(RigolScope):
    """DS1000Z/MSO1000Z: fixed 1 MOhm input, ``20M`` limit, ``HRES`` available."""

    _fixed_channels = 4
    _bandwidth_token = "20M"
    _hres = True


class RigolDho800(RigolScope):
    """DHO800/DHO900: fixed 1 MOhm input, ``20M`` limit, no ``HRES``."""

    _bandwidth_token = "20M"


class RigolDho1000(RigolScope):
    """DHO1000: ``OMEG`` (1 MOhm) only, ``20M`` limit, ``HRES`` available."""

    _fixed_channels = 4
    _impedance = {1e6: "OMEG"}
    _bandwidth_token = "20M"
    _hres = True


class RigolDs2000aScope(RigolScope):
    """DS2000A/MSO2000A: ``OMEG`` or ``FIFT`` input termination, ``HRES`` available."""

    _impedance = {1e6: "OMEG", 50.0: "FIFT"}
    _hres = True


class RigolDs4000Scope(RigolScope):
    """DS4000/MSO4000 (not DS4000E): ``OMEG`` or ``FIFT`` input termination."""

    _impedance = {1e6: "OMEG", 50.0: "FIFT"}


class RigolMso5000Scope(RigolScope):
    """MSO5000: fixed 1 MOhm analog input."""


class RigolMso8000Scope(RigolScope):
    """MSO8000: ``OMEG`` or ``FIFT`` input termination."""

    _impedance = {1e6: "OMEG", 50.0: "FIFT"}


class RigolDs70000Scope(RigolScope):
    """DS70000: no documented impedance or bandwidth token is used; both are refused."""

    _impedance: dict[float, str] | None = {}
