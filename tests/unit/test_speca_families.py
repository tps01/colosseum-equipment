"""Named spectrum-analyzer families send documented commands and refuse the rest."""

from __future__ import annotations

import logging

import pytest
from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments.factory import build_instrument
from colosseum_equipment.instruments.registry import registered_models, reset_best_effort_warnings

from tests.support.stubs import RfStubTransport

_NO_ERROR = '0,"No error"'


class _Bench(RfStubTransport):
    """Records every write and query in order; ``errors`` scripts ``SYST:ERR?`` replies."""

    def __init__(self, responses: dict[str, object] | None = None, errors: tuple[str, ...] = ()) -> None:
        super().__init__(responses)
        self.events: list[str] = []
        self.errors = list(errors)

    def write(self, data: str) -> None:
        self.events.append(data)
        super().write(data)

    def query(self, data: str) -> str:
        self.events.append(data)
        if data == "SYST:ERR?":
            return self.errors.pop(0) if self.errors else _NO_ERROR
        return super().query(data)


def _speca(model: str, responses: dict[str, object] | None = None, errors: tuple[str, ...] = (), **config: object):
    bench = _Bench(responses, errors)
    return build_instrument("speca", 1, {"model": model, **config}, bench), bench


def _refuses(call, bench: _Bench) -> None:
    with pytest.raises(EquipmentCapabilityError):
        call()
    assert bench.events == []


_DSA = ("rigol-dsa815", "rigol-dsa815-tg", "rigol-dsa832", "rigol-dsa875", "rigol-dsa800e", "rigol-dsa1000")
_DSA_REPLIES = {"UNIT:POW?": "DBM", "FORM:DATA?": "REAL,32", "SWE:POIN?": "3", "FREQ:CENT?": "100", "FREQ:SPAN?": "20"}


