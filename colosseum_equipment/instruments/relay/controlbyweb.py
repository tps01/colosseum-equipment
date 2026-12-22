"""ControlByWeb WebRelay and X-410 HTTP relay control.

Classic single WebRelay uses ``relayState`` / ``<relaystate>``. Original
WebRelay-Quad uses ``relayNState`` / ``<relayNstate>``. 400-series modules use
``relayN`` in ``state.xml`` or ``state.json``. ``pulseTime`` / ``pulseTimeN``
apply only to the pulse on the same GET and are not stored.
"""

from __future__ import annotations

import json
import re
from typing import Any

from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments.registry import instrument_model
from colosseum_equipment.instruments.relay.generic import GenericRelay
from colosseum_equipment.transports.base import Transport

_FORBIDDEN_XML = re.compile(r"<!DOCTYPE|<!ENTITY", re.IGNORECASE)
_XML_RELAY_TAG = re.compile(r"<relay(?:(\d+)state|state|(\d+))\b", re.IGNORECASE)
_JSON_RELAY_KEY = re.compile(r"relay(\d+)$", re.IGNORECASE)

_DIALECT_CLASSIC = "classic"
_DIALECT_QUAD = "quad"
_DIALECT_NUMBERED = "numbered"


class ControlByWebRelay(GenericRelay):
    """Shared ControlByWeb GET helpers; subclasses set ``_state_path``."""

    _state_path = "state.xml"

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._relay_count_configured = "relay_count" in config
        self._dialect: str | None = None
        self._channels: tuple[int, ...] | None = None

    def _path(self, query: str = "") -> str:
        if query:
            return f"{self._state_path}?{query}"
        return self._state_path

    def set_relay(self, channel: int, enabled: bool) -> None:
        value = 1 if enabled else 0
        self._transport.write(self._path(self._relay_arg(int(channel), value)))

    def set_all(self, bitmask: int) -> None:
        parts = [
            self._relay_arg(channel, 1 if (int(bitmask) >> (channel - 1)) & 1 else 0)
            for channel in self._active_channels()
        ]
        self._transport.write(self._path("&".join(parts)))

    def pulse_relay(self, channel: int, duration_s: float | None = None) -> None:
        n = int(channel)
        pulse = self._relay_arg(n, 2)
        if duration_s is None:
            self._transport.write(self._path(pulse))
            return
        width = self._pulse_time_arg(n, duration_s)
        query = f"{width}&{pulse}" if self._ensure_dialect() == _DIALECT_NUMBERED else f"{pulse}&{width}"
        self._transport.write(self._path(query))

    def set_pulse_width_s(self, channel: int, width_s: float) -> None:
        _ = channel, width_s
        raise EquipmentCapabilityError(
            "ControlByWeb pulseTime is not stored; pass duration_s to pulse_relay",
        )

    def measure_relay(self, channel: int) -> bool:
        body = self._read_state()
        return self._parse_relay_state(body, int(channel))

    def measure_all(self) -> int:
        body = self._read_state()
        bitmask = 0
        for channel in self._active_channels():
            if self._parse_relay_state(body, channel):
                bitmask |= 1 << (channel - 1)
        return bitmask

    def _read_state(self) -> str:
        body = self._transport.query(self._path())
        self._discover(body)
        return body

    def _ensure_dialect(self) -> str:
        if self._dialect is None:
            self._read_state()
        if self._dialect is None:
            raise EquipmentResponseError("relay dialect was not identified")
        return self._dialect

    def _active_channels(self) -> tuple[int, ...]:
        self._ensure_dialect()
        if self._relay_count_configured:
            return tuple(range(1, self._relay_count + 1))
        if not self._channels:
            raise EquipmentResponseError("no relay channels found in device state")
        return self._channels

    def _relay_arg(self, channel: int, value: int) -> str:
        dialect = self._ensure_dialect()
        if dialect == _DIALECT_CLASSIC:
            if channel != 1:
                raise EquipmentResponseError("classic WebRelay supports only channel 1")
            return f"relayState={value}"
        if dialect == _DIALECT_QUAD:
            return f"relay{channel}State={value}"
        return f"relay{channel}={value}"

    def _pulse_time_arg(self, channel: int, duration_s: float) -> str:
        if self._ensure_dialect() == _DIALECT_CLASSIC:
            return f"pulseTime={duration_s:g}"
        return f"pulseTime{channel}={duration_s:g}"

    def _discover(self, body: str) -> None:
        raise NotImplementedError

    def _parse_relay_state(self, body: str, channel: int) -> bool:
        raise NotImplementedError


