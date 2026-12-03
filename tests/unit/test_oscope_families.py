"""Named oscilloscope families send documented commands and refuse the rest."""

from __future__ import annotations

import csv
import logging
import struct
from typing import TYPE_CHECKING

import pytest
from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentResponseError,
    EquipmentTimeoutError,
)
from colosseum_equipment.instruments.factory import build_instrument
from colosseum_equipment.instruments.registry import registered_models, reset_best_effort_warnings

from tests.support.stubs import RfStubTransport

if TYPE_CHECKING:
    from pathlib import Path

_NO_ERROR = '0,"No error"'


class _Bench(RfStubTransport):
    """Records every write and query in order.

    A list reply is consumed one entry per query (the last entry repeats); ``errors`` scripts
    ``SYST:ERR?``; ``raw`` is the reply to binary-block reads.
    """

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
        value = self._responses.get(data.strip(), "0")
        if isinstance(value, list):
            return str(value.pop(0) if len(value) > 1 else value[0])
        return value if isinstance(value, str) else str(value)


def _scope(model: str, responses: dict[str, object] | None = None, errors: tuple[str, ...] = (), **config: object):
    bench = _Bench(responses, errors)
    return build_instrument("oscope", 1, {"model": model, **config}, bench), bench


def _complete(scope) -> None:
    """Pretend a driver-armed single acquisition completed (white-box shortcut for fetch tests)."""
    scope._single_pending = scope._completed = True


def _refuses_on(model: str, call) -> None:
    """``call(scope)`` is refused on a fresh ``model`` scope before any I/O."""
    scope, bench = _scope(model)
    _refuses(lambda: call(scope), bench)


def _refuses(call, bench: _Bench) -> None:
    with pytest.raises(EquipmentCapabilityError):
        call()
    assert bench.events == []


# --- shared GenericOscope behavior -------------------------------------------------------------


def test_generic_wait_complete_is_one_strict_opc_and_never_accepts_a_stopped_state() -> None:
    scope, bench = _scope("generic", {"*OPC?": "1,unexpected", "TRIG:STAT?": "STOP"})
    with pytest.raises(EquipmentResponseError):
        scope.wait_complete(timeout_s=1)
    assert bench.events == ["*OPC?"]
    ok, bench = _scope("generic", {"*OPC?": "1"})
    ok.acquire(timeout_s=1)
    assert bench.events == ["SING", "*OPC?"]


def test_generic_wait_for_trigger_does_not_treat_stop_as_a_trigger() -> None:
    scope, _ = _scope("generic", {"TRIG:STAT?": "STOP"})
    with pytest.raises(EquipmentTimeoutError):
        scope.wait_for_trigger(timeout_s=0.1)
    ok, _ = _scope("generic", {"TRIG:STAT?": "TD"})
    ok.wait_for_trigger(timeout_s=0.1)


def test_generic_parsers_reject_unrecognized_replies() -> None:
    scope, _ = _scope("generic", {"CHAN1:IMP?": "WEIRD", "CHAN1:DISP?": "maybe", "ACQ:MDEP?": "AUTO", "CHAN1:BWL?": "20M"})
    for call in (
        lambda: scope.get_channel_impedance(1), lambda: scope.get_channel_display(1),
        lambda: scope.get_record_length(), lambda: scope.get_channel_bandwidth_limit(1),
    ):
        with pytest.raises(EquipmentResponseError):
            call()


@pytest.mark.parametrize("reply", ["9.9E+37", '-113,"Undefined header"', "nan", "CHAN1 2.0", ""])
def test_generic_measurement_rejects_sentinels_headers_and_error_text(reply: str) -> None:
    scope, _ = _scope("generic", {"MEAS:VPP? CHAN1": reply})
    with pytest.raises(EquipmentResponseError):
        scope.measure_vpp(1)
    ok, _ = _scope("generic", {"MEAS:VPP? CHAN1": "2.5"})
    assert ok.measure_vpp(1) == 2.5


