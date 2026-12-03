from __future__ import annotations

import csv
import math
import re
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

from colosseum_equipment._paths import resolve_artifact_path
from colosseum_equipment.evidence import record_artifact
from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentResponseError,
    EquipmentTimeoutError,
)
from colosseum_equipment.instruments._base import ScpiInstrumentMixin
from colosseum_equipment.instruments.registry import best_effort_commands, instrument_model
from colosseum_equipment.protocols.scpi import SCPIHelper, parse_definite_length_block

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_ACQUIRE_MODES = {
    "sample": "NORM",
    "peak": "PEAK",
    "average": "AVER",
    "hres": "HRES",
}

_IMAGE_SIGNATURES = {".png": b"\x89PNG\r\n\x1a\n", ".bmp": b"BM"}


def _image_end(buffer: bytearray, signature: bytes) -> int | None:
    """Length of the complete image at the start of ``buffer``, or ``None`` while it is still arriving.

    A BMP carries its file size in the header; a PNG ends after the CRC of its ``IEND`` chunk.
    Content without the expected signature is returned whole so the caller reports it.
    """
    if len(buffer) < len(signature):
        return None
    if not buffer.startswith(signature):
        return len(buffer)
    if signature == b"BM":
        size = int.from_bytes(buffer[2:6], "little") if len(buffer) >= 6 else None
        return size if size is not None and len(buffer) >= size else None
    end = buffer.find(b"IEND")
    return end + 8 if end >= 0 and len(buffer) >= end + 8 else None


def _finite_samples(text: str) -> list[float]:
    text = text.strip()
    if re.search(r",\s*,|^,|,$", text):
        raise EquipmentResponseError("waveform has an empty sample field")
    values: list[float] = []
    bad: list[str] = []
    for token in (t for t in re.split(r"[,\s]+", text) if t):
        try:
            value = float(token)
        except ValueError:
            value = math.nan
        if math.isfinite(value):
            values.append(value)
        else:
            bad.append(token)
    if bad:
        raise EquipmentResponseError(f"malformed waveform sample token(s): {bad[:5]!r}")
    return values


def _parse_ascii_waveform(raw: str, *, points_expected: int) -> list[float]:
    """Parse SCPI ASCII waveform payload, including definite-length ``#`` headers.

    For example, ``#2`` + ``11`` + ``1.0,2.0,3.0`` declares eleven payload
    bytes. Validate the framing before interpreting comma-separated samples. Every sample
    must be finite and, when ``points_expected`` is positive, the count must match exactly.
    """
    text = raw.lstrip()
    if text.startswith("#0"):
        # Legacy ASCII-only indefinite framing is delimited by the text reply.
        text = text[2:]
    elif text.startswith("#"):
        try:
            text = parse_definite_length_block(text.encode("ascii")).decode("ascii")
        except UnicodeError as exc:
            raise EquipmentResponseError("waveform block is not ASCII") from exc
    values = _finite_samples(text)
    if points_expected > 0 and len(values) != points_expected:
        # Never accept a truncated block that lost the first sample to header stripping.
        if len(values) < points_expected:
            raise EquipmentResponseError(
                f"waveform truncated: got {len(values)} points, preamble expected {points_expected}",
            )
        raise EquipmentResponseError(
            f"waveform has {len(values)} points, preamble expected {points_expected}",
        )
    return values


