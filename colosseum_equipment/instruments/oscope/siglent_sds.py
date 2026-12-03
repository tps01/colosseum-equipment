"""Siglent SDS2000X Plus, SDS5000X, SDS6000A, SDS7000A and SDS800X HD (modern SDS dialect).

Manuals: SDS Series Programming Guide EN11D and the EN11G editions for SDS7000A and SDS800X HD.
Channels are ``CHAN<n>:SWIT|SCAL|OFFS|COUP|PROB VAL,<ratio>|IMP ONEM|FIFT|BWL FULL|20M``. Run, stop
and single are ``TRIG:RUN``, ``TRIG:STOP`` and ``TRIG:MODE SING``; a single acquisition is complete
when ``TRIG:STAT?`` reads ``Stop``. Measurements select the simple-measurement source and read
``MEAS:SIMP:VAL?``. Waveforms are the 346-byte ``WAV:PRE?`` descriptor plus ``WAV:DATA?`` signed codes:

* ``volts = code / code_per_div * (vgain * probe) - voffset * probe``
* ``time = delay - tdiv * 10 / 2 + index * interval``

``tdiv`` is read with ``TIM:SCAL?`` because the descriptor's timebase index is model specific, and
the descriptor vertical scale is cross-checked against ``CHAN<n>:SCAL?``. Record length writes
(the legal tokens differ by model and channel mode), high resolution (``ERES`` needs a bit count) and
averaging counts other than the documented ones are refused. The screen image is ``PRIN? BMP|PNG``.
"""

from __future__ import annotations

import math
import re
import struct
from pathlib import Path
from typing import Any

from colosseum_equipment._paths import resolve_artifact_path
from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.oscope._family import analog_source
from colosseum_equipment.instruments.oscope.generic import GenericOscope

_DESCRIPTOR_BYTES = 346
_HORIZONTAL_DIVISIONS = 10
#: Descriptor fields: name, struct format, byte offset (little endian, after the ``#9`` header).
_DESCRIPTOR_FIELDS = (
    ("length", "<i", 36), ("count", "<i", 116), ("first", "<i", 132), ("step", "<i", 136),
    ("comm_type", "<h", 32), ("comm_order", "<h", 34), ("gain", "<f", 156), ("offset", "<f", 160),
    ("code_per_div", "<f", 164), ("adc_bits", "<h", 172), ("interval", "<f", 176), ("delay", "<d", 180),
    ("probe", "<f", 328),
)
_AVERAGES = (4, 16, 32, 64, 128, 256, 512, 1024)
_EDGE_SOURCES = {"EX", "EX5", "LINE"}
_MULTIPLIERS = {"": 1, "K": 1_000, "M": 1_000_000, "G": 1_000_000_000}


def _agrees(value: float, expected: float) -> bool:
    return math.isclose(value, expected, rel_tol=1e-3, abs_tol=1e-12)