@pytest.mark.parametrize("model", _DSA)
def test_rigol_dsa_commands_are_quiet_and_documented(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca(model, {"*OPC?": "1"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_center_frequency(1e9)
        inst.set_attenuation_db(10)
        inst.set_auto_attenuation(False)
        inst.set_trigger_source("vid")
        inst.set_trace_mode(2, "maxhold")
        inst.peak_search(2)
        inst.next_peak_right(2)
        inst.next_peak_left(2)
        inst.next_highest_peak(2)
        inst.toggle_delta_marker(2, True)
        inst.preset()
    assert "using generic SCPI" not in caplog.text
    assert bench.written == [
        ":SENSe:FREQuency:CENTer 1000000000.0", "POW:ATT 10.000", "POW:ATT:AUTO OFF", "TRIG:SEQ:SOUR VID",
        "TRAC2:MODE MAXH", "CALC:MARK2:MAX:MAX", "CALC:MARK2:MAX:RIGH", "CALC:MARK2:MAX:LEFT",
        "CALC:MARK2:MAX:NEXT", "CALC:MARK2:MODE DELT", "*RST",
    ]


def test_rigol_dsa_trace_selects_the_trace_and_restores_the_transfer_format() -> None:
    inst, bench = _speca("rigol-dsa815", {**_DSA_REPLIES, "TRAC:DATA? TRACE2": "-30,-10,-20"})
    assert inst._fetch_trace(2) == ([90.0, 100.0, 110.0], [-30.0, -10.0, -20.0])
    assert bench.events == [
        "UNIT:POW?", "FORM:DATA?", "FORM:DATA ASC", "FREQ:CENT?", "FREQ:SPAN?", "TRAC:DATA? TRACE2",
        "SWE:POIN?", "FORM:DATA REAL,32",
    ]


@pytest.mark.parametrize("raw", ["-30,-10", "-30,,-20", "9.9e37,-10,-20"])
def test_rigol_dsa_rejects_a_short_or_invalid_trace(raw: str) -> None:
    inst, _ = _speca("rigol-dsa815", {**_DSA_REPLIES, "TRAC:DATA? TRACE1": raw})
    with pytest.raises(EquipmentResponseError):
        inst._fetch_trace(1)


def test_rigol_dsa_refuses_a_trace_outside_the_family_range_and_non_dbm_units() -> None:
    inst, bench = _speca("rigol-dsa815", {**_DSA_REPLIES, "UNIT:POW?": "DBMV"})
    with pytest.raises(ValueError, match="1..3"):
        inst._fetch_trace(4)
    assert bench.events == []
    with pytest.raises(EquipmentCapabilityError):
        inst._fetch_trace(1)


def test_rigol_dsa_native_results_use_the_documented_fetch_fields() -> None:
    inst, bench = _speca("rigol-dsa815", {
        "FETC:CHP:CHP?": "-12.5", "FETC:OBW:OBW?": "1.2e6", "FETC:ACP?": "-10,-40,-30.5,-45,-35.5",
    })
    assert inst.measure_channel_power_dbm() == -12.5
    assert inst.measure_obw_hz(0, 1) == 1.2e6
    assert inst.measure_acpr_db(side="upper") == -30.5
    assert inst.measure_acpr_db(side="lower") == -35.5
    assert inst.measure_acpr_db() == -30.5  # the worse (larger) side
    assert not any(event.startswith("CALC:") for event in bench.events)


def test_rigol_dsa_error_reply_is_never_a_measurement() -> None:
    inst, _ = _speca("rigol-dsa815", {"FETC:CHP:CHP?": '-113,"Undefined header"'})
    with pytest.raises(EquipmentResponseError):
        inst.measure_channel_power_dbm()


def test_rigol_dsa_missing_option_surfaces_the_queued_error() -> None:
    inst, bench = _speca("rigol-dsa1000", {"FETC:OBW:OBW?": "1e6"}, errors=(_NO_ERROR, '-200,"Option not installed"'))
    with pytest.raises(EquipmentCapabilityError, match="Option not installed"):
        inst.measure_obw_hz(0, 1)
    inst, bench = _speca("rigol-dsa1000", errors=(_NO_ERROR, '-221,"Settings conflict"'))
    with pytest.raises(EquipmentCapabilityError, match="Settings conflict"):
        inst.toggle_preamp(True)
    assert bench.written == ["POW:GAIN ON"]


@pytest.mark.parametrize("model", _DSA)
def test_rigol_dsa_refuses_undocumented_operations_before_any_io(model: str) -> None:
    inst, bench = _speca(model)
    for call in (
        inst.align_all, lambda: inst.set_detector("POS"), lambda: inst.set_averaging_count(10),
        lambda: inst.set_average_type("VID"), lambda: inst.toggle_trigger_delay(True),
        lambda: inst.set_trigger_delay(0.001), inst.user_preset, lambda: inst.save_screenshot("a.png"),
        lambda: inst.set_marker_delta_reference(2, 1),
    ):
        _refuses(call, bench)


def test_rigol_dsa_validates_tokens_before_writing() -> None:
    inst, bench = _speca("rigol-dsa815")
    for call in (
        lambda: inst.set_trigger_source("LINE"), lambda: inst.set_trace_mode(1, "AVER"),
        lambda: inst.set_trace_mode(4, "WRIT"), lambda: inst.next_peak_right(5),
        lambda: inst.set_attenuation_db(float("nan")),
    ):
        with pytest.raises(ValueError):
            call()
    assert bench.events == []

_RSA = ("rigol-rsa3030", "rigol-rsa3045", "rigol-rsa5065")


@pytest.mark.parametrize("model", _RSA)
def test_rigol_rsa_gpsa_subset(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca(model, {"FETC:ACP?": "-10,-40,-31,-45,-36", "FETC:OBW:OBW?": "2e6", **_DSA_REPLIES,
                                 "TRAC:DATA? TRACE6": "-30,-10,-20"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_trigger_source("ext2")
        inst.next_peak_left(9)
        assert inst.measure_acpr_db() == -31
        assert inst.measure_obw_hz(0, 1) == 2e6
        assert inst._fetch_trace(6)[1] == [-30.0, -10.0, -20.0]
    assert "using generic SCPI" not in caplog.text
    assert bench.written[:2] == ["TRIG:SEQ:SOUR EXT2", "CALC:MARK9:MAX:LEFT"]
    with pytest.raises(ValueError):
        inst.set_trigger_source("TV")
    before = list(bench.events)
    for call in (inst.measure_channel_power_dbm, inst.align_all, lambda: inst.set_trigger_delay(1e-3)):
        with pytest.raises(EquipmentCapabilityError):
            call()
    assert bench.events == before

_SSA3000X = ("siglent-ssa3021x", "siglent-ssa3032x")
_SSA_PLUS = ("siglent-ssa3021x-plus", "siglent-ssa3032x-plus", "siglent-ssa3075x-plus")
_SSA_REPLIES = {"UNIT:POW?": "DBM", "FORM?": "REAL,32", "SWE:POIN?": "3", "FREQ:CENT?": "100", "FREQ:SPAN?": "20"}


@pytest.mark.parametrize("model", (*_SSA3000X, *_SSA_PLUS))
def test_siglent_ssa3000x_family_commands_are_quiet(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca(model, {"*OPC?": "1", "FREQ:CENT?": "2e9"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_attenuation_db(20)
        inst.set_auto_attenuation(True)
        inst.set_trigger_source("ext")
        inst.next_peak_right(2)
        inst.next_peak_left(2)
        inst.next_highest_peak(2)
        inst.set_marker_to_center(3)
        inst.toggle_delta_marker(2, True)
        inst.set_trace_mode(1, "write")
    assert "using generic SCPI" not in caplog.text
    assert bench.written == [
        "POW:ATT 20.000", "POW:ATT:AUTO ON", "TRIG:SOUR EXT", "CALC:MARK2:MAX:RIGH", "CALC:MARK2:MAX:LEFT",
        "CALC:MARK2:MAX:NEXT", "CALC:MARK3:X 2000000000.000000", "CALC:MARK2:MODE DELT", "TRAC1:MODE WRIT",
    ]


@pytest.mark.parametrize("model", _SSA_PLUS)
def test_siglent_plus_trace_uses_the_numeric_selector_and_checks_the_point_count(model: str) -> None:
    inst, bench = _speca(model, {**_SSA_REPLIES, "TRAC:DATA? 1": "-30,-10,-20"})
    assert inst._fetch_trace(1)[1] == [-30.0, -10.0, -20.0]
    assert "TRAC:DATA? 1" in bench.events and "TRAC:DATA? TRACE1" not in bench.events
    short, _ = _speca(model, {**_SSA_REPLIES, "SWE:POIN?": "5", "TRAC:DATA? 1": "-30,-10,-20"})
    with pytest.raises(EquipmentResponseError, match="sweep points"):
        short._fetch_trace(1)


def test_siglent_original_averaging_count_and_bmp_screenshot(unit_runtime_context) -> None:
    inst, bench = _speca("siglent-ssa3021x", {"HCOP:SDUM:DATA?": "x"})
    inst.set_averaging_count(16)
    assert bench.written == ["AVER:TRAC1:COUN 16"]
    with pytest.raises(ValueError, match="bmp"):
        inst.save_screenshot("shot.png")
    with pytest.raises(ValueError):
        inst.set_averaging_count(0)
    assert bench.events == ["AVER:TRAC1:COUN 16"]


@pytest.mark.parametrize("model", _SSA_PLUS)
def test_siglent_plus_refuses_screenshot_averaging_and_unmapped_calls(model: str) -> None:
    inst, bench = _speca(model)
    for call in (
        lambda: inst.save_screenshot("a.bmp"), lambda: inst.set_averaging_count(4), lambda: inst.set_detector("POS"),
        lambda: inst.set_average_type("LOG"), inst.align_all, inst.user_preset,
        lambda: inst.set_trigger_delay(1e-3), lambda: inst.set_marker_delta_reference(2, 1),
    ):
        _refuses(call, bench)


@pytest.mark.parametrize("model", (*_SSA3000X, *_SSA_PLUS))
def test_siglent_ssa3000x_native_results_use_relative_acpr_fields(model: str) -> None:
    inst, _ = _speca(model, {
        "MEAS:CHP:CHP?": "-11.5", "MEAS:ACPR:UPP?": "-31", "MEAS:ACPR:LOW?": "-36", "MEAS:OBW:OBW?": "3e6",
    })
    assert inst.measure_channel_power_dbm() == -11.5
    assert inst.measure_acpr_db(side="lower") == -36
    assert inst.measure_acpr_db() == -31
    assert inst.measure_obw_hz(0, 1) == 3e6


def test_siglent_ssa5000a_uses_per_trace_data_query_and_refuses_unmapped_calls() -> None:
    inst, bench = _speca("siglent-ssa5000a", {
        **_SSA_REPLIES, "FORM:DATA?": "REAL,32", "TRAC2:DATA?": "-30,-10,-20", "CHP:MEAS:CHP:CHP?": "-9",
    })
    assert inst._fetch_trace(2)[1] == [-30.0, -10.0, -20.0]
    assert inst.measure_channel_power_dbm() == -9
    inst.next_peak_right()
    assert bench.written[-1] == "CALC:MARK1:MAX:RIGH"
    before = list(bench.events)
    for call in (
        lambda: inst.set_trace_mode(1, "WRIT"), lambda: inst.toggle_delta_marker(1, True),
        lambda: inst.measure_acpr_db(), lambda: inst.measure_obw_hz(0, 1), lambda: inst.set_attenuation_db(10),
        lambda: inst.set_trigger_source("EXT"), lambda: inst.set_averaging_count(4), inst.align_all,
    ):
        with pytest.raises(EquipmentCapabilityError):
            call()
    assert bench.events == before

_ESA_REPLIES = {
    "UNIT:POW?": "DBM", "FORM:DATA?": "ASC", "SENS:SWE:POIN?": "3", "SENS:FREQ:CENT?": "100",
    "SENS:FREQ:SPAN?": "20",
}


def test_e4407b_documented_commands_are_quiet(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca("keysight-e4407b", {"*OPC?": "1"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_detector("positive")
        inst.set_attenuation_db(10)
        inst.set_auto_attenuation(False)
        inst.set_averaging_count(16)
        inst.set_average_type("scalar")
        inst.set_trigger_source("line")
        inst.toggle_trigger_delay(True)
        inst.next_peak_right()
        inst.toggle_delta_marker(2, True)
        inst.set_trace_mode(3, "minhold")
        inst.user_preset()
    assert "using generic SCPI" not in caplog.text
    assert bench.written == [
        "SENS:DET POS", "SENS:POW:ATT 10.000", "SENS:POW:ATT:AUTO OFF", "SENS:AVER:COUN 16", "SENS:AVER:STAT ON",
        "SENS:AVER:TYPE SCAL", "TRIG:SOUR LINE", "TRIG:DEL:STAT ON", "CALC:MARK1:MAX:RIGH", "CALC:MARK2:MODE DELT",
        "TRAC3:MODE MINH", "*RCL 1",
    ]


def test_e4407b_alignment_checks_the_status_reply() -> None:
    inst, bench = _speca("keysight-e4407b", {"CAL:ALL?": "0"})
    inst.align_all()
    assert bench.events == ["CAL:ALL?"]
    failed, _ = _speca("keysight-e4407b", {"CAL:ALL?": "1"})
    with pytest.raises(EquipmentResponseError):
        failed.align_all()


def test_e4407b_trace_requires_ascii_dbm_and_the_configured_point_count() -> None:
    inst, bench = _speca("keysight-e4407b", {**_ESA_REPLIES, "TRAC:DATA? TRACE1": "-30,-10,-20"})
    assert inst._fetch_trace(1)[1] == [-30.0, -10.0, -20.0]
    assert bench.events == [
        "UNIT:POW?", "FORM:DATA?", "FORM:DATA ASC", "SENS:FREQ:CENT?", "SENS:FREQ:SPAN?", "TRAC:DATA? TRACE1",
        "SENS:SWE:POIN?", "FORM:DATA ASC",
    ]
    short, _ = _speca("keysight-e4407b", {**_ESA_REPLIES, "SENS:SWE:POIN?": "401", "TRAC:DATA? TRACE1": "-30,-10,-20"})
    with pytest.raises(EquipmentResponseError):
        short._fetch_trace(1)


def test_e4407b_refuses_power_suite_and_validates_tokens() -> None:
    inst, bench = _speca("keysight-e4407b")
    for call in (
        inst.measure_channel_power_dbm, inst.measure_acpr_db, lambda: inst.measure_obw_hz(0, 1),
        lambda: inst.set_marker_delta_reference(2, 1),
    ):
        _refuses(call, bench)
    for call in (
        lambda: inst.set_detector("QUASI"), lambda: inst.set_average_type("VIDEO"),
        lambda: inst.set_trigger_source("FRAME"), lambda: inst.set_averaging_count(0),
    ):
        with pytest.raises(ValueError):
            call()
    assert bench.events == []


def test_e4407b_serial_defaults_to_9600_baud_and_lf() -> None:
    from colosseum_equipment.transports.factory import _serial_profile

    assert _serial_profile("speca", {"model": "keysight-e4407b"}, "ASRL3::INSTR") == (9600, "\n")
    assert _serial_profile("speca", {"model": "keysight-e4407b", "line_ending": "crlf"}, "ASRL3::INSTR") == (9600, "\r\n")
    assert _serial_profile("speca", {"model": "keysight-e4407b"}, "TCPIP0::1.2.3.4::INSTR") == (None, None)
    assert _serial_profile("speca", {"model": "rigol-dsa815"}, "ASRL3::INSTR") == (None, None)


_FSW_REPLIES = {"INST:SEL?": "SAN", "UNIT:POW?": "DBM", "FORM?": "ASC,0", "SWE:POIN?": "3",
                "FREQ:CENT?": "100", "FREQ:SPAN?": "20"}


def test_fsw_documented_commands_are_quiet_and_use_the_window(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca("rohde-fsw", {}, window=2)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.toggle_marker(1, True)
        inst.next_peak_left(2)
        inst.set_marker_to_center(2)
        inst.toggle_delta_marker(2, True)
        inst.set_marker_delta_reference(2, 1)
        inst.set_trigger_source("ext")
    assert "using generic SCPI" not in caplog.text
    assert bench.written == [
        "CALC2:MARK1:STAT ON", "CALC2:MARK2:MAX:LEFT", "CALC2:MARK2:X 0.000000", "CALC2:DELT2:STAT ON",
        "CALC2:DELT2:MREF 1", "TRIG:SOUR EXT",
    ]


def test_fsw_delta_reads_the_relative_frequency_and_delta_level() -> None:
    inst, bench = _speca("rohde-fsw", {**_FSW_REPLIES, "CALC1:DELT3:X:REL?": "1e6", "CALC1:DELT3:Y?": "-12"})
    assert inst.measure_marker_delta_frequency(3) == 1e6
    assert inst.measure_marker_delta_power(3) == -12
    assert not any(event.endswith(":X?") for event in bench.events)


def test_fsw_power_results_carry_the_selector_and_never_touch_limits() -> None:
    inst, bench = _speca("rohde-fsw", {
        **_FSW_REPLIES, "CALC1:MARK:FUNC:POW:SEL?": "CPOW", "CALC1:MARK:FUNC:POW:RES? CPOW": "-8.5",
    })
    assert inst.measure_channel_power_dbm() == -8.5
    assert not any("LIM" in event for event in bench.events)
    acp, _ = _speca("rohde-fsw", {
        **_FSW_REPLIES, "CALC1:MARK:FUNC:POW:SEL?": "ACP", "CALC1:MARK:FUNC:POW:RES? ACP": "-5,-40,-35",
    })
    assert acp.measure_acpr_db(side="lower") == -40
    assert acp.measure_acpr_db() == -35
    wrong, _ = _speca("rohde-fsw", {**_FSW_REPLIES, "CALC1:MARK:FUNC:POW:SEL?": "CPOW"})
    with pytest.raises(EquipmentCapabilityError):
        wrong.measure_obw_hz(0, 1)


def test_fsw_requires_the_spectrum_application_and_reads_the_window_trace() -> None:
    inst, bench = _speca("rohde-fsw", {**_FSW_REPLIES, "TRAC2:DATA? TRACE1": "-30,-10,-20"}, window=2)
    assert inst._fetch_trace(1)[1] == [-30.0, -10.0, -20.0]
    assert "TRAC2:DATA? TRACE1" in bench.events
    other, _ = _speca("rohde-fsw", {**_FSW_REPLIES, "INST:SEL?": "REC"})
    with pytest.raises(EquipmentCapabilityError):
        other._fetch_trace(1)


def test_fsw_refuses_unmapped_operations_and_a_bad_window() -> None:
    inst, bench = _speca("rohde-fsw")
    for call in (
        lambda: inst.set_detector("APE"), lambda: inst.set_averaging_count(4), lambda: inst.set_trigger_delay(1e-3),
        lambda: inst.set_trace_mode(1, "WRIT"), inst.align_all, inst.user_preset, lambda: inst.save_screenshot("a.png"),
    ):
        _refuses(call, bench)
    with pytest.raises(ValueError):
        inst.set_trigger_source("TV")
    bad, _ = _speca("rohde-fsw", {}, window=0)
    with pytest.raises(ValueError, match="window"):
        bad.toggle_marker(1, True)

@pytest.mark.parametrize("model", ("signalhound-bb60c-spike", "signalhound-sm200c-spike"))
def test_spike_is_quiet_and_single_sweep_waits_on_one_opc(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca(model, {"*OPC?": "1"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_center_frequency(1e9)
        inst.set_rbw(1e3)
        inst.single_sweep()
    assert "using generic SCPI" not in caplog.text
    assert bench.events == ["FREQ:CENT 1000000000.000000", "BAND:RES 1000.000000", "INIT:CONT OFF", "INIT:IMM", "*OPC?"]
    _refuses(lambda: inst.next_peak_right(), _Bench())


def test_hp8563ec_trace_analysis_is_quiet_and_requires_dbm_units(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    inst, bench = _speca("keysight-8563ec", {"AUNITS?;": "DBMV", "TRA?;": ",".join(["-40"] * 601)})
    with pytest.raises(EquipmentCapabilityError, match="DBM"):
        inst._fetch_trace(1)
    assert bench.events == ["AUNITS?;"]
    reset_best_effort_warnings()
    inst, bench = _speca(
        "keysight-8563ec",
        {"AUNITS?;": "DBM", "TRA?;": ",".join(["-40"] * 601), "FA?;": "100", "FB?;": "700"},
    )
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        assert inst._fetch_trace(1)[1] == [-40] * 601
    assert "using generic SCPI" not in caplog.text

_AUDITED = (
    "rigol-dsa815", "rigol-dsa815-tg", "rigol-dsa832", "rigol-dsa875", "rigol-dsa800e",
    "rigol-dsa1000", "rigol-rsa3030", "rigol-rsa3045", "rigol-rsa5065", "siglent-ssa3021x",
    "siglent-ssa3032x", "siglent-ssa3021x-plus", "siglent-ssa3032x-plus",
    "siglent-ssa3075x-plus", "siglent-ssa5000a", "keysight-e4407b", "rohde-fsw",
    "signalhound-bb60c-spike", "signalhound-sm200c-spike", "keysight-8563ec",
)


def test_only_the_generic_profile_uses_best_effort_commands() -> None:
    """Every named SpecA profile sends confirmed commands or refuses; none warns."""
    best_effort = []
    for slug in _AUDITED:
        assert slug in registered_models("speca")
        cls = type(_speca(slug)[0])
        for name in dir(cls):
            code = getattr(getattr(cls, name), "__code__", None)
            if not name.startswith("_") and code is not None and "owner" in code.co_freevars:
                best_effort.append(f"{slug}.{name}")
    assert best_effort == []

