"""MIT-sourced family overrides send the referenced command and stay quiet."""

from __future__ import annotations

import logging

import pytest
from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments.factory import build_instrument
from colosseum_equipment.instruments.registry import reset_best_effort_warnings

from tests.support.stubs import RfStubTransport, StubTransport


def _build(kind: str, model: str, transport: StubTransport | RfStubTransport):
    return build_instrument(kind, 1, {"model": model}, transport)


def test_rigol_dp800_set_voltage_uses_python_ivi_command(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("psu", "rigol-dp832", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_voltage(5.0)
    assert "source:voltage:level 5.000000" in transport.written
    assert "using generic SCPI" not in caplog.text
    sibling = _build("psu", "rigol-dp832a", RfStubTransport())
    assert type(sibling).__bases__[0].__name__ == "RigolDp800"


def test_rigol_dp700_confirmed_commands_are_quiet(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("psu", "rigol-dp711", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_voltage(3.3)
    assert transport.written == ["VOLT 3.300000"]
    assert "using generic SCPI" not in caplog.text


def test_siglent_spd_single_set_voltage(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("psu", "siglent-spd1168x", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_voltage(12.0)
    assert transport.written == ["CH1:VOLT 12"]
    assert "using generic SCPI" not in caplog.text


def test_rigol_dg800_set_frequency(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("asg", "rigol-dg811", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_frequency(1e6)
    assert transport.written == [":SOUR1:FREQ 1000000.000000"]
    assert "using generic SCPI" not in caplog.text


def test_rigol_dho_timebase(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport({"*OPC?": "1"})
    instrument = _build("oscope", "rigol-dho804", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_timebase_scale(1e-6)
    assert transport.written == [":TIM:MAIN:SCAL 1e-06"]
    assert "using generic SCPI" not in caplog.text


def test_siglent_sds1000x_e_measure_vpp(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport({"C1:PAVA? PKPK": "C1:PAVA PKPK,1.25V"})
    instrument = _build("oscope", "siglent-sds1104x-e", transport)
    instrument._single_pending = instrument._completed = True  # a completed driver-armed capture
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        value = instrument.measure_vpp(1)
    assert value == 1.25
    assert "using generic SCPI" not in caplog.text


def test_keithley_dmm6500_measure_voltage(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport({"SENS:FUNC?": "VOLT:DC", "FETC?": "1.234"})
    instrument = _build("dmm", "keithley-dmm6500", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        value = instrument.measure_voltage(1)
    assert value == 1.234
    assert transport.written == []
    assert "using generic SCPI" not in caplog.text


def test_keysight_34401a_measure_voltage(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport({"SENS:FUNC?": "VOLT:DC", "FETC?": "2.5"})
    instrument = _build("dmm", "keysight-34401a", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        value = instrument.measure_voltage(1)
    assert value == 2.5
    assert "using generic SCPI" not in caplog.text


def test_rigol_dsa800_center_frequency(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("speca", "rigol-dsa815", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_center_frequency(1e9)
    assert transport.written == [":SENSe:FREQuency:CENTer 1000000000.0"]
    assert "using generic SCPI" not in caplog.text


def test_rigol_dsg3136b_set_power(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    transport = RfStubTransport()
    instrument = _build("vsg", "rigol-dsg3136b", transport)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        instrument.set_power(-10.0)
    assert transport.written == ["LEV -10.00"]
    assert "using generic SCPI" not in caplog.text


class _Recorder(RfStubTransport):
    def __init__(self, responses: dict[str, object] | None = None) -> None:
        super().__init__(responses)
        self.queried: list[str] = []

    def query(self, data: str) -> str:
        self.queried.append(data)
        return super().query(data)


def _psu(model: str, responses: dict[str, object] | None = None, **config: object):
    transport = _Recorder(responses)
    return build_instrument("psu", 1, {"model": model, **config}, transport), transport


def _refuses(call, transport: _Recorder) -> None:
    written, queried = list(transport.written), list(transport.queried)
    with pytest.raises(EquipmentCapabilityError):
        call()
    assert (transport.written, transport.queried) == (written, queried)


@pytest.mark.parametrize("model", ["rigol-dp932a", "rigol-dp932u", "rigol-dp2000"])
def test_dp900_output_always_names_its_channel(model: str) -> None:
    psu, io = _psu(model, {"OUTP? CH2": "1"})
    psu.set_output(True)
    psu.set_output(False, channel=2)
    assert psu.get_output(channel=2) is True
    assert psu.measure_output_state(channel=2) is True
    assert io.written == ["OUTP CH1,ON", "OUTP CH2,OFF"]
    assert io.queried == ["OUTP? CH2", "OUTP? CH2"]


@pytest.mark.parametrize("model", ["rigol-dp932a", "rigol-dp2000"])
def test_dp900_protection_status_and_clear_follow_the_selected_channel(model: str) -> None:
    psu, io = _psu(model, {"INST:NSEL?": "1", "VOLT:PROT:TRIP?": "1", "CURR:PROT:TRIP?": "0"})
    assert psu.get_fault_status(channel=2) == "ovp=1,ocp=0"
    assert "STAT:QUES:INST?" not in io.queried
    psu.clear_protection(channel=3)
    assert io.written[-3:] == ["INST:NSEL 3", "OUTP:OVP:CLE", "OUTP:OCP:CLE"]


def test_dp900_sense_tracking_and_slew_follow_the_documented_commands() -> None:
    dp932, io = _psu("rigol-dp932a")
    _refuses(lambda: dp932.set_remote_sense(True), io)
    _refuses(lambda: dp932.set_slew_voltage(1.0), io)
    _refuses(lambda: dp932.set_tracking_mode("TRACK"), io)
    _refuses(lambda: dp932.set_tracking_mode("ON", channel=3), io)
    dp932.set_tracking_mode("on", channel=2)
    assert io.written == ["OUTP:TRAC ON"]
    dp2031, io = _psu("rigol-dp2000")
    dp2031.set_remote_sense(True, channel=2)
    assert io.written == ["SYST:SENS CH2,ON"]
    _refuses(lambda: dp2031.set_remote_sense(True, channel=4), io)


def test_dp900_defaults_to_three_outputs_and_rejects_more() -> None:
    psu, io = _psu("rigol-dp932a")
    psu.set_voltage(5, channel=3)
    assert io.written == ["INST:NSEL 3", "VOLT 5.000000"]
    with pytest.raises(EquipmentCapabilityError):
        _psu("rigol-dp932a", channels=4)


@pytest.mark.parametrize("model", ["rigol-dp711", "rigol-dp712"])
def test_dp700_protection_state_is_text_and_trips_are_yes_no(
    model: str, caplog: pytest.LogCaptureFixture,
) -> None:
    reset_best_effort_warnings()
    psu, io = _psu(
        model,
        {"VOLT:PROT:STAT?": "ON", "CURR:PROT:STAT?": "OFF", "VOLT:PROT:TRIP?": "NO", "CURR:PROT:TRIP?": "YES"},
    )
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        assert psu.get_ovp_enabled() is True
        assert psu.get_ocp_enabled() is False
        assert psu.get_fault_status() == "ovp=0,ocp=1"
        psu.clear_protection()
    assert io.written == ["OUTP:OVP:CLEAR", "OUTP:OCP:CLEAR"]
    assert "using generic SCPI" not in caplog.text
    _refuses(lambda: psu.set_remote_sense(True), io)


@pytest.mark.parametrize("reply", ["", "maybe", "2"])
def test_rigol_protection_readbacks_reject_malformed_replies(reply: str) -> None:
    psu, _ = _psu("rigol-dp711", {"VOLT:PROT:STAT?": reply, "VOLT:PROT:TRIP?": reply})
    with pytest.raises(EquipmentResponseError):
        psu.get_ovp_enabled()
    with pytest.raises(EquipmentResponseError):
        psu.get_fault_status()


def test_dp800_output_state_accepts_text_and_restores_selection() -> None:
    psu, io = _psu("rigol-dp832a", {"instrument:nselect?": "1", "OUTP?": "ON"})
    assert psu.measure_output_state(channel=2) is True
    assert io.written == ["instrument:nselect 2", "instrument:nselect 1"]


def test_dp800_fault_and_clear_use_per_channel_protection() -> None:
    psu, io = _psu(
        "rigol-dp832",
        {"instrument:nselect?": "1", "VOLT:PROT:TRIP?": "NO", "CURR:PROT:TRIP?": "NO"},
    )
    assert psu.get_fault_status(channel=3) == "ovp=0,ocp=0"
    psu.clear_protection(channel=2)
    assert io.written[-3:] == ["instrument:nselect 2", "OUTP:OVP:CLE", "OUTP:OCP:CLE"]
    assert "STAT:QUES:INST?" not in io.queried


@pytest.mark.parametrize(
    ("model", "outputs", "channel"),
    [("rigol-dp811", 1, 1), ("rigol-dp813", 1, 1), ("rigol-dp821", 2, 2), ("rigol-dp821a", 2, 2), ("rigol-dp822", 2, 2)],
)
def test_dp800_remote_sense_only_on_the_documented_channel(model: str, outputs: int, channel: int) -> None:
    psu, io = _psu(model)
    psu.set_remote_sense(True, channel=channel)
    assert io.written == [f"OUTP:SENS CH{channel},ON"]
    other = 1 if channel == 2 else None
    if other:
        _refuses(lambda: psu.set_remote_sense(True, channel=other), io)
    with pytest.raises(EquipmentCapabilityError):
        _psu(model, channels=outputs + 1)


@pytest.mark.parametrize(
    ("model", "allowed", "denied"),
    [("rigol-dp831", 3, 1), ("rigol-dp832", 1, 3), ("rigol-dp832a", 2, 3)],
)
def test_dp800_tracking_only_on_the_documented_channels(model: str, allowed: int, denied: int) -> None:
    psu, io = _psu(model)
    _refuses(lambda: psu.set_remote_sense(True, channel=allowed), io)
    _refuses(lambda: psu.set_tracking_mode("TRACK", channel=allowed), io)
    _refuses(lambda: psu.set_tracking_mode("ON", channel=denied), io)
    _refuses(lambda: psu.set_slew_voltage(1.0), io)
    psu.set_tracking_mode("OFF", channel=allowed)
    assert io.written == [f"instrument:nselect {allowed}", "OUTP:TRAC OFF"]


def test_dp1116a_output_text_and_distinct_protection_tree() -> None:
    psu, io = _psu(
        "rigol-dp1116a",
        {"OUTP?": "OFF", "MEAS:POW?": "90.000W", "OUTP:OVP?": "25.0", "OUTP:OCP:STAT?": "ON"},
    )
    assert psu.get_output() is False
    assert psu.measure_output_state() is False
    assert psu.measure_power_w() == 90.0
    psu.set_ovp_v(20)
    psu.set_ocp_a(5)
    psu.toggle_ovp(True)
    assert psu.get_ovp_v() == 25.0
    assert psu.get_ocp_enabled() is True
    assert io.written == ["OUTP:OVP 20.000000", "OUTP:OCP 5.000000", "OUTP:OVP:STAT ON"]
    quiet, io = _psu("rigol-dp1116a")
    _refuses(quiet.get_regulation_mode, io)
    _refuses(quiet.clear_protection, io)
    _refuses(quiet.get_fault_status, io)
    _refuses(lambda: quiet.set_tracking_mode("ON"), io)
    with pytest.raises(EquipmentCapabilityError):
        _psu("rigol-dp1116a", channels=2)


def test_spd1000x_reads_state_from_the_status_bitmap_and_uses_documented_commands() -> None:
    psu, io = _psu(
        "siglent-spd1168x", {"SYST:STAT?": "0x0211", "MEAS:POW? CH1": "2.5", "OVP?": "16.000", "OCP?": "5.000"},
    )
    assert psu.get_output() is True
    assert psu.measure_output_state() is True
    assert psu.get_regulation_mode() == "cc"
    assert psu.measure_power_w() == 2.5
    assert psu.get_ovp_v() == 16.0
    assert psu.get_ocp_a() == 5.0
    psu.set_ovp_v(15)
    psu.set_ocp_a(4)
    psu.set_remote_sense(True)
    psu.set_remote_sense(False)
    assert io.written == ["OVP 15", "OCP 4", "MODE:SET 4W", "MODE:SET 2W"]
    assert set(io.queried) == {"SYST:STAT?", "MEAS:POW? CH1", "OVP?", "OCP?"}
    for call in (
        psu.clear_protection,
        psu.get_fault_status,
        lambda: psu.toggle_ovp(True),
        lambda: psu.get_ocp_enabled(),
        lambda: psu.set_tracking_mode("ON"),
        lambda: psu.set_slew_current(1.0),
    ):
        _refuses(call, io)


@pytest.mark.parametrize("model", ["siglent-spd3303x", "siglent-spd3303x-e", "siglent-spd3303c"])
def test_spd3303_refuses_operations_the_quick_start_does_not_document(model: str) -> None:
    psu, io = _psu(model)
    for call in (
        lambda: psu.get_ovp_v(),
        lambda: psu.set_ocp_a(1.0),
        lambda: psu.toggle_ovp(True),
        psu.clear_protection,
        psu.get_fault_status,
        lambda: psu.set_remote_sense(True),
        lambda: psu.set_slew_voltage(1.0),
    ):
        _refuses(call, io)
    with pytest.raises(EquipmentCapabilityError):
        _psu(model, ovp=5.0)


def test_spd3303c_uses_explicit_channels_and_multiplies_for_power(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    psu, io = _psu("siglent-spd3303c", {"MEAS:VOLT? CH2": "5", "MEAS:CURR? CH2": "0.5", "SYST:STAT?": "0x0020"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        psu.set_voltage(5, channel=2)
        psu.set_output(True, channel=3)
        assert psu.measure_power_w(channel=2) == 2.5
        assert psu.get_output(channel=2) is True
        psu.wait_for_voltage(5, timeout_s=1, channel=2)
    assert io.written == ["CH2:VOLT 5", "OUTP CH3,ON"]
    assert "MEAS:POW?" not in " ".join(io.queried)
    assert "using generic SCPI" not in caplog.text