class SiglentSds(GenericOscope):
    """Modern SDS dialect; catalog classes only register slugs."""

    _evidence_gate = True
    _measure_names = {
        "vpp": "PKPK", "vmax": "MAX", "vmin": "MIN", "vrms": "RMS",
        "freq": "FREQ", "per": "PER", "rise": "RISE", "fall": "FALL",
    }

    # --- Channel -----------------------------------------------------------

    def set_channel_display(self, channel: int, enabled: bool) -> None:
        self._scpi.write(f"CHAN{self._require_channel(channel)}:SWIT {'ON' if enabled else 'OFF'}")

    def get_channel_display(self, channel: int) -> bool:
        return self._on_off(f"CHAN{self._require_channel(channel)}:SWIT?")

    def set_channel_probe_attenuation(self, channel: int, attenuation: float) -> None:
        ch = self._require_channel(channel)
        if not math.isfinite(attenuation) or not 1e-6 <= attenuation <= 1e6:
            raise ValueError("probe attenuation must be between 1e-6 and 1e6")
        self._scpi.write(f"CHAN{ch}:PROB VAL,{attenuation:g}")

    def set_channel_bandwidth_limit(self, channel: int, enabled: bool) -> None:
        self._scpi.write(f"CHAN{self._require_channel(channel)}:BWL {'20M' if enabled else 'FULL'}")

    def get_channel_bandwidth_limit(self, channel: int) -> bool:
        ch = self._require_channel(channel)
        token = self._scpi._setting_value(f"CHAN{ch}:BWL?").strip().upper()
        if token not in {"FULL", "20M", "200M"}:
            raise EquipmentResponseError(f"CHAN{ch}:BWL? returned {token!r}; expected FULL, 20M or 200M")
        return token != "FULL"

    def get_channel_impedance(self, channel: int) -> float:
        ch = self._require_channel(channel)
        token = self._scpi._setting_value(f"CHAN{ch}:IMP?").strip().upper()
        if token.startswith("ONEM"):
            return 1e6
        if token.startswith("FIFT"):
            return 50.0
        raise EquipmentResponseError(f"CHAN{ch}:IMP? returned an unrecognized impedance {token!r}")

    # --- Timebase and memory -----------------------------------------------

    def set_timebase_position_s(self, position_s: float) -> None:
        if not math.isfinite(position_s):
            raise ValueError("timebase delay must be finite")
        self._scpi.write(f"TIM:DEL {position_s:g}")

    def get_record_length(self) -> int:
        """``ACQ:MDEP?`` answers a token such as ``125M`` or ``1.25k``."""
        reply = self._scpi._setting_value("ACQ:MDEP?").strip().upper()
        match = re.fullmatch(r"([0-9.]+)([KMG]?)", reply)
        if match is None:
            raise EquipmentResponseError(f"ACQ:MDEP? returned {reply!r}, not a point count")
        return round(float(match.group(1)) * _MULTIPLIERS[match.group(2)])

    # --- Trigger -----------------------------------------------------------

    def set_trigger_mode(self, mode: str) -> None:
        key = mode.strip().lower()
        if key == "stop":
            self.stop()
            return
        token = {"auto": "AUTO", "normal": "NORM", "single": "SING"}.get(key)
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger mode `{mode}`")
        self._scpi.write(f"TRIG:MODE {token}")

    def set_trigger_source(self, source: str) -> None:
        key = source.strip().upper()
        if key in _EDGE_SOURCES:
            token = key
        else:
            token = f"C{analog_source(source, self._channel_count, self._model, ('CHAN', 'CH', 'C'))}"
        self._scpi.write("TRIG:TYPE EDGE")
        self._scpi.write(f"TRIG:EDGE:SOUR {token}")

    def set_trigger_level_v(self, level_v: float) -> None:
        if not math.isfinite(level_v):
            raise ValueError("trigger level must be finite")
        self._scpi.write("TRIG:TYPE EDGE")
        self._scpi.write(f"TRIG:EDGE:LEV {level_v:g}")

    def set_trigger_slope(self, slope: str) -> None:
        token = {"rising": "RIS", "pos": "RIS", "falling": "FALL", "neg": "FALL"}.get(slope.strip().lower())
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger slope `{slope}`")
        self._scpi.write("TRIG:TYPE EDGE")
        self._scpi.write(f"TRIG:EDGE:SLOP {token}")

    def set_trigger_holdoff_s(self, holdoff_s: float) -> None:
        if not math.isfinite(holdoff_s) or holdoff_s <= 0:
            raise ValueError("trigger holdoff must be positive")
        self._scpi.write("TRIG:TYPE EDGE")
        self._scpi.write("TRIG:EDGE:HOLD TIME")
        self._scpi.write(f"TRIG:EDGE:HLDT {holdoff_s:g}")

    def force_trigger(self) -> None:
        self._scpi.write("TRIG:MODE FTRIG")

    # --- Acquisition -------------------------------------------------------

    def set_acquire_mode(self, mode: str) -> None:
        token = {"sample": "NORM", "peak": "PEAK"}.get(mode.strip().lower())
        if token is None:
            unsupported(self._model, "set_acquire_mode", detail=f"{mode!r}: averaging has a count, ERES a bit count")
        self._scpi.write(f"ACQ:TYPE {token}")

    def set_acquire_averages(self, count: int) -> None:
        if isinstance(count, bool) or count not in _AVERAGES:
            raise ValueError(f"average count must be one of {_AVERAGES}")
        self._scpi.write(f"ACQ:TYPE AVER,{count}")

    def run(self) -> None:
        self._start_capture("TRIG:RUN", single=False)

    def stop(self) -> None:
        self._invalidate_capture()
        self._scpi.write("TRIG:STOP")

    def arm_single(self) -> None:
        self._start_capture("TRIG:MODE SING", single=True)

    def wait_complete(self, *, timeout_s: float) -> None:
        """Poll ``TRIG:STAT?`` for ``Stop`` after a driver-armed single acquisition."""
        self._wait_for_stop(timeout_s)

    # --- Measurements ------------------------------------------------------

    def _measure(self, key: str, channel: int) -> float:
        ch = self._require_channel(channel)
        self._require_completed()
        name = self._measure_names[key]
        with self._scpi.temporary_settings(("MEAS:MODE", "SIMP"), ("MEAS:SIMP:SOUR", f"C{ch}")):
            self._scpi.write(f"MEAS:SIMP:ITEM {name},ON")
            reply = self._scpi._setting_value(f"MEAS:SIMP:VAL? {name}")
        return self._number(reply, f"{key} measurement on channel {ch}")

    # --- Waveform ----------------------------------------------------------

    def _descriptor(self) -> dict[str, Any]:
        raw = self._scpi.read_binary_block("WAV:PRE?")
        if len(raw) < _DESCRIPTOR_BYTES or not raw.startswith(b"WAVEDESC"):
            raise EquipmentResponseError(f"WAV:PRE? is not a {_DESCRIPTOR_BYTES}-byte WAVEDESC descriptor")
        desc = {name: struct.unpack_from(fmt, raw, offset)[0] for name, fmt, offset in _DESCRIPTOR_FIELDS}
        floats = (desc[k] for k in ("gain", "offset", "code_per_div", "interval", "delay", "probe"))
        valid = (
            desc["length"] == _DESCRIPTOR_BYTES and desc["count"] >= 1 and (desc["first"], desc["step"]) == (0, 1)
            and desc["comm_order"] in (0, 1) and 1 <= desc["adc_bits"] <= 16 and all(math.isfinite(v) for v in floats)
            and min(desc["gain"], desc["code_per_div"], desc["interval"], desc["probe"]) > 0
        )
        if not valid:
            raise EquipmentResponseError(f"invalid WAVEDESC descriptor: {desc}")
        return desc

    def _read_codes(self, desc: dict[str, Any]) -> list[int]:
        """Read the whole record in ``WAV:MAXP?`` pieces; every piece must be exactly as long as asked."""
        width = 2 if desc["adc_bits"] > 8 else 1
        maxp = int(self._number(self._scpi._setting_value("WAV:MAXP?"), "WAV:MAXP?"))
        if maxp < 1:
            raise EquipmentResponseError("WAV:MAXP? reported no transferable points")
        count = desc["count"]
        data = bytearray()
        with self._scpi.temporary_settings(
            ("WAV:WIDT", "WORD" if width == 2 else "BYTE"), ("WAV:POIN", str(min(maxp, count))),
        ):
            for start in range(0, count, maxp):
                piece = min(maxp, count - start)
                self._scpi.write(f"WAV:STAR {start}")
                self._scpi.write(f"WAV:POIN {piece}")
                block = self._scpi.read_binary_block("WAV:DATA?")
                if len(block) != piece * width:
                    raise EquipmentResponseError(
                        f"WAV:DATA? returned {len(block)} bytes for {piece} points of {width} byte(s)",
                    )
                data += block
        order = ">" if desc["comm_order"] else "<"
        codes = struct.unpack(f"{order}{count}{'h' if width == 2 else 'b'}", bytes(data))
        limit = 1 << (desc["adc_bits"] - 1)
        if any(not -limit <= code < limit for code in codes):
            raise EquipmentResponseError(f"codes exceed the {desc['adc_bits']}-bit ADC range; encoding is not as documented")
        return list(codes)

    def _read_waveform_points(self, channel: int) -> tuple[list[float], dict[str, Any]]:
        ch = self._require_channel(channel)
        with self._scpi.temporary_settings(("WAV:SOUR", f"C{ch}"), ("WAV:STAR", "0"), ("WAV:INT", "1")):
            desc = self._descriptor()
            codes = self._read_codes(desc)
        vdiv = desc["gain"] * desc["probe"]
        shown = self.get_channel_scale_v(ch)
        if not _agrees(vdiv, shown):
            raise EquipmentResponseError(f"descriptor scale {vdiv:g} V/div disagrees with CHAN{ch}:SCAL? {shown:g}")
        tdiv = self._number(self._scpi._setting_value("TIM:SCAL?"), "TIM:SCAL?")
        offset = desc["offset"] * desc["probe"]
        volts = [code / desc["code_per_div"] * vdiv - offset for code in codes]
        return volts, {
            "channel": ch,
            "points": len(codes),
            "points_expected": desc["count"],
            "xinc_s": desc["interval"],
            "xorigin_s": desc["delay"] - tdiv * _HORIZONTAL_DIVISIONS / 2,
            "capture_id": self._capture_id,
            "vertical_units": "V",
            "encoding": f"int{8 * (2 if desc['adc_bits'] > 8 else 1)} WAV:DATA?",
        }

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        """``PRIN? BMP|PNG`` answers the bare image; the extension selects and verifies the format."""
        artifact_path = resolve_artifact_path(path)
        signature = self._image_signature(artifact_path)
        kind = "BMP" if signature == b"BM" else "PNG"
        return self._write_image(artifact_path, self._read_image_stream(f"PRIN? {kind}", signature), key)