@instrument_model("oscope", "generic", extra_optional=("measurement_slot", "channels", "library"))
@best_effort_commands
class GenericOscope(ScpiInstrumentMixin):
    """Generic SCPI oscilloscope (subset; vendor models extend).

    Acquisition contract (best-effort SCPI dialect):
    - ``run`` / ``single_acquire`` arm acquisition
    - ``wait_complete`` blocks on one ``*OPC?`` (families poll their own completion state)
    - ``abort`` / ``stop`` cancel and invalidate the pending capture
    - ``measure_*`` / ``save_*`` read the last completed capture (do not re-arm); named
      profiles (``_evidence_gate``) require a driver-armed single capture that completed and was
      not stopped since
    """

    _model = "generic"
    _evidence_gate = False
    _single_pending = False
    _completed = False
    _measure_template = "MEAS:{name}? CHAN{ch}"
    _measure_names = {
        "vpp": "VPP",
        "vmax": "VMAX",
        "vmin": "VMIN",
        "vrms": "VRMS",
        "freq": "FREQ",
        "per": "PER",
        "rise": "RIS",
        "fall": "FALL",
    }
    _screenshot_command = "HCOP:SDUM:DATA?"

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        self._scpi = SCPIHelper(transport)
        self._config = config
        self._model = str(config.get("model", "generic")).lower()
        self._channel_count = int(config.get("channels") or config.get("channel_count") or 4)
        self._capture_id = ""
        self._capture_mono = 0.0

    def _require_channel(self, channel: int) -> int:
        ch = int(channel)
        if ch < 1 or ch > self._channel_count:
            raise EquipmentCapabilityError(
                f"oscope model `{self._model}` does not support channel {ch} (valid 1..{self._channel_count})",
            )
        return ch

    def _mark_capture(self) -> str:
        self._capture_id = uuid.uuid4().hex[:12]
        self._capture_mono = time.monotonic()
        return self._capture_id

    def _start_capture(self, *commands: str, single: bool) -> None:
        """Invalidate the previous capture, send the arming commands, then record the new capture."""
        self._single_pending = self._completed = False
        for command in commands:
            self._scpi.write(command)
        self._mark_capture()
        self._single_pending = single

    def _invalidate_capture(self) -> None:
        self._single_pending = self._completed = False

    def _require_completed(self) -> None:
        if self._evidence_gate and not (self._single_pending and self._completed):
            raise EquipmentCapabilityError(
                f"oscope model `{self._model}` needs a completed single acquisition before fetching results",
            )

    def _on_off(self, query: str) -> bool:
        raw = self._scpi._setting_value(query).strip().strip('"').upper()
        if raw in {"1", "ON"}:
            return True
        if raw in {"0", "OFF"}:
            return False
        raise EquipmentResponseError(f"{query} returned {raw!r}; expected ON/OFF or 1/0")

    @staticmethod
    def _number(reply: str, what: str) -> float:
        """One finite number; echoed headers, error text and the 9e37 no-result sentinel are rejected."""
        try:
            value = float(reply.strip())
        except ValueError as exc:
            raise EquipmentResponseError(f"{what} returned a non-numeric reply: {reply!r}") from exc
        if not math.isfinite(value) or abs(value) >= 9e37:
            raise EquipmentResponseError(f"{what} reported no valid result: {reply!r}")
        return value

    def preset(self) -> None:
        self._invalidate_capture()
        self._scpi.write("*RST")
        self._scpi.wait_opc()

    # --- Channel -----------------------------------------------------------

    def set_channel_display(self, channel: int, enabled: bool) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"CHAN{ch}:DISP {'ON' if enabled else 'OFF'}")

    def get_channel_display(self, channel: int) -> bool:
        ch = self._require_channel(channel)
        return self._on_off(f"CHAN{ch}:DISP?")

    def set_channel_scale_v(self, channel: int, volts_per_div: float) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"CHAN{ch}:SCAL {volts_per_div}")

    def get_channel_scale_v(self, channel: int) -> float:
        ch = self._require_channel(channel)
        return self._scpi.query_float(f"CHAN{ch}:SCAL?")

    def set_channel_offset_v(self, channel: int, offset_v: float) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"CHAN{ch}:OFFS {offset_v}")

    def get_channel_offset_v(self, channel: int) -> float:
        ch = self._require_channel(channel)
        return self._scpi.query_float(f"CHAN{ch}:OFFS?")

    def set_channel_coupling(self, channel: int, coupling: str) -> None:
        ch = self._require_channel(channel)
        mode = coupling.strip().upper()
        if mode not in {"AC", "DC", "GND"}:
            raise EquipmentCapabilityError(f"unsupported coupling `{coupling}`")
        self._scpi.write(f"CHAN{ch}:COUP {mode}")

    def get_channel_coupling(self, channel: int) -> str:
        ch = self._require_channel(channel)
        return self._scpi._setting_value(f"CHAN{ch}:COUP?").strip().upper()

    def set_channel_probe_attenuation(self, channel: int, attenuation: float) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"CHAN{ch}:PROB {attenuation}")

    def get_channel_probe_attenuation(self, channel: int) -> float:
        ch = self._require_channel(channel)
        return self._scpi.query_float(f"CHAN{ch}:PROB?")

    def set_channel_bandwidth_limit(self, channel: int, enabled: bool) -> None:
        ch = self._require_channel(channel)
        self._scpi.write(f"CHAN{ch}:BWL {'ON' if enabled else 'OFF'}")

    def get_channel_bandwidth_limit(self, channel: int) -> bool:
        ch = self._require_channel(channel)
        return self._on_off(f"CHAN{ch}:BWL?")

    def set_channel_impedance(self, channel: int, ohms: float) -> None:
        ch = self._require_channel(channel)
        if abs(ohms - 50.0) < 1e-6:
            self._scpi.write(f"CHAN{ch}:IMP FIFT")
        elif abs(ohms - 1e6) < 1.0:
            self._scpi.write(f"CHAN{ch}:IMP ONEM")
        else:
            raise EquipmentCapabilityError(
                f"oscope model `{self._model}` impedance must be 50 or 1e6 ohm",
            )

    def get_channel_impedance(self, channel: int) -> float:
        ch = self._require_channel(channel)
        raw = self._scpi._setting_value(f"CHAN{ch}:IMP?").strip().strip('"').upper()
        if raw in {"FIFT", "FIFTY"}:
            return 50.0
        if raw in {"ONEM", "OMEG"}:
            return 1e6
        try:
            value = float(raw)
        except ValueError:
            value = math.nan
        if value in (50.0, 1e6):
            return value
        raise EquipmentResponseError(f"CHAN{ch}:IMP? returned an unrecognized impedance {raw!r}")

    # --- Timebase ----------------------------------------------------------

    def set_timebase_scale(self, seconds_per_div: float) -> None:
        self._scpi.write(f"TIM:SCAL {seconds_per_div}")

    def set_timebase_position_s(self, position_s: float) -> None:
        self._scpi.write(f"TIM:OFFS {position_s}")

    def set_record_length(self, points: int) -> None:
        self._scpi.write(f"ACQ:MDEP {int(points)}")

    def get_record_length(self) -> int:
        raw = self._scpi._setting_value("ACQ:MDEP?")
        try:
            return int(float(raw))
        except ValueError as exc:
            raise EquipmentResponseError(f"ACQ:MDEP? returned {raw!r}, not a point count") from exc

    # --- Trigger -----------------------------------------------------------

    def set_trigger_mode(self, mode: str) -> None:
        normalized = mode.strip().lower()
        mapping = {"auto": "AUTO", "normal": "NORM", "single": "SING", "stop": "STOP"}
        if normalized not in mapping:
            raise EquipmentCapabilityError(f"unsupported trigger mode `{mode}`")
        self._scpi.write(f"TRIG:MODE {mapping[normalized]}")

    def set_trigger_source(self, source: str) -> None:
        self._scpi.write(f"TRIG:EDGE:SOUR {source}")

    def set_trigger_level_v(self, level_v: float) -> None:
        self._scpi.write(f"TRIG:EDGE:LEV {level_v}")

    def set_trigger_slope(self, slope: str) -> None:
        normalized = slope.strip().lower()
        mapping = {"rising": "POS", "falling": "NEG", "pos": "POS", "neg": "NEG"}
        if normalized not in mapping:
            raise EquipmentCapabilityError(f"unsupported trigger slope `{slope}`")
        self._scpi.write(f"TRIG:EDGE:SLOP {mapping[normalized]}")

    def set_trigger_holdoff_s(self, holdoff_s: float) -> None:
        self._scpi.write(f"TRIG:HOLD {holdoff_s}")

    def force_trigger(self) -> None:
        self._scpi.write("TRIG:FORC")

    def wait_for_trigger(self, *, timeout_s: float) -> None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            state = self.get_acquire_state().strip().upper()
            if state.startswith(("TD", "TRIG")):
                return
            time.sleep(0.05)
        raise EquipmentTimeoutError(
            f"oscope model `{self._model}` did not trigger within {timeout_s}s",
        )

    # --- Acquisition -------------------------------------------------------

    def set_acquire_mode(self, mode: str) -> None:
        key = mode.strip().lower()
        if key not in _ACQUIRE_MODES:
            raise EquipmentCapabilityError(f"unsupported acquire mode `{mode}`")
        self._scpi.write(f"ACQ:TYPE {_ACQUIRE_MODES[key]}")

    def set_acquire_averages(self, count: int) -> None:
        self._scpi.write(f"ACQ:AVER {int(count)}")

    def run(self) -> None:
        self._start_capture("RUN", single=False)

    def stop(self) -> None:
        self._invalidate_capture()
        self._scpi.write("STOP")

    def arm_single(self) -> None:
        """Arm one acquisition without waiting for an external event."""
        self._start_capture("SING", single=True)

    def single_acquire(self) -> None:
        """Arm a single acquisition and wait for completion (one ``*OPC?``)."""
        self.acquire(timeout_s=float(self._config.get("timeout", 10.0)))

    def abort(self) -> None:
        self.stop()

    def get_acquire_state(self) -> str:
        return self._scpi._setting_value("TRIG:STAT?").strip()

    def wait_complete(self, *, timeout_s: float) -> None:
        """Block on one ``*OPC?``; a stopped state is never accepted as completion."""
        self._scpi.wait_opc_within(timeout_s, label=f"oscope model `{self._model}` acquisition")
        self._completed = self._single_pending

    def acquire(self, *, timeout_s: float = 10.0) -> str:
        """Arm single, wait, return capture id."""
        self.arm_single()
        self.wait_complete(timeout_s=timeout_s)
        return self._capture_id

    def _wait_for_stop(self, timeout_s: float) -> None:
        """Poll ``get_acquire_state`` for a STOP state after a driver-armed single acquisition.

        ``stop`` and ``abort`` clear the pending capture, so an aborted run is never reported complete.
        """
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if not self._single_pending:
                raise EquipmentCapabilityError("arm a single acquisition before waiting")
            if self.get_acquire_state().upper().startswith("STOP"):
                self._completed = True
                return
            time.sleep(0.05)
        raise EquipmentTimeoutError(f"oscope model `{self._model}` acquisition did not complete within {timeout_s}s")

    # --- Measurements (fetch last capture; do not re-arm) ------------------

    def _measure_result(self, reply: str, key: str, channel: int) -> float:
        return self._number(reply, f"{key} measurement on channel {channel}")

    def _measure(self, key: str, channel: int) -> float:
        ch = self._require_channel(channel)
        self._require_completed()
        query = self._measure_template.format(name=self._measure_names[key], ch=ch)
        return self._measure_result(self._scpi._setting_value(query), key, ch)

    def measure_vpp(self, channel: int = 1) -> float:
        return self._measure("vpp", channel)

    def measure_vmax(self, channel: int = 1) -> float:
        return self._measure("vmax", channel)

    def measure_vmin(self, channel: int = 1) -> float:
        return self._measure("vmin", channel)

    def measure_vrms(self, channel: int = 1) -> float:
        return self._measure("vrms", channel)

    def measure_frequency_hz(self, channel: int = 1) -> float:
        return self._measure("freq", channel)

    def measure_period_s(self, channel: int = 1) -> float:
        return self._measure("per", channel)

    def measure_rise_time_s(self, channel: int = 1) -> float:
        return self._measure("rise", channel)

    def measure_fall_time_s(self, channel: int = 1) -> float:
        return self._measure("fall", channel)

    # --- Waveform / screenshot ---------------------------------------------

    def _read_waveform_points(self, channel: int) -> tuple[list[float], dict[str, Any]]:
        """Read ASCII samples. ``WAV:FORM ASC`` replies are already engineering values."""
        ch = self._require_channel(channel)
        with self._scpi.temporary_settings(("WAV:SOUR", f"CHAN{ch}"), ("WAV:FORM", "ASC"), ("WAV:MODE", "NORM")):
            xinc = self._scpi.query_float("WAV:XINC?")
            xorigin = self._scpi.query_float("WAV:XOR?")
            xref = self._scpi.query_float("WAV:XREF?")
            points_expected = int(float(self._scpi._setting_value("WAV:POIN?")))
            raw = self._scpi._setting_value("WAV:DATA?")
        if points_expected < 1:
            raise EquipmentResponseError("waveform preamble reports no points")
        if not all(math.isfinite(v) for v in (xinc, xorigin, xref)) or xinc <= 0:
            raise EquipmentResponseError("invalid waveform time axis")
        values = _parse_ascii_waveform(raw, points_expected=points_expected)
        meta = {
            "channel": ch,
            "points": len(values),
            "points_expected": points_expected,
            "xinc_s": xinc,
            "xorigin_s": xorigin,
            "xref": xref,
            "vertical_units": "V",
            "encoding": "ascii",
            "capture_id": self._capture_id,
        }
        return values, meta

    def save_waveform(self, *, channel: int, path: str, key: str = "") -> Path:
        self._require_completed()
        volts, meta = self._read_waveform_points(channel)
        artifact_path = resolve_artifact_path(path)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        xinc = float(meta["xinc_s"])
        xorigin = float(meta["xorigin_s"])
        xref = float(meta.get("xref", 0.0))
        with artifact_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["time_s", "voltage_v"])
            for index, voltage in enumerate(volts):
                writer.writerow([xorigin + (index - xref) * xinc, voltage])
        evidence_key = key or f"oscope_wave_ch{channel}_{self._capture_id or 'last'}"
        record_artifact(
            domain="equipment",
            command="save_waveform",
            key=evidence_key,
            path=artifact_path,
            value=meta,
        )
        return artifact_path

    @staticmethod
    def _image_signature(path: Path) -> bytes:
        signature = _IMAGE_SIGNATURES.get(path.suffix.lower())
        if signature is None:
            raise ValueError("screenshot path must end in .png or .bmp so the image can be verified")
        return signature

    def _read_image_stream(self, command: str, signature: bytes) -> bytes:
        """Send ``command`` and read the raw image stream it answers with (no length prefix)."""
        read_raw = getattr(self._scpi._transport, "read_raw", None)
        if not callable(read_raw):
            raise EquipmentResponseError("Transport does not support binary reads")
        self._scpi.write(command)
        buffer = bytearray(read_raw())
        while (end := _image_end(buffer, signature)) is None:
            chunk = read_raw()
            if not chunk:
                raise EquipmentResponseError(f"truncated reply to {command}")
            buffer.extend(chunk)
        return bytes(buffer[:end])

    def _write_image(self, path: Path, payload: bytes, key: str) -> Path:
        """Save a verified screen image: the payload must carry the signature of its extension."""
        if not payload.startswith(self._image_signature(path)):
            raise EquipmentResponseError(
                f"screenshot reply ({len(payload)} bytes) is not a {path.suffix.lower()[1:].upper()} image",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        record_artifact(
            domain="equipment",
            command="save_screenshot",
            key=key or f"oscope_screenshot_{self._capture_id or 'last'}",
            path=path,
            value={"capture_id": self._capture_id, "bytes": len(payload)},
        )
        return path

    def save_screenshot(self, path: str, *, key: str = "") -> Path:
        artifact_path = resolve_artifact_path(path)
        self._image_signature(artifact_path)
        payload = self._scpi.read_binary_block(self._screenshot_command)
        return self._write_image(artifact_path, payload, key)