@instrument_model("relay", "controlbyweb-webrelay", extra_optional=("relay_count",))
class ControlByWebWebRelay(ControlByWebRelay):
    """Classic WebRelay, original WebRelay-Quad, or numbered ``state.xml``."""

    _state_path = "state.xml"

    def _discover(self, body: str) -> None:
        dialect, channels = _xml_relay_layout(body)
        self._dialect = dialect
        self._channels = channels

    def _parse_relay_state(self, body: str, channel: int) -> bool:
        dialect = self._dialect or _xml_relay_layout(body)[0]
        if dialect == _DIALECT_CLASSIC:
            text = _xml_element_text(body, "relaystate")
        elif dialect == _DIALECT_QUAD:
            text = _xml_element_text(body, f"relay{int(channel)}state")
        else:
            text = _xml_element_text(body, f"relay{int(channel)}")
        return text not in ("0", "0.0", "")


@instrument_model("relay", "controlbyweb-x410", extra_optional=("relay_count",))
class ControlByWebX410(ControlByWebRelay):
    """X-410 / X-400 series via ``state.json``."""

    _state_path = "state.json"

    def _discover(self, body: str) -> None:
        data = _load_state_json(body)
        channels = _json_relay_channels(data)
        if not channels:
            raise EquipmentResponseError("no relay channels found in state.json")
        self._dialect = _DIALECT_NUMBERED
        self._channels = channels

    def _parse_relay_state(self, body: str, channel: int) -> bool:
        data = _load_state_json(body)
        key = f"relay{channel}"
        if key not in data:
            raise EquipmentResponseError(f"{key} missing from state.json")
        value = data[key]
        if isinstance(value, bool):
            return value
        try:
            return int(value) != 0
        except (TypeError, ValueError) as exc:
            raise EquipmentResponseError(f"unexpected {key} value: {value!r}") from exc


def _load_state_json(body: str) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise EquipmentResponseError(f"invalid X-410 JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise EquipmentResponseError("state.json is not a JSON object")
    return data


def _json_relay_channels(data: dict[str, Any]) -> tuple[int, ...]:
    channels = []
    for key in data:
        match = _JSON_RELAY_KEY.fullmatch(str(key))
        if match is not None:
            channels.append(int(match.group(1)))
    return tuple(sorted(channels))


def _xml_relay_layout(body: str) -> tuple[str, tuple[int, ...]]:
    _reject_forbidden_xml(body)
    classic = False
    quad: list[int] = []
    numbered: list[int] = []
    for match in _XML_RELAY_TAG.finditer(body):
        if match.group(1) is not None:
            quad.append(int(match.group(1)))
        elif match.group(2) is not None:
            numbered.append(int(match.group(2)))
        else:
            classic = True
    if classic:
        return _DIALECT_CLASSIC, (1,)
    if quad:
        return _DIALECT_QUAD, tuple(sorted(set(quad)))
    if numbered:
        return _DIALECT_NUMBERED, tuple(sorted(set(numbered)))
    raise EquipmentResponseError("no relay tags found in state.xml")


def _xml_element_text(body: str, tag: str) -> str:
    """Read one relay text node without expanding XML entities."""
    _reject_forbidden_xml(body)
    match = re.search(
        rf"<{re.escape(tag)}\b[^>]*>([^<]*)</{re.escape(tag)}>",
        body,
        re.IGNORECASE,
    )
    if match is None:
        raise EquipmentResponseError(f"{tag} missing from state.xml")
    return match.group(1).strip()


def _reject_forbidden_xml(body: str) -> None:
    if _FORBIDDEN_XML.search(body):
        raise EquipmentResponseError("WebRelay XML contains a forbidden declaration")


def classify_relay_probe(json_body: str | None, xml_body: str | None) -> str | None:
    """Return a relay model slug from probe bodies, or ``None``."""
    if json_body:
        try:
            data = json.loads(json_body)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and _json_relay_channels(data):
            return "controlbyweb-x410"
    if xml_body:
        try:
            _xml_relay_layout(xml_body)
        except EquipmentResponseError:
            return None
        return "controlbyweb-webrelay"
    return None
