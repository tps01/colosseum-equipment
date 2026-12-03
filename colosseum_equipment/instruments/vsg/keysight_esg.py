from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from colosseum_equipment.instruments._capabilities import unsupported
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model
from colosseum_equipment.instruments.vsg.keysight_swept import KeysightSweepBase
from colosseum_equipment.protocols.scpi import wait_opc

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

# Dual ARB options of the E4438C (ESG Option 001/601 or 002/602).
_ARB_OPTIONS = frozenset({"001", "601", "002", "602"})


@instrument_model("vsg", "keysight-esg")
@_confirmed_generic_commands(
    "preset",
    "wait_complete",
    "measure_output_state",
    "set_pulse_period",
    "set_pulse_width",
    "pulse_source",
    "measure_frequency",
)
class KeysightESGVSG(KeysightSweepBase):
    """Keysight / Agilent E4428C and E4438C ESG signal generators.

    The Dual ARB methods need an E4438C with option 001/601 or 002/602, checked through
    ``*OPT?`` before any ARB write.
    """

    _dwell_min_s = 0.001
    _dwell_max_s = 60.0
    _dwell_whole_ms = True
    _linear_spacing = False
    _max_list_points = 1601

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._model = "keysight-esg"
        self._idn = self._identity()
        self._is_vector = "E4438C" in self._idn.upper()

    def _require_vector(self, operation: str) -> None:
        if not self._is_vector:
            unsupported(self._model, operation, detail="requires E4438C vector arb")

    def _require_arb(self, operation: str) -> None:
        self._require_vector(operation)
        self._require_option(operation, _ARB_OPTIONS)

    def set_ref_source(self, source: str) -> None:
        """``EXT`` enables automatic external-reference detection; ``INT`` selects internal."""
        token = {"INTERNAL": "INT", "EXTERNAL": "EXT"}.get(source.strip().upper(), source.strip().upper())
        if token not in {"INT", "EXT"}:
            raise ValueError("reference source must be INT or EXT")
        if "UNJ" in self._installed_options():
            unsupported(self._model, "set_ref_source", detail="automatic reference selection excludes option UNJ")
        self._scpi.write(f"ROSC:SOUR:AUTO {'ON' if token == 'EXT' else 'OFF'}")

    def get_ref_locked(self) -> bool:
        unsupported(self._model, "get_ref_locked", detail="no reference-lock query is documented")

    def set_arb_marker_enable(self, marker: int, enabled: bool) -> None:
        unsupported(self._model, "set_arb_marker_enable", detail="markers are edited per waveform segment")

    def set_arb_marker_position(self, marker: int, sample_index: int) -> None:
        unsupported(self._model, "set_arb_marker_position", detail="markers are edited per waveform segment")

    def set_arb_sample_clock(self, sample_clock_hz: float) -> None:
        if not math.isfinite(sample_clock_hz) or sample_clock_hz <= 0:
            raise ValueError("ARB clock must be finite and positive")
        self._require_arb("set_arb_sample_clock")
        self._scpi.write(f"RAD:ARB:SCL:RATE {sample_clock_hz:.6f}")

    def set_arb_trigger_source(self, source: str) -> None:
        token = source.strip().upper()
        if token not in {"BUS", "EXT", "KEY"}:
            raise ValueError("ARB trigger source must be BUS, EXT or KEY")
        self._require_arb("set_arb_trigger_source")
        self._scpi.write(f"RAD:ARB:TRIG:SOUR {token}")

    def arm_arb_trigger(self) -> None:
        self._require_arb("arm_arb_trigger")
        self._scpi.write("*TRG")
    def set_alc(self, enabled: bool) -> None:
        self._scpi.write(f"POW:ALC {1 if enabled else 0}")

    def set_attenuation(self, attenuation_db: float) -> None:
        self._scpi.write(f"POW:ATT {attenuation_db}")

    def set_phase(self, phase_deg: float) -> None:
        self._scpi.write(f"PHASE {phase_deg}")

    def set_output_blanking(self, enabled: bool) -> None:
        self._scpi.write(f"OUTP:BLAN {1 if enabled else 0}")

    def upload_waveform(
        self,
        local_path: str,
        remote_name: str,
        *,
        first_last_blanking: bool = False,
        method: str = "auto",
    ) -> None:
        self._require_arb("upload_waveform")
        super().upload_waveform(local_path, remote_name, first_last_blanking=first_last_blanking, method=method)
    def delete_waveform(self, remote_name: str) -> None:
        self._require_arb("delete_waveform")
        self._scpi.write(f'MMEM:DEL "{remote_name}"')
        wait_opc(self._scpi)

    def delete_all_waveforms(self) -> None:
        self._require_arb("delete_all_waveforms")
        self._scpi.write("MMEM:DEL:WFM1")
        wait_opc(self._scpi)

    def set_multicarrier(self, num_tones: int, spacing_hz: float) -> None:
        self._require_vector("set_multicarrier")
        self._scpi.write(
            f"RAD:DMOD:ARB:SETup:MCARrier:TABLe INIT,CUSTom,{int(num_tones)},{spacing_hz:.6f}",
        )

    def toggle_multitone(self, enabled: bool) -> None:
        self._require_vector("toggle_multitone")
        self._scpi.write(f"RAD:MTONe:ARB:STAT {1 if enabled else 0}")

    def play_iq(
        self,
        filename: str,
        center_freq_hz: float,
        amplitude_dbm: float,
        sample_clock_hz: float,
    ) -> None:
        self._require_arb("play_iq")
        self._scpi.write(f'RAD:ARB:WAV "{filename}"')
        self._scpi.write(f"FREQ:CW {center_freq_hz:.6f}")
        self._scpi.write(f"POW:AMPL {amplitude_dbm:.3f}")
        self._scpi.write(f"RAD:ARB:SCLock:RATE {sample_clock_hz:.6f}")
        self._scpi.write("RAD:ARB:STAT 1")
        self._scpi.write("OUTP:MOD ON")

    def set_pulsegen_output(self, enabled: bool) -> None:
        self._scpi.write(f"PULM:STAT {1 if enabled else 0}")

    def set_pulsemod_output(self, enabled: bool) -> None:
        self._scpi.write(f"PULM:STAT {1 if enabled else 0}")

    def select_waveform(self, remote_name: str) -> None:
        self._require_arb("select_waveform")
        self._scpi.write(f'RAD:ARB:WAV "{remote_name}"')

    def set_arb_state(self, enabled: bool) -> None:
        self._require_arb("set_arb_state")
        self._scpi.write(f"RAD:ARB:STAT {1 if enabled else 0}")

    def set_output(self, enabled: bool) -> None:
        self._scpi.write(f"OUTP:STAT {1 if enabled else 0}")

    def set_modulation(self, enabled: bool, modulation_type: str = "none") -> None:
        if self._is_vector:
            kind = modulation_type.lower()
            # "am" stays accepted: vector boxes have always mapped that call to DM:STAT.
            if kind not in {"none", "off", "dm", "digital", "am"}:
                unsupported(
                    self._model,
                    "set_modulation",
                    detail=(
                        f"modulation type {modulation_type!r} is not programmed; vector path only toggles DM:STAT"
                    ),
                )
            self._scpi.write(f"DM:STAT {1 if enabled else 0}")
            return
        # Analog ESG: AM/FM/PM + OUTP:MOD (E4400-90622). DMODE is not AM/FM select.
        mod = modulation_type.strip().upper()
        if not enabled or mod in ("", "NONE", "OFF"):
            self._scpi.write("AM:STAT OFF")
            self._scpi.write("FM:STAT OFF")
            self._scpi.write("PM:STAT OFF")
            self._scpi.write("OUTP:MOD OFF")
            return
        if mod == "AM":
            self._scpi.write("AM:STAT ON")
        elif mod == "FM":
            self._scpi.write("FM:STAT ON")
        elif mod in ("PM", "PHAS", "PHASE"):
            self._scpi.write("PM:STAT ON")
        else:
            raise ValueError(f"unsupported analog modulation type: {modulation_type}")
        self._scpi.write("OUTP:MOD ON")
