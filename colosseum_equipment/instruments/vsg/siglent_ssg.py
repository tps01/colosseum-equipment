"""Siglent SSG3000X, SSG5000X and SSG6000A RF signal generators.

Guides: the SSG3000X, SSG5000X and SSG6000A programming guides and Siglent's note on
sending IQ files to vector generators. The dialect is ``FREQ``/``POW:AMPL`` with ``*OPC?``
completion. ARB playback exists on the vector variants (model name ending ``-V``) of the
SSG5000X and SSG6000A; ``:MEMory:DATA`` downloads raw ``.WDbin`` samples to them.
"""

from __future__ import annotations

import math

from colosseum_equipment.instruments._capabilities import supported_commands, unsupported
from colosseum_equipment.instruments.vsg.native_rf import NATIVE_COMMANDS, NativeSweepVsg
from colosseum_equipment.instruments.vsg.waveform_upload import _waveform_name

_ARB = (
    "set_arb_state",
    "select_waveform",
    "set_arb_sample_clock",
    "set_arb_trigger_source",
    "arm_arb_trigger",
    "upload_waveform",
    "play_iq",
)
_ARB_SEGMENTS = ("delete_waveform", "delete_all_waveforms")
_TRIGGER_SOURCES = {"KEY", "BUS", "EXT"}


class SiglentSsg(NativeSweepVsg):
    """Undecorated Siglent base: ``FREQ``, ``POW:AMPL``, ``*OPC?`` and ``OUTP:MOD``."""

    _level_header = "POW:AMPL"
    _level_unit = "DBM"
    _alc_header = "POW:ALC"
    _modulation_gate = "OUTP:MOD"


class SiglentArbSsg(SiglentSsg):
    """Vector variants (``-V``): ``RAD:ARB`` playback and ``IQ:DUAL`` trigger and segment control.

    ``upload_waveform`` sends ``MMEM:DATA "<name>",#...`` with the interleaved 16-bit I/Q
    samples of a ``.WDbin`` file; the same name is then selected with ``select_waveform``.
    """

    _arb_clock_hz = (0.002, 240e6)
    _volatile_prefix = "WFM:"

    def _require_vector(self, operation: str) -> None:
        fields = self._identity().upper().split(",")
        if len(fields) < 2 or not fields[1].strip().endswith("-V"):
            unsupported(self._model, operation, detail="requires a vector (-V) model")

    def _waveform_ref(self, name: str) -> str:
        return name if "/" in name or ":" in name else f"{self._volatile_prefix}{name}"

    def set_arb_state(self, enabled: bool) -> None:
        self._require_vector("set_arb_state")
        self._scpi.write(f"RAD:ARB:STAT {'ON' if enabled else 'OFF'}")

    def select_waveform(self, remote_name: str) -> None:
        name = _waveform_name(remote_name)
        self._require_vector("select_waveform")
        self._scpi.write(f'RAD:ARB:WAV "{self._waveform_ref(name)}"')

    def set_arb_sample_clock(self, sample_clock_hz: float) -> None:
        low, high = self._arb_clock_hz
        if not math.isfinite(sample_clock_hz) or not low <= sample_clock_hz <= high:
            raise ValueError(f"ARB clock must be between {low:g} Hz and {high:g} Hz")
        self._require_vector("set_arb_sample_clock")
        self._scpi.write(f"RAD:ARB:SCL:RATE {sample_clock_hz:.6f}")

    def set_arb_trigger_source(self, source: str) -> None:
        token = source.strip().upper()
        if token not in _TRIGGER_SOURCES:
            raise ValueError("ARB trigger source must be KEY, BUS or EXT")
        self._require_vector("set_arb_trigger_source")
        self._scpi.write(f"IQ:DUAL:TRIG:SOUR {token}")

    def arm_arb_trigger(self) -> None:
        self._require_vector("arm_arb_trigger")
        self._scpi.write("IQ:DUAL:TRG")

    def upload_waveform(
        self,
        local_path: str,
        remote_name: str,
        *,
        first_last_blanking: bool = False,
        method: str = "auto",
    ) -> None:
        name = _waveform_name(remote_name)
        if not name.upper().endswith(".WDBIN"):
            raise ValueError("Siglent upload sends raw samples; the remote name must end in .WDbin")
        if first_last_blanking:
            unsupported(self._model, "upload_waveform", detail="first_last_blanking is Keysight-specific")
        if method.strip().lower() not in {"auto", "tcpip"}:
            raise ValueError("Siglent waveform upload uses the SCPI data command (method auto or tcpip)")
        self._require_vector("upload_waveform")
        super().upload_waveform(local_path, name, method="tcpip")

    def delete_waveform(self, remote_name: str) -> None:
        name = _waveform_name(remote_name)
        self._require_vector("delete_waveform")
        self._scpi.write(f'IQ:DUAL:SEGM:DEL "{name}"')

    def delete_all_waveforms(self) -> None:
        self._require_vector("delete_all_waveforms")
        self._scpi.write("IQ:DUAL:SEGM:CLE")

    def play_iq(self, filename: str, center_freq_hz: float, amplitude_dbm: float, sample_clock_hz: float) -> None:
        _waveform_name(filename)
        if not all(math.isfinite(v) for v in (center_freq_hz, amplitude_dbm)):
            raise ValueError("playback needs finite frequency and power")
        self.select_waveform(filename)
        self.set_frequency(center_freq_hz)
        self.set_power(amplitude_dbm)
        self.set_arb_sample_clock(sample_clock_hz)
        self.set_arb_state(True)
        # The I/Q modulation master switch must be on for ARB output.
        self._scpi.write("FUNC:DM:STAT ON")


@supported_commands(*NATIVE_COMMANDS, "set_alc", "set_phase")
class SiglentSsg3000xFamily(SiglentSsg):
    """SSG3000X: IQE hardware accepts external I/Q only, so every ARB and upload call refuses."""


@supported_commands(*NATIVE_COMMANDS, "set_alc", "set_phase", *_ARB, *_ARB_SEGMENTS)
class SiglentSsg5000xFamily(SiglentArbSsg):
    """SSG5000X; ARB playback is available on vector variants only (no ``*OPT?`` exists)."""


@supported_commands(*NATIVE_COMMANDS, "set_alc", *_ARB)
class SiglentSsg6000aFamily(SiglentArbSsg):
    """SSG6000A: no carrier-phase setter; ARB on vector (``-V``) variants.

    The guide selects waveforms by file path and documents no segment delete or clear.
    """

    _arb_clock_hz = (0.002, 1.25e9)
    _volatile_prefix = ""
