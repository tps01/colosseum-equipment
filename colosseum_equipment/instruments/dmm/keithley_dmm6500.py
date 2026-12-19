"""Keithley DMM6500 measure commands.

Command strings from PyMeasure ``keithleyDMM6500`` (``:SENS:FUNC`` / ``:READ?``).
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
class KeithleyDmm6500Family(GenericDMM):
    """DMM6500 overrides; the catalog class keeps the registered slug."""