def test_generic_ascii_waveform_is_not_rescaled(tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    scope, _ = _scope(
        "generic",
        {"WAV:XINC?": "0.001", "WAV:XOR?": "-0.001", "WAV:XREF?": "0", "WAV:POIN?": "3",
         "WAV:DATA?": "1.0,2.0,3.0", "WAV:YINC?": "0.01", "WAV:YREF?": "0"},
    )
    path = tmp_path / "w.csv"
    scope.save_waveform(channel=1, path=str(path))
    with path.open(newline="") as handle:
        assert [float(row[1]) for row in list(csv.reader(handle))[1:]] == [1.0, 2.0, 3.0]


# --- Rigol --------------------------------------------------------------------------------------

_RIGOL_ALL = (
    "rigol-ds1054z", "rigol-ds1074z", "rigol-ds1104z", "rigol-mso1074z", "rigol-mso1104z", "rigol-dho802",
    "rigol-dho804", "rigol-dho914", "rigol-dho924", "rigol-dho1074", "rigol-dho1104", "rigol-ds2000a",
    "rigol-ds4000", "rigol-mso5000", "rigol-mso8000", "rigol-ds70000",
)


@pytest.mark.parametrize("model", _RIGOL_ALL)
def test_rigol_commands_are_quiet_and_use_the_documented_headers(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope(model)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_channel_scale_v(1, 0.5)
        scope.set_timebase_scale(1e-6)
        scope.set_timebase_position_s(2e-6)
        scope.set_trigger_mode("single")
        scope.set_trigger_source("CHAN2")
        scope.set_trigger_level_v(0.25)
        scope.set_trigger_slope("falling")
        scope.force_trigger()
    assert "using generic SCPI" not in caplog.text
    assert bench.events == [
        "CHAN1:SCAL 0.5", ":TIM:MAIN:SCAL 1e-06", ":TIM:MAIN:OFFS 2e-06", "TRIG:SWE SING",
        "TRIG:MODE EDGE", "TRIG:EDGE:SOUR CHAN2", "TRIG:MODE EDGE", "TRIG:EDGE:LEV 0.25",
        "TRIG:MODE EDGE", "TRIG:EDGE:SLOP NEG", "TFOR",
    ]
    _refuses_on(model, lambda s: s.save_screenshot("a.png"))


def test_rigol_single_acquisition_waits_for_stop_and_an_abort_never_validates_it() -> None:
    scope, bench = _scope(
        "rigol-ds1074z",
        {"TRIG:SWE?": "SING", "TRIG:STAT?": ["WAIT", "TD", "STOP"], "MEAS:ITEM? VPP,CHAN1": "2.0"},
    )
    with pytest.raises(EquipmentCapabilityError):
        scope.measure_vpp(1)
    scope.acquire(timeout_s=2)
    assert bench.events[:3] == ["STOP", "SING", "TRIG:SWE?"]
    assert bench.events.count("TRIG:STAT?") == 3
    assert scope.measure_vpp(1) == 2.0
    scope.arm_single()
    scope.abort()
    with pytest.raises(EquipmentCapabilityError):
        scope.wait_complete(timeout_s=1)
    with pytest.raises(EquipmentCapabilityError):
        scope.measure_vpp(1)


def test_rigol_wait_for_trigger_needs_td_not_stop() -> None:
    scope, _ = _scope("rigol-dho804", {"TRIG:STAT?": "STOP"})
    with pytest.raises(EquipmentTimeoutError):
        scope.wait_for_trigger(timeout_s=0.1)
    ok, _ = _scope("rigol-dho804", {"TRIG:STAT?": "TD"})
    ok.wait_for_trigger(timeout_s=0.1)


def test_rigol_arm_fails_when_the_scope_does_not_report_single_sweep() -> None:
    scope, _ = _scope("rigol-dho804", {"TRIG:SWE?": "AUTO"})
    with pytest.raises(EquipmentResponseError):
        scope.arm_single()
    with pytest.raises(EquipmentCapabilityError):
        scope.wait_complete(timeout_s=1)


@pytest.mark.parametrize("reply", ["9.9E+37", "nan", '-113,"Undefined header"'])
def test_rigol_measurement_rejects_no_result_replies(reply: str) -> None:
    scope, _ = _scope("rigol-dho804", {"MEAS:ITEM? RTIM,CHAN1": reply})
    _complete(scope)
    with pytest.raises(EquipmentResponseError):
        scope.measure_rise_time_s(1)


def test_rigol_channel_counts_follow_the_slug() -> None:
    two, bench = _scope("rigol-dho802")
    _refuses(lambda: two.set_channel_scale_v(3, 1.0), bench)
    four, _ = _scope("rigol-dho804")
    four.set_channel_scale_v(4, 1.0)
    with pytest.raises(EquipmentCapabilityError):
        build_instrument("oscope", 1, {"model": "rigol-dho802", "channels": 4}, _Bench())


def test_rigol_impedance_bandwidth_and_hres_follow_each_guide() -> None:
    dho1000, bench = _scope("rigol-dho1074", {"CHAN1:IMP?": "OMEG"})
    dho1000.set_channel_impedance(1, 1e6)
    assert bench.events == ["CHAN1:IMP OMEG"]
    assert dho1000.get_channel_impedance(1) == 1e6
    with pytest.raises(EquipmentCapabilityError):
        dho1000.set_channel_impedance(1, 50)
    ds2000a, bench = _scope("rigol-ds2000a", {"CHAN1:IMP?": "FIFT"})
    ds2000a.set_channel_impedance(1, 50)
    assert bench.events == ["CHAN1:IMP FIFT"]
    assert ds2000a.get_channel_impedance(1) == 50
    fixed, bench = _scope("rigol-ds1074z")
    fixed.set_channel_impedance(1, 1e6)
    assert fixed.get_channel_impedance(1) == 1e6
    assert bench.events == []
    _refuses(lambda: fixed.set_channel_impedance(1, 50), bench)
    _refuses_on("rigol-ds70000", lambda s: s.get_channel_impedance(1))
    bw, bench = _scope("rigol-ds1074z", {"CHAN1:BWL?": "20M"})
    bw.set_channel_bandwidth_limit(1, True)
    assert bench.events == ["CHAN1:BWL 20M"]
    assert bw.get_channel_bandwidth_limit(1) is True
    _refuses_on("rigol-ds4000", lambda s: s.set_channel_bandwidth_limit(1, True))
    ok, bench = _scope("rigol-ds1074z")
    ok.set_acquire_mode("hres")
    assert bench.events == ["ACQ:TYPE HRES"]
    _refuses_on("rigol-dho804", lambda s: s.set_acquire_mode("hres"))


def test_rigol_averages_and_probe_use_the_error_queue() -> None:
    scope, bench = _scope("rigol-ds1074z", errors=(_NO_ERROR, _NO_ERROR, _NO_ERROR, "-222,\"Data out of range\""))
    scope.set_acquire_averages(16)
    assert bench.events == ["SYST:ERR?", "ACQ:AVER 16", "SYST:ERR?"]
    with pytest.raises(EquipmentCapabilityError, match="Data out of range"):
        scope.set_channel_probe_attenuation(1, 7)
    for bad in (3, 1, 1 << 17, True):
        with pytest.raises(ValueError):
            scope.set_acquire_averages(bad)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("preamble", "payload", "message"),
    [
        ("2,0,3,1,0.001,-0.001,0,0.01,0,128", "1,2,3", None),
        ("2,0,3,1,0.001,-0.001,0,0.01,0,128", "1,2", "truncated"),
        ("2,0,3,1,0.001,-0.001,0,0.01,0,128", "1,2,3,4", "waveform has 4 points"),
        ("2,0,3,1,0.001,-0.001,0,0.01,0,128", "1,,3", "empty sample"),
        ("2,1,3,1,0.001,-0.001,0,0.01,0,128", "1,2,3", "preamble"),
    ],
)
def test_rigol_ascii_waveform_is_already_scaled(
    preamble: str, payload: str, message: str | None, tmp_path: Path, unit_runtime_context,
) -> None:
    _ = unit_runtime_context
    scope, bench = _scope(
        "rigol-ds1074z",
        {"WAV:SOUR?": "CHAN1", "WAV:MODE?": "NORM", "WAV:FORM?": "ASC", "WAV:PRE?": preamble, "WAV:DATA?": payload},
    )
    path = tmp_path / "w.csv"
    with pytest.raises(EquipmentCapabilityError):
        scope.save_waveform(channel=1, path=str(path))  # no completed capture yet
    _complete(scope)
    if message:
        with pytest.raises(EquipmentResponseError, match=message):
            scope.save_waveform(channel=1, path=str(path))
        return
    scope.save_waveform(channel=1, path=str(path))
    with path.open(newline="") as handle:
        assert [float(row[1]) for row in list(csv.reader(handle))[1:]] == [1.0, 2.0, 3.0]
    assert "WAV:POIN?" not in bench.events

# --- Legacy Siglent SDS1000X-E and Teledyne T3DSO ----------------------------------------------

_LEGACY_X_E = ("siglent-sds1102x-e", "siglent-sds1104x-e", "siglent-sds1202x-e", "siglent-sds1204x-e")


@pytest.mark.parametrize("model", _LEGACY_X_E)
def test_legacy_siglent_commands_are_quiet_and_use_the_legacy_dialect(
    model: str, caplog: pytest.LogCaptureFixture,
) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope(model, {"TRIG_SELECT?": "TRSE EDGE,SR,C2,HT,OFF"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_channel_display(1, True)
        scope.set_channel_scale_v(1, 0.5)
        scope.set_channel_offset_v(2, -0.25)
        scope.set_channel_coupling(1, "dc")
        scope.set_channel_bandwidth_limit(2, True)
        scope.set_timebase_scale(1e-6)
        scope.set_timebase_position_s(-2e-3)
        scope.set_trigger_mode("single")
        scope.set_trigger_source("CHAN2")
        scope.set_trigger_level_v(0.1)
        scope.set_trigger_slope("falling")
        scope.force_trigger()
    assert "using generic SCPI" not in caplog.text
    assert bench.events == [
        "C1:TRA ON", "C1:VDIV 0.5V", "C2:OFST -0.25V", "C1:CPL D1", "BWL C2,ON", "TDIV 1US", "TRDL -2MS",
        "TRIG_MODE SINGLE", "TRIG_SELECT EDGE,SR,C2", "TRIG_SELECT?", "TRIG_SELECT EDGE,SR,C2", "C2:TRLV 0.1V",
        "TRIG_SELECT?", "TRIG_SELECT EDGE,SR,C2", "C2:TRSL NEG", "FRTR",
    ]


def test_legacy_siglent_channel_counts_and_refusals() -> None:
    two, bench = _scope("siglent-sds1102x-e")
    _refuses(lambda: two.set_channel_scale_v(3, 1.0), bench)
    for call in (
        lambda s: s.set_channel_impedance(1, 50), lambda s: s.set_trigger_holdoff_s(1e-6),
        lambda s: s.set_acquire_averages(16), lambda s: s.set_record_length(1000),
        lambda s: s.set_acquire_mode("hres"),
    ):
        _refuses_on("siglent-sds1104x-e", call)
    with pytest.raises(EquipmentCapabilityError):
        build_instrument("oscope", 1, {"model": "siglent-sds1102x-e", "channels": 4}, _Bench())


def test_legacy_siglent_single_acquisition_polls_sast_and_an_abort_never_validates_it() -> None:
    scope, bench = _scope(
        "siglent-sds1104x-e", {"SAST?": ["SAST Armed", "SAST Trig'd", "SAST Stop"], "C1:PAVA? PKPK": "C1:PAVA PKPK,1.25V"},
    )
    scope.acquire(timeout_s=2)
    assert bench.events[0] == "TRIG_MODE SINGLE"
    assert bench.events.count("SAST?") == 3
    assert scope.measure_vpp(1) == 1.25
    scope.arm_single()
    scope.abort()
    with pytest.raises(EquipmentCapabilityError):
        scope.wait_complete(timeout_s=1)
    with pytest.raises(EquipmentCapabilityError):
        scope.measure_vpp(1)
    trig, _ = _scope("siglent-sds1104x-e", {"SAST?": "SAST Trig'd"})
    trig.wait_for_trigger(timeout_s=0.1)
    stopped, _ = _scope("siglent-sds1104x-e", {"SAST?": "SAST Stop"})
    with pytest.raises(EquipmentTimeoutError):
        stopped.wait_for_trigger(timeout_s=0.1)


@pytest.mark.parametrize(
    ("key", "query", "reply", "ok"),
    [
        ("vpp", "C1:PAVA? PKPK", "C1:PAVA PKPK,1.25V", 1.25),
        ("vrms", "C1:PAVA? RMS", "C1:PAVA RMS,4.5E-01V", 0.45),
        ("freq", "C1:PAVA? FREQ", "C1:PAVA FREQ,1.0E+03HZ", 1000.0),
        ("rise", "C1:PAVA? RISE", "C1:PAVA RISE,2.0E-09S", 2e-9),
        ("vpp", "C1:PAVA? PKPK", "C1:PAVA PKPK,****", None),
        ("freq", "C1:PAVA? FREQ", "C1:PAVA FREQ,1.0E+03V", None),
        ("vmax", "C1:PAVA? MAX", "C1:PAVA PKPK,1.0V", None),
    ],
)
def test_legacy_siglent_parses_the_named_item_and_unit(key: str, query: str, reply: str, ok: float | None) -> None:
    scope, _ = _scope("siglent-sds1104x-e", {query: reply})
    _complete(scope)
    method = {
        "vpp": scope.measure_vpp, "vrms": scope.measure_vrms, "freq": scope.measure_frequency_hz,
        "rise": scope.measure_rise_time_s, "vmax": scope.measure_vmax,
    }[key]
    if ok is None:
        with pytest.raises(EquipmentResponseError):
            method(1)
    else:
        assert method(1) == pytest.approx(ok)


_LEGACY_WAVE = {
    "C1:VDIV?": "C1:VDIV 1.00E+00V", "C1:OFST?": "C1:OFST 5.00E-01V", "TDIV?": "TDIV 1.00E-03S",
    "TRDL?": "TRDL 0.00E+00S", "WFSU?": "WFSU SP,1,NP,500,F,0",
}


def test_legacy_siglent_decodes_dat2_codes_and_restores_the_waveform_setup(tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    payload = bytes([0, 25, 255, 128])  # 0, +25, -1 and -128 codes
    scope, bench = _scope(
        "siglent-sds1104x-e", {**_LEGACY_WAVE, "__raw_chunks__": [b"C1:WF DAT2,#9000", b"000004" + payload + b"\n\n"]},
    )
    _complete(scope)
    path = tmp_path / "w.csv"
    scope.save_waveform(channel=1, path=str(path))
    with path.open(newline="") as handle:
        rows = [(float(a), float(b)) for a, b in list(csv.reader(handle))[1:]]
    assert [round(v, 6) for _, v in rows] == [-0.5, 0.5, -0.54, -5.62]
    assert rows[0][0] == pytest.approx(-0.007)  # -7 divisions of 1 ms
    assert rows[1][0] - rows[0][0] == pytest.approx(0.014 / 4)
    assert bench.events[-3:] == ["WFSU SP,0,NP,0,F,0", "C1:WF? DAT2", "WFSU SP,1,NP,500,F,0"]


@pytest.mark.parametrize("chunks", [[b"C1:WF DAT2,#9000000004\x00\x01"], [b"junk"], [b"C1:WF DAT2,#9000000001\x00\n\n"]])
def test_legacy_siglent_rejects_truncated_or_empty_waveforms(chunks: list[bytes], tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    scope, bench = _scope("siglent-sds1104x-e", {**_LEGACY_WAVE, "__raw_chunks__": chunks})
    _complete(scope)
    with pytest.raises(EquipmentResponseError):
        scope.save_waveform(channel=1, path=str(tmp_path / "w.csv"))
    assert bench.events[-1] == "WFSU SP,1,NP,500,F,0"


def test_legacy_siglent_screen_dump_is_a_bitmap_checked_by_its_header(unit_runtime_context) -> None:
    _ = unit_runtime_context
    bmp = b"BM" + (20).to_bytes(4, "little") + bytes(14)
    scope, bench = _scope("siglent-sds1104x-e", {"__raw_chunks__": [bmp[:8], bmp[8:] + b"\n"]})
    path = scope.save_screenshot("captures/x.bmp")
    assert path.read_bytes() == bmp
    assert bench.events == ["SCDP"]
    with pytest.raises(ValueError, match="bitmap"):
        scope.save_screenshot("captures/x.png")
    bad, _ = _scope("siglent-sds1104x-e", {"__raw_chunks__": [b"not a bitmap at all"]})
    with pytest.raises(EquipmentResponseError):
        bad.save_screenshot("captures/y.bmp")


def test_t3dso2000_uses_arm_and_refuses_unpinned_operations(caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope("tektronix-t3dso2000", {"SAST?": ["SAST Armed", "SAST Stop"]})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_timebase_scale(5e-4)
        scope.acquire(timeout_s=2)
    assert "using generic SCPI" not in caplog.text
    assert bench.events[:2] == ["TDIV 500US", "ARM"]
    for call in (
        lambda s: s.set_channel_coupling(1, "dc"), lambda s: s.save_screenshot("a.bmp"),
        lambda s: s.set_channel_impedance(1, 50),
    ):
        _refuses_on("tektronix-t3dso2000", call)

# --- Modern Siglent SDS ------------------------------------------------------------------------

_MODERN = (
    "siglent-sds2000x-plus", "siglent-sds5000x", "siglent-sds6000a", "siglent-sds7000a", "siglent-sds800x-hd",
)


def _block(payload: bytes) -> bytes:
    return b"#9" + f"{len(payload):09d}".encode() + payload + b"\n\n"


def _descriptor(**fields: object) -> bytes:
    values: dict[str, object] = {
        "length": 346, "count": 4, "first": 0, "step": 1, "comm_type": 0, "comm_order": 0, "gain": 0.1,
        "offset": 0.05, "code_per_div": 30.0, "adc_bits": 8, "interval": 1e-9, "delay": 2e-6, "probe": 10.0,
        **fields,
    }
    raw = bytearray(346)
    raw[:8] = b"WAVEDESC"
    for name, fmt, offset in _SDS_FIELDS:
        struct.pack_into(fmt, raw, offset, values[name])
    return bytes(raw)


_SDS_FIELDS = (
    ("length", "<i", 36), ("count", "<i", 116), ("first", "<i", 132), ("step", "<i", 136),
    ("comm_type", "<h", 32), ("comm_order", "<h", 34), ("gain", "<f", 156), ("offset", "<f", 160),
    ("code_per_div", "<f", 164), ("adc_bits", "<h", 172), ("interval", "<f", 176), ("delay", "<d", 180),
    ("probe", "<f", 328),
)
_SDS_READBACK = {"CHAN1:SCAL?": "1.00E+00", "TIM:SCAL?": "1.00E-06", "WAV:MAXP?": "10000000"}


@pytest.mark.parametrize("model", _MODERN)
def test_modern_siglent_commands_are_quiet_and_use_the_sds_dialect(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope(model)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_channel_display(1, True)
        scope.set_channel_probe_attenuation(2, 10)
        scope.set_channel_bandwidth_limit(1, True)
        scope.set_channel_impedance(1, 50)
        scope.set_timebase_position_s(-1e-3)
        scope.set_trigger_mode("single")
        scope.set_trigger_source("CHAN2")
        scope.set_trigger_level_v(0.25)
        scope.set_trigger_slope("falling")
        scope.set_trigger_holdoff_s(1e-6)
        scope.force_trigger()
        scope.set_acquire_mode("peak")
        scope.set_acquire_averages(16)
        scope.run()
        scope.stop()
    assert "using generic SCPI" not in caplog.text
    assert bench.events == [
        "CHAN1:SWIT ON", "CHAN2:PROB VAL,10", "CHAN1:BWL 20M", "CHAN1:IMP FIFT", "TIM:DEL -0.001", "TRIG:MODE SING",
        "TRIG:TYPE EDGE", "TRIG:EDGE:SOUR C2", "TRIG:TYPE EDGE", "TRIG:EDGE:LEV 0.25", "TRIG:TYPE EDGE",
        "TRIG:EDGE:SLOP FALL", "TRIG:TYPE EDGE", "TRIG:EDGE:HOLD TIME", "TRIG:EDGE:HLDT 1e-06", "TRIG:MODE FTRIG",
        "ACQ:TYPE PEAK", "ACQ:TYPE AVER,16", "TRIG:RUN", "TRIG:STOP",
    ]


def test_modern_siglent_refusals_and_replies() -> None:
    for call in (lambda s: s.set_record_length(1000), lambda s: s.set_acquire_mode("hres")):
        _refuses_on("siglent-sds5000x", call)
    scope, _ = _scope(
        "siglent-sds5000x",
        {"ACQ:MDEP?": "1.25M", "CHAN1:BWL?": "200M", "CHAN2:BWL?": "FULL", "CHAN1:IMP?": "ONEMeg", "CHAN2:IMP?": "FIFTy"},
    )
    assert scope.get_record_length() == 1_250_000
    assert scope.get_channel_bandwidth_limit(1) is True
    assert scope.get_channel_bandwidth_limit(2) is False
    assert (scope.get_channel_impedance(1), scope.get_channel_impedance(2)) == (1e6, 50.0)
    for call in (
        lambda: scope.set_acquire_averages(10), lambda: scope.set_channel_probe_attenuation(1, 0),
        lambda: scope.set_trigger_source("CHAN5"), lambda: scope.set_channel_scale_v(5, 1.0),
    ):
        with pytest.raises((EquipmentCapabilityError, ValueError)):
            call()


def test_modern_siglent_single_acquisition_polls_the_trigger_state() -> None:
    scope, bench = _scope("siglent-sds2000x-plus", {"TRIG:STAT?": ["Ready", "Trig'd", "Stop"]})
    scope.acquire(timeout_s=2)
    assert bench.events[0] == "TRIG:MODE SING"
    assert bench.events.count("TRIG:STAT?") == 3
    scope.arm_single()
    scope.abort()
    with pytest.raises(EquipmentCapabilityError):
        scope.wait_complete(timeout_s=1)


@pytest.mark.parametrize(
    ("reply", "expected"), [("2.000E+00", 2.0), ("****", None), ("NULL", None), ("9.9E+37", None)],
)
def test_modern_siglent_measurement_selects_the_source_and_item(reply: str, expected: float | None) -> None:
    scope, bench = _scope("siglent-sds6000a", {"MEAS:SIMP:VAL? MAX": reply, "MEAS:MODE?": "ADV", "MEAS:SIMP:SOUR?": "C4"})
    with pytest.raises(EquipmentCapabilityError):
        scope.measure_vmax(2)
    _complete(scope)
    bench.events.clear()
    if expected is None:
        with pytest.raises(EquipmentResponseError):
            scope.measure_vmax(2)
    else:
        assert scope.measure_vmax(2) == expected
    assert bench.events[:5] == [
        "MEAS:MODE?", "MEAS:SIMP:SOUR?", "MEAS:MODE SIMP", "MEAS:SIMP:SOUR C2", "MEAS:SIMP:ITEM MAX,ON",
    ]
    assert bench.events[-2:] == ["MEAS:SIMP:SOUR C4", "MEAS:MODE ADV"]


def _sds_wave(tmp_path: Path, descriptor: bytes, *blocks: bytes, maxp: str = "10000000"):
    scope, bench = _scope(
        "siglent-sds7000a",
        {**_SDS_READBACK, "WAV:MAXP?": maxp, "__raw_chunks__": [_block(descriptor), *map(_block, blocks)]},
    )
    _complete(scope)
    path = tmp_path / "w.csv"
    return scope, bench, path


def _assert_transfer_settings_restored(bench: _Bench) -> None:
    index = bench.events.index("WAV:INT 0")
    assert bench.events[index : index + 3] == ["WAV:INT 0", "WAV:STAR 0", "WAV:SOUR 0"]


def _read_csv(path: Path) -> list[tuple[float, float]]:
    with path.open(newline="") as handle:
        return [(float(a), float(b)) for a, b in list(csv.reader(handle))[1:]]


def test_modern_siglent_decodes_byte_codes_with_chunked_reads(tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    codes = [0, 30, -30, 127]
    scope, bench, path = _sds_wave(tmp_path, _descriptor(), bytes(c & 0xFF for c in codes[:3]), bytes([127]), maxp="3")
    scope.save_waveform(channel=1, path=str(path))
    rows = _read_csv(path)
    assert [round(v, 6) for _, v in rows] == [-0.5, 0.5, -1.5, round(127 / 30 - 0.5, 6)]
    assert rows[0][0] == pytest.approx(2e-6 - 5e-6)  # delay - 10 divisions / 2 * tdiv
    assert rows[1][0] - rows[0][0] == pytest.approx(1e-9)
    tail = bench.events[bench.events.index("WAV:WIDT BYTE") :]
    assert tail[:7] == [
        "WAV:WIDT BYTE", "WAV:POIN 3", "WAV:STAR 0", "WAV:POIN 3", "WAV:DATA?", "WAV:STAR 3", "WAV:POIN 1",
    ]
    _assert_transfer_settings_restored(bench)


@pytest.mark.parametrize("comm_order", [0, 1])
def test_modern_siglent_decodes_word_codes_in_the_descriptor_byte_order(
    comm_order: int, tmp_path: Path, unit_runtime_context,
) -> None:
    _ = unit_runtime_context
    order = ">" if comm_order else "<"
    payload = struct.pack(f"{order}4h", 0, 300, -300, 2047)
    scope, bench, path = _sds_wave(tmp_path, _descriptor(adc_bits=12, comm_type=1, comm_order=comm_order), payload)
    scope.save_waveform(channel=1, path=str(path))
    assert [round(v, 4) for _, v in _read_csv(path)] == [-0.5, round(300 / 30 - 0.5, 4), round(-300 / 30 - 0.5, 4), round(2047 / 30 - 0.5, 4)]
    assert "WAV:WIDT WORD" in bench.events


@pytest.mark.parametrize(
    ("descriptor", "block"),
    [
        pytest.param(_descriptor(), bytes(3), id="short-block"),
        pytest.param(_descriptor(), bytes(5), id="long-block"),
        pytest.param(_descriptor(adc_bits=12), struct.pack("<4h", 0, 1, 2, 0x7FF0), id="left-aligned"),
        pytest.param(_descriptor(gain=0.2), bytes(4), id="scale-disagrees"),
        pytest.param(_descriptor(step=2), bytes(4), id="interval-two"),
        pytest.param(_descriptor(code_per_div=0.0), bytes(4), id="zero-code-per-div"),
        pytest.param(b"X" * 346, bytes(4), id="not-wavedesc"),
        pytest.param(_descriptor()[:300], bytes(4), id="short-descriptor"),
    ],
)
def test_modern_siglent_rejects_inconsistent_waveforms(descriptor: bytes, block: bytes, tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    scope, bench, path = _sds_wave(tmp_path, descriptor, block)
    with pytest.raises(EquipmentResponseError):
        scope.save_waveform(channel=1, path=str(path))
    assert not path.exists()
    _assert_transfer_settings_restored(bench)


def test_modern_siglent_waveform_needs_a_completed_capture(tmp_path: Path) -> None:
    scope, bench = _scope("siglent-sds2000x-plus")
    _refuses(lambda: scope.save_waveform(channel=1, path=str(tmp_path / "w.csv")), bench)


@pytest.mark.parametrize(
    ("suffix", "image", "command"),
    [
        (".bmp", b"BM" + (20).to_bytes(4, "little") + bytes(14), "PRIN? BMP"),
        (".png", b"\x89PNG\r\n\x1a\n" + bytes(8) + b"IEND\xaeB`\x82", "PRIN? PNG"),
    ],
)
def test_modern_siglent_screenshot_reads_the_image_to_its_end(
    suffix: str, image: bytes, command: str, unit_runtime_context,
) -> None:
    _ = unit_runtime_context
    scope, bench = _scope("siglent-sds5000x", {"__raw_chunks__": [image[:9], image[9:] + b"\n"]})
    assert scope.save_screenshot(f"captures/s{suffix}").read_bytes() == image
    assert bench.events == [command]
    truncated, _ = _scope("siglent-sds5000x", {"__raw_chunks__": [image[:-3]]})
    with pytest.raises(EquipmentResponseError):
        truncated.save_screenshot(f"captures/t{suffix}")
    wrong, _ = _scope("siglent-sds5000x", {"__raw_chunks__": [b"this is not an image at all"]})
    with pytest.raises(EquipmentResponseError):
        wrong.save_screenshot(f"captures/u{suffix}")


# --- Tektronix MDO3000 / MDO4000 / MSO/DPO4000B and the DSA71254 -------------------------------

_TEK_MDO = (
    "tektronix-mdo4000", "tektronix-mdo3012", "tektronix-mdo3014", "tektronix-mdo3022", "tektronix-mdo3024",
    "tektronix-mdo3032", "tektronix-mdo3034", "tektronix-mdo3052", "tektronix-mdo3054", "tektronix-mdo3102",
    "tektronix-mdo3104", "tektronix-mso4104b", "tektronix-mso4054b", "tektronix-dpo4034b", "tektronix-dpo4104b",
    "tektronix-mdo4104c",
)


@pytest.mark.parametrize("model", _TEK_MDO)
def test_tek_profiles_are_quiet_including_preset_and_wait_for_trigger(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope(model, {"*OPC?": "1", "TRIGger:STATE?": "TRIGGER"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.preset()
        scope.wait_for_trigger(timeout_s=1)
        scope.set_timebase_position_s(-2e-3)
    assert "using generic SCPI" not in caplog.text
    assert bench.events == [
        "*RST", "*OPC?", "TRIGger:STATE?", "HORizontal:DELay:MODe ON", "HORizontal:DELay:TIMe -0.002",
    ]


def test_tek_mdo3_channel_counts_follow_the_slug() -> None:
    two, bench = _scope("tektronix-mdo3012")
    _refuses(lambda: two.set_channel_scale_v(3, 1.0), bench)
    four, _ = _scope("tektronix-mdo3014")
    four.set_channel_scale_v(4, 1.0)
    for model, channels in (("tektronix-mdo3012", 4), ("tektronix-mdo3014", 2)):
        with pytest.raises(EquipmentCapabilityError):
            build_instrument("oscope", 1, {"model": model, "channels": channels}, _Bench())
    assert build_instrument("oscope", 1, {"model": "tektronix-mdo4000", "channels": 2}, _Bench())._channel_count == 2


@pytest.mark.parametrize(
    ("mode", "state", "ok"),
    [
        ("normal", "TRIGGER", True), ("normal", "SAVE", True), ("normal", "ARMED", False),
        ("normal", "READY", False), ("normal", "AUTO", False), ("auto", "AUTO", True), ("auto", "READY", False),
    ],
)
def test_tek_wait_for_trigger_reads_the_trigger_state(mode: str, state: str, ok: bool) -> None:
    scope, _ = _scope("tektronix-mdo4000", {"TRIGger:STATE?": state})
    scope.set_trigger_mode(mode)
    if ok:
        scope.wait_for_trigger(timeout_s=0.1)
    else:
        with pytest.raises(EquipmentTimeoutError):
            scope.wait_for_trigger(timeout_s=0.1)


def test_tek_completion_needs_a_stopped_state_and_a_counted_acquisition() -> None:
    scope, bench = _scope("tektronix-mdo3054", {"ACQuire:STATE?": ["1", "0"], "ACQuire:NUMACq?": ["0", "1"]})
    scope.acquire(timeout_s=2)
    assert bench.events[:2] == ["ACQuire:STOPAfter SEQuence", "ACQuire:STATE RUN"]
    assert bench.events.count("ACQuire:NUMACq?") == 2  # the first stopped poll saw no acquisition yet
    stopped, _ = _scope("tektronix-mdo3054", {"ACQuire:STATE?": "0", "ACQuire:NUMACq?": "0"})
    stopped.arm_single()
    with pytest.raises(EquipmentTimeoutError):
        stopped.wait_complete(timeout_s=0.1)
    stopped.abort()
    with pytest.raises(EquipmentCapabilityError):
        stopped.wait_complete(timeout_s=0.1)
    with pytest.raises(EquipmentCapabilityError):
        stopped.measure_vpp(1)


@pytest.mark.parametrize(
    ("reply", "ok"), [("1.5", 1.5), ("9.91E+37", None), ("NaN", None), ("PK2pk", None)],
)
def test_tek_measurement_needs_a_completed_capture_and_rejects_the_sentinel(reply: str, ok: float | None) -> None:
    scope, bench = _scope("tektronix-mdo4000", {"MEASUrement:IMMed:VALue?": reply})
    _refuses(lambda: scope.measure_vpp(1), bench)
    _complete(scope)
    if ok is None:
        with pytest.raises(EquipmentResponseError):
            scope.measure_vpp(1)
    else:
        assert scope.measure_vpp(1) == ok


_TEK_WAVE = {
    "HORizontal:RECOrdlength?": "4", "WFMOutpre:YUNit?": '"V"', "WFMOutpre:XINcr?": "1E-9",
    "WFMOutpre:XZEro?": "-2E-6", "WFMOutpre:YMUlt?": "0.01", "WFMOutpre:YOFf?": "0", "WFMOutpre:YZEro?": "0.5",
    "WFMOutpre:NR_Pt?": "4",
}


def _tek_wave(model: str, tmp_path: Path, block: bytes, **overrides: str):
    scope, bench = _scope(model, {**_TEK_WAVE, **overrides, "__raw__": b"#1%d" % len(block) + block + b"\n"})
    _complete(scope)
    return scope, bench, tmp_path / "w.csv"


def test_tek_waveform_reads_exactly_the_record_and_restores_the_transfer_settings(tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    scope, bench, path = _tek_wave("tektronix-mdo4000", tmp_path, bytes([0, 100, 156, 127]))
    scope.save_waveform(channel=1, path=str(path))
    assert [round(v, 4) for _, v in _read_csv(path)] == [0.5, 1.5, -0.5, 1.77]
    assert _read_csv(path)[0][0] == pytest.approx(-2e-6)
    assert "DATa:STOP 4" in bench.events and "DATa:STOP 10000000" not in bench.events
    assert bench.events[-5:] == ["DATa:STOP 0", "DATa:STARt 0", "DATa:WIDth 0", "DATa:ENCdg 0", "DATa:SOUrce 0"]


@pytest.mark.parametrize(
    ("block", "overrides"),
    [
        (bytes(3), {}),  # the old 10 percent shortfall tolerance is gone
        (bytes(5), {}),
        (bytes(4), {"WFMOutpre:YUNit?": '"A"'}),
        (bytes(4), {"WFMOutpre:XINcr?": "0"}),
        (bytes(4), {"HORizontal:RECOrdlength?": "0"}),
    ],
    ids=["short", "long", "amps", "bad-xincr", "no-record"],
)
def test_tek_waveform_rejects_inconsistent_replies(block: bytes, overrides: dict[str, str], tmp_path: Path, unit_runtime_context) -> None:
    _ = unit_runtime_context
    scope, _bench, path = _tek_wave("tektronix-mdo4000", tmp_path, block, **overrides)
    with pytest.raises((EquipmentResponseError, EquipmentCapabilityError)):
        scope.save_waveform(channel=1, path=str(path))
    assert not path.exists()


def test_dsa71254_is_a_tektronix_profile_with_a_documented_subset(unit_runtime_context, tmp_path: Path) -> None:
    _ = unit_runtime_context
    with pytest.raises(RuntimeError, match="Unsupported equipment model"):
        build_instrument("oscope", 1, {"model": "keysight-dsa71254"}, _Bench())
    for call in (
        lambda s: s.set_trigger_level_v(0.1), lambda s: s.set_record_length(1000), lambda s: s.measure_vpp(1),
        lambda s: s.preset(), lambda s: s.save_screenshot("a.png"), lambda s: s.set_channel_coupling(1, "dc"),
    ):
        _refuses_on("tektronix-dsa71254", call)
    scope, bench = _scope("tektronix-dsa71254", {"HORizontal:MODe?": "MANUAL"})
    scope.set_timebase_scale(1e-9)
    scope.set_trigger_source("CH2")
    scope.set_trigger_slope("falling")
    assert bench.events == [
        "HORizontal:MODe?", "HORizontal:SCAle 1e-09", "TRIGger:A:EDGE:SOUrce CH2", "TRIGger:A:EDGE:SLOpe FALL",
    ]
    auto, bench = _scope("tektronix-dsa71254", {"HORizontal:MODe?": "AUTO"})
    with pytest.raises(EquipmentCapabilityError):
        auto.set_timebase_scale(1e-9)
    assert bench.events == ["HORizontal:MODe?"]
    with pytest.raises(EquipmentCapabilityError):
        scope.set_trigger_source("CH5")
    envelope, _bench, path = _tek_wave("tektronix-dsa71254", tmp_path, bytes(4), **{"WFMOutpre:PT_Fmt?": "ENV"})
    with pytest.raises(EquipmentCapabilityError):
        envelope.save_waveform(channel=1, path=str(path))
    ok, _bench, path = _tek_wave("tektronix-dsa71254", tmp_path, bytes(4), **{"WFMOutpre:PT_Fmt?": "Y"})
    ok.save_waveform(channel=1, path=str(path))



# --- Keysight Infiniium and Rohde & Schwarz --------------------------------------------------------

_INFINIIUM = ("keysight-dsaz204a", "keysight-mxr104b", "keysight-mxr404b")


@pytest.mark.parametrize("model", _INFINIIUM)
def test_infiniium_commands_are_quiet_and_select_edge_triggering_first(model: str, caplog: pytest.LogCaptureFixture) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope(model)
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_channel_display(1, True)
        scope.set_channel_scale_v(1, 0.5)
        scope.set_channel_offset_v(1, 0.1)
        scope.set_timebase_scale(1e-3)
        scope.set_trigger_source("CH2")
        scope.set_trigger_slope("falling")
    assert "using generic SCPI" not in caplog.text
    assert bench.events == [
        "CHAN1:DISP ON", "CHAN1:SCAL 0.5", "CHAN1:OFFS 0.1", "TIM:SCAL 0.001",
        "TRIG:MODE EDGE", "TRIG:EDGE:SOUR CHAN2", "TRIG:MODE EDGE", "TRIG:EDGE:SLOP NEG",
    ]


@pytest.mark.parametrize("call", [
    lambda s: s.set_trigger_source("EXT"), lambda s: s.set_trigger_source("CH5"), lambda s: s.set_trigger_source("LINE"),
    lambda s: s.set_trigger_slope("either"),
])
def test_infiniium_refuses_unpinned_trigger_sources_and_slopes_before_any_io(call) -> None:
    _refuses_on("keysight-mxr104b", call)


def test_rohde_rtb_rtm_quiet_generic_commands_and_the_point_setting_is_restored(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    reset_best_effort_warnings()
    scope, bench = _scope("rohde-rtm3004", {
        "FORM?": "REAL", "CHAN1:DATA:POIN?": "DEF", "PROB1:SET:ATT:UNIT?": "V", "ACQ:STAT?": "COMP",
        "CHAN1:DATA:HEAD?": "-1,1,3,1", "CHAN1:DATA:XINC?": "1", "CHAN1:DATA:XOR?": "-1", "CHAN1:DATA?": "1,2,3",
    })
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        scope.set_channel_scale_v(1, 0.5)
        scope.set_timebase_scale(1e-3)
        scope._read_waveform_points(1)
    assert "using generic SCPI" not in caplog.text
    assert bench.events[-2:] == ["CHAN1:DATA:POIN DEF", "FORM REAL"]
    bench._responses["CHAN1:DATA?"] = "1,2"
    with pytest.raises(EquipmentResponseError):
        scope._read_waveform_points(1)
    assert bench.events[-2:] == ["CHAN1:DATA:POIN DEF", "FORM REAL"]  # also restored after a failure


def test_rohde_rte_rtp_export_switches_are_restored_even_when_the_data_is_bad() -> None:
    scope, bench = _scope("rohde-rtp164", {
        "ACQ:SEGM:STAT?": "0", "*ESR?": ["1"], "ACQ:CURR?": "1", "CHAN1:WAV1:HIST:STAT?": "0",
        "PROB1:SET:ATT:MODE?": "MAN", "PROB1:SET:ATT:UNIT?": "V", "CHAN1:WAV1:DATA:HEAD?": "0,1,3,1",
        "CHAN1:WAV1:DATA?": "1,2", "EXP:WAV:MULT?": "ON", "EXP:WAV:INCX?": "ON", "EXP:WAV:RAW?": "ON",
        "EXP:WAV:SCOP?": "CURS", "FORM?": "REAL",
    })
    scope.acquire(timeout_s=1)
    with pytest.raises(EquipmentResponseError):
        scope._read_waveform_points(1)
    assert bench.events[-5:] == ["FORM REAL", "EXP:WAV:SCOP CURS", "EXP:WAV:RAW ON", "EXP:WAV:INCX ON", "EXP:WAV:MULT ON"]


def test_only_the_generic_profile_uses_best_effort_commands() -> None:
    """Every named oscope profile sends confirmed commands or refuses; none warns."""
    best_effort = []
    for slug in registered_models("oscope"):
        if slug == "generic" or slug.startswith("digilent"):  # Digilent is not a SCPI driver
            continue
        cls = type(_scope(slug)[0])
        for name in dir(cls):
            code = getattr(getattr(cls, name), "__code__", None)
            if not name.startswith("_") and code is not None and "owner" in code.co_freevars:
                best_effort.append(f"{slug}.{name}")
    assert best_effort == []
