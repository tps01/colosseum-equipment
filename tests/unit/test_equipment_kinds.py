from __future__ import annotations

from pathlib import Path

import pytest
from colosseum_equipment.instruments.factory import build_instrument

from tests.support.stubs import RfStubTransport


def test_generic_rfswitch_set_switch_writes_route_scpi() -> None:
    transport = RfStubTransport()
    instrument = build_instrument("rfswitch", 1, {"model": "generic"}, transport)
    instrument.set_switch("A", 1)
    instrument.set_switch("B", 0)
    assert transport.written == ["ROUT:CLOS (@A)", "ROUT:OPEN (@B)"]


def test_generic_oscope_save_screenshot(unit_runtime_context) -> None:
    _ = unit_runtime_context
    transport = RfStubTransport({"__raw__": b"#18\x89PNG\r\n\x1a\n"})
    instrument = build_instrument("oscope", 1, {"model": "generic"}, transport)
    instrument.save_screenshot("captures/scope.png")
    matches = list(Path(unit_runtime_context.output_dir).rglob("scope.png"))
    assert matches
    assert matches[0].read_bytes() == b"\x89PNG\r\n\x1a\n"
    assert "HCOP:SDUM:DATA?" in transport.written


def test_generic_oscope_screenshot_rejects_a_non_image_reply(unit_runtime_context) -> None:
    from colosseum_equipment.exceptions import EquipmentResponseError

    _ = unit_runtime_context
    transport = RfStubTransport({"__raw__": b"-113,\"Undefined header\""})
    instrument = build_instrument("oscope", 1, {"model": "generic"}, transport)
    with pytest.raises(EquipmentResponseError, match="not a PNG"):
        instrument.save_screenshot("captures/bad.png")
    with pytest.raises(ValueError, match="png or .bmp"):
        instrument.save_screenshot("captures/bad.jpg")
    assert not list(Path(unit_runtime_context.output_dir).rglob("bad.png"))
