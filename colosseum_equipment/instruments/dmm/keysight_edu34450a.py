from __future__ import annotations

from colosseum_equipment.instruments.dmm.generic import GenericDMM
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model


@instrument_model("dmm", "keysight-edu34450a")
@_confirmed_generic_commands(
    "measure_voltage_dc",
    "measure_voltage",
    "measure_current_dc",
    "measure_current",
    "measure_resistance",
)
class KeysightEDU34450A(GenericDMM):
    """Reference driver for Keysight EDU34450A (Keysight EDU34450A Programming Guide)."""
