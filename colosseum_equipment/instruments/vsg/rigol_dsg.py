"""Rigol DSG3000, DSG3000B, DSG800 and DSG5000 RF signal generators.

Guides: DSG3000, DSG3000B, DSG800 and DSG5000 Programming Guides. The dialect
is ``FREQ``/``LEV`` with ``OUTP:STAT``. All four guides document ``:SYSTem:PRESet``
and none documents ``*OPC?``. DSG3000 and DSG5000 also document ``*WAI``; the DSG800 and
DSG3000B guides list no ``*RST``, ``*WAI`` or ``*OPT?``. Completion is therefore a
documented query, preceded by ``*WAI`` where the guide lists it. Readbacks return
programmed settings.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np

from colosseum_equipment.exceptions import EquipmentResponseError
from colosseum_equipment.instruments._capabilities import supported_commands, unsupported
from colosseum_equipment.instruments.vsg.iq_load import load_iq_interleaved_i16
from colosseum_equipment.instruments.vsg.native_rf import NATIVE_COMMANDS, NativeSweepVsg
from colosseum_equipment.instruments.vsg.waveform_upload import _waveform_name

_LEVEL_CONTROL = ("set_alc", "set_attenuation")
_IQ_STATE = ("set_arb_state", "set_arb_sample_clock", "set_arb_trigger_source", "arm_arb_trigger")
_IQ_FILES = ("upload_waveform", "delete_waveform")
_TRIGGER_SOURCES = {"AUTO", "KEY", "BUS", "EXT"}
_PAIRS_PER_PACKET = 4000


class RigolDsg(NativeSweepVsg):
    """Undecorated Rigol base: ``FREQ``, ``LEV``, native sweeps, lists and pulse."""

    _level_digits = 2
    _wai = True

    def preset(self) -> None:
        self._scpi.write("SYST:PRES")
        self._synchronize()

    def _synchronize(self) -> None:
        if self._wai:
            self._scpi.write("*WAI")
        self._scpi.query_float(self._h("FREQ?"))


class RigolIqDsg(RigolDsg):
    """Rigol wavetable playback through the ``IQ`` command tree.

    The IQ option is identified by a ``-IQ`` model suffix (``DSG3136B-IQ``, ``DSG800-IQ``).
    Only DSG3000 documents ``*OPT?``, so only that family falls back to an ``IQ`` token
    there. The guides document no wavetable selection command, so ``select_waveform``
    and ``play_iq`` refuse rather than play an unnamed waveform.
    """

    _iq_confirmed = False
    _opt_query = False

    def _require_iq(self, operation: str) -> None:
        if self._iq_confirmed:
            return
        if "-IQ" not in self._identity().upper():
            if not self._opt_query or not any("IQ" in item for item in self._installed_options()):
                unsupported(self._model, operation, detail="requires the IQ option (-IQ model name)")
        self._iq_confirmed = True

    def _set_digital_modulation(self, enabled: bool) -> None:
        self._require_iq("set_modulation")
        self._scpi.write(f"IQ:MOD:STAT {'ON' if enabled else 'OFF'}")

    def set_arb_state(self, enabled: bool) -> None:
        self._require_iq("set_arb_state")
        if enabled:
            self._scpi.write("IQ:MOD INT")
        self._scpi.write(f"IQ:MOD:STAT {'ON' if enabled else 'OFF'}")

    def set_arb_sample_clock(self, sample_clock_hz: float) -> None:
        if not math.isfinite(sample_clock_hz) or sample_clock_hz <= 0:
            raise ValueError("ARB clock must be finite and positive")
        self._require_iq("set_arb_sample_clock")
        self._scpi.write(f"IQ:SAMP {sample_clock_hz:.6f}")

    def set_arb_trigger_source(self, source: str) -> None:
        token = source.strip().upper()
        if token not in _TRIGGER_SOURCES:
            raise ValueError("ARB trigger source must be AUTO, KEY, BUS or EXT")
        self._require_iq("set_arb_trigger_source")
        self._scpi.write(f"IQ:TRIG:MOD {token}")

    def arm_arb_trigger(self) -> None:
        self._require_iq("arm_arb_trigger")
        self._scpi.write("*TRG")

    def delete_waveform(self, remote_name: str) -> None:
        name = _waveform_name(remote_name)
        self._require_iq("delete_waveform")
        self._scpi.write(f"MMEM:DEL {name}")

    def upload_waveform(
        self,
        local_path: str,
        remote_name: str,
        *,
        first_last_blanking: bool = False,
        method: str = "auto",
    ) -> None:
        """Download ASCII I/Q pairs with ``MMEM:DATA:IQ`` in packets (flags 0, 1, 2).

        Flag 2 on the last packet outputs the waveform.
        """
        name = _waveform_name(remote_name)
        if first_last_blanking:
            unsupported(self._model, "upload_waveform", detail="first_last_blanking is Keysight-specific")
        if method.strip().lower() not in {"auto", "tcpip"}:
            raise ValueError("Rigol waveform upload uses the SCPI data command (method auto or tcpip)")
        pairs = np.frombuffer(load_iq_interleaved_i16(local_path), dtype="<i2").reshape(-1, 2).tolist()
        if len(pairs) < 2:
            raise EquipmentResponseError("waveform needs at least two I/Q pairs")
        self._require_iq("upload_waveform")
        size = min(_PAIRS_PER_PACKET, math.ceil(len(pairs) / 2))
        packets = [pairs[start : start + size] for start in range(0, len(pairs), size)]
        for index, packet in enumerate(packets):
            flag = 0 if index == 0 else 2 if index == len(packets) - 1 else 1
            body = "".join(f",{i},{q}" for i, q in packet)
            self._scpi.write(f"MMEM:DATA:IQ {name},{flag},{len(packet)},#9{len(body):09d}{body}")


@supported_commands(*NATIVE_COMMANDS, "set_phase", *_LEVEL_CONTROL, *_IQ_STATE, *_IQ_FILES)
class RigolDsg3000Family(RigolIqDsg):
    """DSG3000: level ALC and attenuation, carrier phase, IQ with wavetable download."""

    _alc_header = "LEV:ALC:MODE"
    _opt_query = True

    def set_attenuation(self, attenuation_db: float) -> None:
        if not math.isfinite(attenuation_db) or not 0 <= attenuation_db <= 125 or attenuation_db % 5:
            raise ValueError("attenuation must be a multiple of 5 dB from 0 to 125")
        self._scpi.write("LEV:ATT:MODE FIX")
        self._scpi.write(f"LEV:ATT {int(attenuation_db)}DB")


@supported_commands(*NATIVE_COMMANDS, *_IQ_STATE, *_IQ_FILES)
class RigolDsg800Family(RigolIqDsg):
    """DSG800 (DSG815, DSG830): no carrier-phase setter; IQ with wavetable download."""

    _wai = False


@supported_commands(*NATIVE_COMMANDS, "set_phase", *_IQ_STATE)
class RigolDsg3000bFamily(RigolIqDsg):
    """DSG3000B: IQ state, clock and trigger; the guide has no wavetable download command."""

    _wai = False


@supported_commands(*NATIVE_COMMANDS, "set_phase")
class RigolDsg5000Family(RigolDsg):
    """DSG5000 multi-output family; config ``rf_channel`` (default 1) selects the RF output.

    Every channel-bearing command carries the ``RF<n>`` prefix; ``RFALL`` is never used.
    The guide's syntax is ``[:SOURce][:RF<n>]:...`` and its application examples and almost
    every command example lead with ``:RF2:``. Its ``ADDList`` example alone reads
    ``:SWEep:RF2:LIST:ADDList``, so the first list row is confirmed with ``SWE:LIST:CPOint?``
    and, if the leading form left the list unchanged, retried in that documented form.
    The guide documents no ALC, attenuation, or IQ playback.
    """

    _rf_channel = 1

    def _validate_config(self, config: dict[str, Any]) -> None:
        channel = config.get("rf_channel", 1)
        if isinstance(channel, bool) or not isinstance(channel, int) or not 1 <= channel <= 8:
            raise ValueError("rf_channel must be an integer from 1 to 8")
        if channel != 1:
            match = re.search(r"DSG5\d{2}(\d)", self._identity().upper())
            if match is None or channel > int(match.group(1)):
                unsupported(self._model, "rf_channel", detail=f"RF{channel} is not an output of this model")
        self._rf_channel = channel

    def _h(self, command: str) -> str:
        return f"RF{self._rf_channel}:{command}"

    def _add_list_rows(self, rows: list[str]) -> None:
        before = self._list_points()
        forms = (self._h, lambda command: command.replace("SWE:", f"SWE:RF{self._rf_channel}:", 1))
        for form in forms:
            self._scpi.write(form(f"SWE:LIST:ADDL {rows[0]}"))
            if self._list_points() == before + 1:
                for row in rows[1:]:
                    self._scpi.write(form(f"SWE:LIST:ADDL {row}"))
                return
        raise EquipmentResponseError("DSG5000 sweep list did not grow after SWE:LIST:ADDL")
