"""Shared helpers for named oscilloscope families."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeVar

from colosseum_equipment.exceptions import EquipmentCapabilityError
from colosseum_equipment.instruments._capabilities import supported_commands
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model

_ModelT = TypeVar("_ModelT", bound=type)

ALL_COMMANDS = (
    "preset",
    "set_channel_display",
    "get_channel_display",
    "set_channel_scale_v",
    "get_channel_scale_v",
    "set_channel_offset_v",
    "get_channel_offset_v",
    "set_channel_coupling",
    "get_channel_coupling",
    "set_channel_probe_attenuation",
    "get_channel_probe_attenuation",
    "set_channel_bandwidth_limit",
    "get_channel_bandwidth_limit",
    "set_channel_impedance",
    "get_channel_impedance",
    "set_timebase_scale",
    "set_timebase_position_s",
    "set_record_length",
    "get_record_length",
    "set_trigger_mode",
    "set_trigger_source",
    "set_trigger_level_v",
    "set_trigger_slope",
    "set_trigger_holdoff_s",
    "force_trigger",
    "wait_for_trigger",
    "set_acquire_mode",
    "set_acquire_averages",
    "run",
    "stop",
    "arm_single",
    "single_acquire",
    "abort",
    "get_acquire_state",
    "wait_complete",
    "acquire",
    "measure_vpp",
    "measure_vmax",
    "measure_vmin",
    "measure_vrms",
    "measure_frequency_hz",
    "measure_period_s",
    "measure_rise_time_s",
    "measure_fall_time_s",
    "save_waveform",
    "save_screenshot",
)


def family_model(
    slug: str,
    *aliases: str,
    refused: tuple[str, ...] = ("save_screenshot",),
    extra: tuple[str, ...] = (),
) -> Callable[[_ModelT], _ModelT]:
    """Register ``slug`` with every public operation except ``refused``, all quiet.

    Operations outside the allowed set raise ``EquipmentCapabilityError`` before any I/O. The
    allowed ones must be either overridden by the family or have generic bytes that match it.
    ``extra`` names additional public family methods that stay callable.
    """
    allowed = tuple(name for name in ALL_COMMANDS if name not in refused)

    def decorate(cls: _ModelT) -> _ModelT:
        return instrument_model("oscope", slug, *aliases)(
            supported_commands(*allowed, *extra)(_confirmed_generic_commands(*allowed)(cls)),
        )

    return decorate


def analog_source(source: str, channels: int, model: str, prefixes: tuple[str, ...]) -> int:
    """Return the analog channel number named by ``source`` (``CHAN2``, ``C2``, ``2``)."""
    match = re.fullmatch(rf"(?:{'|'.join(prefixes)})?(\d+)", source.strip().upper())
    if match is None or not 1 <= int(match.group(1)) <= channels:
        raise EquipmentCapabilityError(f"oscope model `{model}` trigger source {source!r} is not an analog channel")
    return int(match.group(1))
