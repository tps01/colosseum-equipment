"""Siglent SDS1000X-E (and Teledyne T3DSO1000/2000) legacy-dialect oscilloscopes.

Manual: Siglent SDS1000X-E programming guide EN02E. Verbs are channel-prefixed (``C1:VDIV``),
timebase and trigger are global (``TDIV``, ``TRIG_MODE``, ``TRIG_SELECT``), measurements are
``C<n>:PAVA? <item>`` and waveforms are ``C<n>:WF? DAT2`` signed 8-bit codes with
``volts = code * vdiv / 25 - ofst`` and ``t = i * tdiv * 14 / n + trdl - tdiv * 7`` (the vendor's
retrieval example). Coupling and termination are one setting, so impedance is refused. Holdoff,
memory depth writes, averaging and high resolution are not documented well enough to send and are
refused. Replies are parsed with or without the echoed header (``CHDR``).
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from colosseum_equipment._paths import resolve_artifact_path
from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentResponseError,
)
from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.oscope._family import analog_source
from colosseum_equipment.instruments.oscope.generic import GenericOscope

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_NUMBER = r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
#: Operations the legacy guide does not pin down well enough to send.
LEGACY_REFUSED = (
    "set_channel_impedance",
    "get_channel_impedance",
    "set_record_length",
    "set_trigger_holdoff_s",
    "set_acquire_averages",
)
_MEASURE_UNITS = {
    "vpp": "V", "vmax": "V", "vmin": "V", "vrms": "V", "freq": "HZ", "per": "S", "rise": "S", "fall": "S",
}


def _seconds_text(seconds: float) -> str:
    """Seconds with the SI unit the legacy timebase commands expect (``2US``, ``-1.5MS``)."""
    sign = "-" if seconds < 0 else ""
    magnitude = abs(seconds)
    for scale, suffix in ((1.0, "S"), (1e-3, "MS"), (1e-6, "US")):
        if magnitude >= scale:
            value = magnitude / scale
            break
    else:
        value, suffix = magnitude * 1e9, "NS"
    text = str(int(value)) if value == int(value) else f"{value:g}"
    return f"{sign}{text}{suffix}"


def _seconds_to_tdiv(seconds_per_div: float) -> str:
    return _seconds_text(seconds_per_div)


class SiglentSds1000xE(GenericOscope):
    """Legacy dialect shared by the SDS1000X-E profiles and the T3DSO1000/2000."""

    _evidence_gate = True
    _measure_template = "C{ch}:PAVA? {name}"
    _measure_names = {
        "vpp": "PKPK", "vmax": "MAX", "vmin": "MIN", "vrms": "RMS",
        "freq": "FREQ", "per": "PER", "rise": "RISE", "fall": "FALL",
    }
    _fixed_channels: int | None = None
    #: Commands that arm one single acquisition.
    _arm_commands: tuple[str, ...] = ("TRIG_MODE SINGLE",)
    #: AC/DC/GND to the legacy ``CPL`` token (1 MOhm AC and DC); ``None`` refuses coupling.
    _coupling_tokens: dict[str, str] | None = {"AC": "A1", "DC": "D1", "GND": "GND"}

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        fixed = self._fixed_channels
        if fixed is not None:
            requested = config.get("channels") or config.get("channel_count")
            if requested is not None and int(requested) != fixed:
                raise EquipmentCapabilityError(f"{config.get('model')} has {fixed} analog channels")
            config = {**config, "channels": fixed}
        super().__init__(transport, config)

    # --- reply parsing -----------------------------------------------------

    @staticmethod
    def _number_with_unit(reply: str, units: tuple[str, ...]) -> float:
        match = re.search(rf"{_NUMBER}\s*([A-Za-z/%']*)\s*$", reply.strip())
        if match is None or match.group(2).upper() not in units:
            raise EquipmentResponseError(f"expected a number in {units}, got {reply!r}")
        value = float(match.group(1))
        if not math.isfinite(value):
            raise EquipmentResponseError(f"non-finite reply {reply!r}")
        return value

    def _query_number(self, query: str, *units: str) -> float:
        return self._number_with_unit(self._scpi.query(query), units)

    def _query_token(self, query: str) -> str:
        reply = self._scpi.query(query).strip()
        if not reply:
            raise EquipmentResponseError(f"{query} returned no value")
        return reply.split()[-1].strip('"')

    # --- Channel -----------------------------------------------------------

    def set_channel_display(self, channel: int, enabled: bool) -> None:
        self._scpi.write(f"C{self._require_channel(channel)}:TRA {'ON' if enabled else 'OFF'}")

    def get_channel_display(self, channel: int) -> bool:
        token = self._query_token(f"C{self._require_channel(channel)}:TRA?").upper()
        if token not in {"ON", "OFF"}:
            raise EquipmentResponseError(f"trace state {token!r} is not ON or OFF")
        return token == "ON"

    def set_channel_scale_v(self, channel: int, volts_per_div: float) -> None:
        if not math.isfinite(volts_per_div) or volts_per_div <= 0:
            raise ValueError("volts per division must be positive")
        self._scpi.write(f"C{self._require_channel(channel)}:VDIV {volts_per_div:g}V")

    def get_channel_scale_v(self, channel: int) -> float:
        return self._query_number(f"C{self._require_channel(channel)}:VDIV?", "V")

    def set_channel_offset_v(self, channel: int, offset_v: float) -> None:
        if not math.isfinite(offset_v):
            raise ValueError("offset must be finite")
        self._scpi.write(f"C{self._require_channel(channel)}:OFST {offset_v:g}V")

    def get_channel_offset_v(self, channel: int) -> float:
        return self._query_number(f"C{self._require_channel(channel)}:OFST?", "V")

    def set_channel_coupling(self, channel: int, coupling: str) -> None:
        ch = self._require_channel(channel)
        tokens = self._coupling_tokens
        if tokens is None:
            unsupported(self._model, "set_channel_coupling", detail="no documented coupling token")
        token = tokens.get(coupling.strip().upper())
        if token is None:
            raise EquipmentCapabilityError(f"unsupported coupling `{coupling}`")
        self._scpi.write(f"C{ch}:CPL {token}")

    def get_channel_coupling(self, channel: int) -> str:
        ch = self._require_channel(channel)
        tokens = self._coupling_tokens
        if tokens is None:
            unsupported(self._model, "get_channel_coupling", detail="no documented coupling token")
        reply = self._query_token(f"C{ch}:CPL?").upper()
        for name, token in tokens.items():
            if reply == token:
                return name
        raise EquipmentResponseError(f"C{ch}:CPL? returned an unrecognized coupling {reply!r}")

    def set_channel_probe_attenuation(self, channel: int, attenuation: float) -> None:
        if not math.isfinite(attenuation) or attenuation <= 0:
            raise ValueError("probe attenuation must be positive")
        self._scpi.write(f"C{self._require_channel(channel)}:ATTN {attenuation:g}")

    def get_channel_probe_attenuation(self, channel: int) -> float:
        return self._query_number(f"C{self._require_channel(channel)}:ATTN?", "")

    def set_channel_bandwidth_limit(self, channel: int, enabled: bool) -> None:
        self._scpi.write(f"BWL C{self._require_channel(channel)},{'ON' if enabled else 'OFF'}")

    def get_channel_bandwidth_limit(self, channel: int) -> bool:
        ch = self._require_channel(channel)
        reply = self._scpi.query("BWL?").upper()
        match = re.search(rf"\bC{ch},(ON|OFF)\b", reply)
        if match is None:
            raise EquipmentResponseError(f"BWL? did not report channel {ch}: {reply!r}")
        return match.group(1) == "ON"

    # --- Timebase ----------------------------------------------------------

    def set_timebase_scale(self, seconds_per_div: float) -> None:
        if not math.isfinite(seconds_per_div) or seconds_per_div <= 0:
            raise ValueError("seconds per division must be positive")
        self._scpi.write(f"TDIV {_seconds_text(seconds_per_div)}")

    def set_timebase_position_s(self, position_s: float) -> None:
        if not math.isfinite(position_s):
            raise ValueError("trigger delay must be finite")
        self._scpi.write(f"TRDL {_seconds_text(position_s)}")

    def get_record_length(self) -> int:
        reply = self._query_token("MSIZ?").upper()
        match = re.fullmatch(r"([0-9.]+)([KM]?)", reply)
        if match is None:
            raise EquipmentResponseError(f"MSIZ? returned {reply!r}, not a point count")
        return round(float(match.group(1)) * {"": 1, "K": 1_000, "M": 1_000_000}[match.group(2)])

    # --- Trigger -----------------------------------------------------------

    def set_trigger_mode(self, mode: str) -> None:
        key = mode.strip().lower()
        if key == "stop":
            self.stop()
            return
        token = {"auto": "AUTO", "normal": "NORM", "single": "SINGLE"}.get(key)
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger mode `{mode}`")
        self._scpi.write(f"TRIG_MODE {token}")

    def _edge_source(self) -> int:
        reply = self._scpi.query("TRIG_SELECT?").upper()
        match = re.search(r"EDGE,SR,C(\d)", reply)
        if match is None:
            raise EquipmentCapabilityError(f"the trigger is not an analog edge trigger: {reply!r}")
        return self._require_channel(int(match.group(1)))

    def set_trigger_source(self, source: str) -> None:
        ch = analog_source(source, self._channel_count, self._model, ("CHAN", "CH", "C"))
        self._scpi.write(f"TRIG_SELECT EDGE,SR,C{ch}")

    def set_trigger_level_v(self, level_v: float) -> None:
        if not math.isfinite(level_v):
            raise ValueError("trigger level must be finite")
        ch = self._edge_source()
        self._scpi.write(f"TRIG_SELECT EDGE,SR,C{ch}")
        self._scpi.write(f"C{ch}:TRLV {level_v:g}V")

    def set_trigger_slope(self, slope: str) -> None:
        token = {"rising": "POS", "pos": "POS", "falling": "NEG", "neg": "NEG"}.get(slope.strip().lower())
        if token is None:
            raise EquipmentCapabilityError(f"unsupported trigger slope `{slope}`")
        ch = self._edge_source()
        self._scpi.write(f"TRIG_SELECT EDGE,SR,C{ch}")
        self._scpi.write(f"C{ch}:TRSL {token}")

    def force_trigger(self) -> None:
        self._scpi.write("FRTR")

    # --- Acquisition -------------------------------------------------------

    def set_acquire_mode(self, mode: str) -> None:
        token = {"sample": "SAMPLING", "peak": "PEAK_DETECT"}.get(mode.strip().lower())
        if token is None:
            unsupported(self._model, "set_acquire_mode", detail=f"{mode!r} is not documented for this dialect")
        self._scpi.write(f"ACQW {token}")

    def run(self) -> None:
        self._start_capture("TRIG_MODE AUTO", single=False)

    def arm_single(self) -> None:
        self._start_capture(*self._arm_commands, single=True)

    def get_acquire_state(self) -> str:
        return self._query_token("SAST?")

    def wait_complete(self, *, timeout_s: float) -> None:
        """Poll ``SAST?`` for ``Stop`` after a driver-armed single acquisition."""
        self._wait_for_stop(timeout_s)

    # --- Measurements ------------------------------------------------------

    def _measure_result(self, reply: str, key: str, channel: int) -> float:
        item = self._measure_names[key]
        match = re.search(rf"(?:^|[\s:,]){item},\s*{_NUMBER}\s*([A-Za-z%]*)\s*$", reply.strip(), re.IGNORECASE)
        if match is None or match.group(2).upper() != _MEASURE_UNITS[key]:
            raise EquipmentResponseError(f"{item} on channel {channel} is unavailable or has the wrong unit: {reply!r}")
        return self._number(match.group(1), f"{item} on channel {channel}")

    # --- Waveform and screenshot --------------------------------------------

    def _read_block(self, command: str) -> bytes:
        """Read ``<header>,#<n><digits><payload>`` for ``command``, continuing until it is complete."""
        read_raw = getattr(self._scpi._transport, "read_raw", None)
        if not callable(read_raw):
            raise EquipmentResponseError("Transport does not support binary block reads")
        self._scpi.write(command)
        buffer = bytearray(read_raw())
        while True:
            start = buffer.find(b"#", 0, 64)
            if start >= 0 and len(buffer) > start + 1 and buffer[start + 1 : start + 2].isdigit():
                width = int(chr(buffer[start + 1]))
                digits = bytes(buffer[start + 2 : start + 2 + width])
                if len(digits) == width and digits.isdigit():
                    begin = start + 2 + width
                    if len(buffer) >= begin + int(digits):
                        return bytes(buffer[begin : begin + int(digits)])
            chunk = read_raw()
            if not chunk:
                raise EquipmentResponseError(f"truncated or malformed reply to {command}")
            buffer.extend(chunk)

    def _read_waveform_points(self, channel: int) -> tuple[list[float], dict[str, Any]]:
        ch = self._require_channel(channel)
        vdiv = self._query_number(f"C{ch}:VDIV?", "V")
        offset = self._query_number(f"C{ch}:OFST?", "V")
        tdiv = self._query_number("TDIV?", "S")
        delay = self._query_number("TRDL?", "S")
        if vdiv <= 0 or tdiv <= 0:
            raise EquipmentResponseError("invalid waveform scale")
        previous = self._scpi.query("WFSU?").strip()
        setup = previous.split(" ", 1)[1].strip() if " " in previous else previous
        self._scpi.write("WFSU SP,0,NP,0,F,0")
        try:
            raw = self._read_block(f"C{ch}:WF? DAT2")
        finally:
            if setup:
                self._scpi.write(f"WFSU {setup}")
        count = len(raw)
        if count < 2:
            raise EquipmentResponseError("waveform reply carries no samples")
        volts = [(code - 256 if code > 127 else code) * vdiv / 25 - offset for code in raw]
        return volts, {
            "channel": ch,
            "points": count,
            "points_expected": count,
            "xinc_s": tdiv * 14 / count,
            "xorigin_s": delay - tdiv * 7,
            "capture_id": self._capture_id,
            "vertical_units": "V",
            "encoding": "int8 DAT2",
        }

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        """``SCDP`` streams a BMP: the file size in its header ends the read. Use a ``.bmp`` path."""
        artifact_path = resolve_artifact_path(path)
        signature = self._image_signature(artifact_path)
        if signature != b"BM":
            raise ValueError("the SCDP screen dump is a bitmap; use a .bmp path")
        return self._write_image(artifact_path, self._read_image_stream("SCDP", b"BM"), key)
