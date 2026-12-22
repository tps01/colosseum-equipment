"""Keysight / HP 34401A measure commands.

Command strings from PyMeasure ``hp.hp34401A``.
"""

from __future__ import annotations

from colosseum_equipment.instruments.dmm.generic import GenericDMM
from colosseum_equipment.instruments.registry import _confirmed_generic_commands


@_confirmed_generic_commands(
    "get_function",
    "fetch",
    "measure_voltage",
    "measure_voltage_dc",
    "measure_current",
    "measure_current_dc",
    "measure_resistance",
)
class Keysight34401A(GenericDMM):
    """34401A overrides; the catalog class keeps the registered slug."""
