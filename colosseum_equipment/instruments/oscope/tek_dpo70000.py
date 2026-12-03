"""Tektronix DSA71254 (DPO/DSA70000 family), programmer manuals 077-0010-xx.

The 077-0010 guides share the MDO verbs used here (``SELect:CH<n>``, ``CH<n>:SCAle``,
``ACQuire:STOPAfter SEQuence``, ``ACQuire:STATE RUN``, ``DATa``, ``WFMOutpre`` and ``CURVe?``). The
horizontal scale is only sent in ``HORizontal:MODe MANual``, and envelope (fast acquisition) waveform
replies are refused. Everything the guides are not pinned for here is refused before any I/O.
"""

from __future__ import annotations

from colosseum_equipment.exceptions import EquipmentCapabilityError
from colosseum_equipment.instruments.oscope._family import ALL_COMMANDS, analog_source, family_model
from colosseum_equipment.instruments.oscope.tek_mdo4000 import TekMdo4000Oscope

_SUPPORTED = (
    "set_channel_display", "get_channel_display", "set_channel_scale_v", "get_channel_scale_v",
    "set_channel_offset_v", "get_channel_offset_v", "set_timebase_scale", "set_trigger_source",
    "set_trigger_slope", "arm_single", "wait_complete", "stop", "abort", "get_acquire_state",
    "single_acquire", "acquire", "save_waveform",
)


@family_model("tektronix-dsa71254", refused=tuple(name for name in ALL_COMMANDS if name not in _SUPPORTED))
class TekDpo70000Oscope(TekMdo4000Oscope):
    """DSA71254 / DSA71254B / DSA71254C: GPIB or TekVISA, four analog channels."""

    def set_timebase_scale(self, seconds_per_div: float) -> None:
        self._scpi.require_setting("HORizontal:MODe?", "MANual")
        super().set_timebase_scale(seconds_per_div)

    def set_trigger_source(self, source: str) -> None:
        channel = analog_source(source, self._channel_count, self._model, ("CH", "C"))
        self._scpi.write(f"TRIGger:A:EDGE:SOUrce CH{channel}")

    def _require_point_format(self) -> None:
        point_format = self._scpi._setting_value("WFMOutpre:PT_Fmt?").strip().strip('"').upper()
        if point_format != "Y":
            raise EquipmentCapabilityError(f"WFMOutpre:PT_Fmt? is {point_format!r}; only Y waveforms are exported")
