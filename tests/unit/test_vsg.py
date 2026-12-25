"""VSG SCPI delegation, waveform upload transport selection, and sweep helpers."""

from __future__ import annotations

import io
import logging
import re
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import pyvisa
from colosseum_equipment.exceptions import EquipmentCapabilityError, EquipmentResponseError
from colosseum_equipment.instruments.factory import build_instrument
from colosseum_equipment.instruments.vsg.generic import GenericVSG
from colosseum_equipment.instruments.vsg.keysight_esg import KeysightESGVSG
from colosseum_equipment.transports.visa import VISATransport

from tests.support.stubs import RfStubTransport


@pytest.mark.parametrize(("enabled", "mode", "message"), [
    (True, "none", "Enabling modulation on VSG 1"),
    (True, "  oFF ", "Enabling modulation on VSG 1"),
    (True, " ", "Enabling modulation on VSG 1"),
    (True, "AM", "Enabling AM modulation on VSG 1"),
    (False, "AM", "Disabling modulation on VSG 1"),
])
def test_vsg_modulation_log_does_not_change_driver_arguments(
    unit_runtime_context, enabled, mode, message,
) -> None:
    from colosseum_equipment.api import vsg

    instrument = MagicMock()
    with (
        patch.object(vsg, "get_cached_instrument", return_value=instrument),
        patch.object(vsg._logger, "info") as info,
    ):
        vsg.set_modulation(vsg_id=1, enabled=enabled, modulation_type=mode)

    log_args = info.call_args.args
    assert log_args[0] % log_args[1:] == message
    instrument.set_modulation.assert_called_once_with(enabled, mode)


def test_generic_vsg_scpi_fallbacks_write_commands() -> None:
    transport = RfStubTransport({"*OPC?": "1"})
    inst = build_instrument("vsg", 1, {"model": "generic"}, transport)
    assert isinstance(inst, GenericVSG)

    inst.preset()
    inst.set_alc(True)
    inst.set_attenuation(10.0)
    inst.set_phase(45.0)
    inst.set_output_blanking(False)
    inst.delete_waveform("WFM1:test.bin")
    inst.play_iq("WFM1:test.bin", 1e9, -10.0, 100e6)
    inst.set_pulsegen_output(True)
    inst.pulse_source("EXT1")
    inst.freq_sweep(1e9, 2e9, 11, 0.5)
    inst.set_modulation(True, "AM")

    assert transport.written == [
        "*RST",
        "POW:ALC ON",
        "POW:ATT 10.000",
        "PHAS 45.000",
        "OUTP:BLAN OFF",
        'MMEM:DEL "WFM1:test.bin"',
        'RAD:ARB:WAV "WFM1:test.bin"',
        "FREQ:CW 1000000000.000000",
        "POW:AMPL -10.000",
        "RAD:ARB:SCLock:RATE 100000000.000000",
        "RAD:ARB:STAT ON",
        "OUTP:MOD ON",
        "PULM:STAT ON",
        "PULM:SOUR EXT1",
        "LIST:TYPE STEP",
        "FREQ:STAR 1000000000.000000",
        "FREQ:STOP 2000000000.000000",
        "SWE:POIN 11",
        "SWE:DWEL 0.500000000",
        "INIT:CONT ON",
        "SOUR:MOD:TYPE AM",
        "OUTP:MOD ON",
    ]


def test_keysight_vsg_control_commands_write_scpi() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1", "*OPC?": "1", "*OPT?": "UNJ,001"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    assert isinstance(inst, KeysightESGVSG)

    inst.pulse_source("PULSE")
    inst.pulse_source("EXT2")
    inst.toggle_multitone(True)
    inst.delete_waveform("WFM1:IQ.bin")
    inst.delete_all_waveforms()
    inst.set_multicarrier(4, 1e6)
    inst.freq_sweep(1e9, 2e9, 11, 0.5)
    inst.step_power(-20.0, -10.0, 2.0, 0.25)
    inst.set_pulse_period(0.001)
    inst.set_pulse_width(0.0001)

    assert transport.written == [
        "PULM:SOUR INT",
        "PULM:INT:FUNC SHAP PULS",
        "PULM:SOUR EXT2",
        "RAD:MTONe:ARB:STAT 1",
        'MMEM:DEL "WFM1:IQ.bin"',
        "MMEM:DEL:WFM1",
        "RAD:DMOD:ARB:SETup:MCARrier:TABLe INIT,CUSTom,4,1000000.000000",
        "INIT:CONT OFF",
        "LIST:TYPE STEP",
        "LIST:MODE AUTO",
        "FREQ:STAR 1000000000.000000",
        "FREQ:STOP 2000000000.000000",
        "LIST:DIR UP",
        "SWE:POIN 11",
        "SWE:DWEL 0.500000000",
        "POW:MODE FIX",
        "FREQ:MODE LIST",
        "LIST:TRIG:SOUR IMM",
        "TRIG:SOUR IMM",
        "INIT:CONT ON",
        "INIT:CONT OFF",
        "LIST:TYPE STEP",
        "LIST:MODE AUTO",
        "UNIT:POW DBM",
        "POW:STAR -20.000000",
        "POW:STOP -10.000000",
        "LIST:DIR UP",
        "SWE:POIN 6",
        "SWE:DWEL 0.250000000",
        "FREQ:MODE CW",
        "POW:MODE LIST",
        "LIST:TRIG:SOUR IMM",
        "TRIG:SOUR IMM",
        "INIT:CONT ON",
        "PULM:INT:PER 0.001000000",
        "PULM:INT:PWID 0.000100000",
    ]


def test_vector_esg_queries_frequency_and_power_without_a_leading_colon() -> None:
    transport = RfStubTransport(
        {
            "*IDN?": "Agilent Technologies,E4438C,1,1",
            "FREQ:CW?": "2437000000.000000",
            "POW:AMPL?": "-20.000",
            "UNIT:POW?": "DBM",
        },
    )
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    assert isinstance(inst, KeysightESGVSG)
    assert inst.measure_frequency() == pytest.approx(2.437e9)
    assert inst.measure_power_dbm() == pytest.approx(-20.0)


def test_vector_esg_output_command_is_numeric() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    assert isinstance(inst, KeysightESGVSG)
    inst.set_output(True)
    inst.set_output(False)
    assert transport.written == ["OUTP:STAT 1", "OUTP:STAT 0"]


def test_vector_esg_rejects_unprogrammed_modulation() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    assert isinstance(inst, KeysightESGVSG)
    with pytest.raises(EquipmentCapabilityError, match="WLAN"):
        inst.set_modulation(True, "WLAN")
    assert transport.written == []


def test_vector_esg_digital_mod_toggles_dm_stat() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    assert isinstance(inst, KeysightESGVSG)
    inst.set_modulation(True, "none")
    inst.set_modulation(False, "dm")
    assert transport.written == ["DM:STAT 1", "DM:STAT 0"]


def test_play_iq_writes_composite_scpi() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1", "*OPT?": "601"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    inst.play_iq("WFM1:IQ.bin", 1.5e9, -12.0, 100e6)
    assert transport.written == [
        'RAD:ARB:WAV "WFM1:IQ.bin"',
        "FREQ:CW 1500000000.000000",
        "POW:AMPL -12.000",
        "RAD:ARB:SCLock:RATE 100000000.000000",
        "RAD:ARB:STAT 1",
        "OUTP:MOD ON",
    ]


def test_keysight_esg_analog_modulation_uses_am_fm() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4428C,1,1"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    inst.set_modulation(True, "AM")
    inst.set_modulation(False)
    assert transport.written == [
        "AM:STAT ON",
        "OUTP:MOD ON",
        "AM:STAT OFF",
        "FM:STAT OFF",
        "PM:STAT OFF",
        "OUTP:MOD OFF",
    ]


def test_keysight_esg_vector_modulation_uses_dm_stat() -> None:
    transport = RfStubTransport({"*IDN?": "Agilent Technologies,E4438C,1,1"})
    inst = build_instrument("vsg", 1, {"model": "keysight-esg"}, transport)
    inst.set_modulation(True, "AM")
    assert transport.written == ["DM:STAT 1"]


def _waveform(tmp_path, payload: bytes):
    path = tmp_path / "iq.bin"
    path.write_bytes(payload)
    return path


def _esg(config: dict, transport: RfStubTransport | None = None):
    responses = {"*IDN?": "Agilent Technologies,E4438C,1,1", "*OPC?": "1", "*OPT?": "001"}
    inst_transport = transport or RfStubTransport(responses)
    if transport is not None and not transport._responses:
        transport._responses.update(responses)
    return build_instrument("vsg", 1, {"model": "keysight-esg", **config}, inst_transport), inst_transport


def _pump_ftp(store: dict):
    def _store(cmd, fp, blocksize=8192, callback=None, rest=None):
        sent = bytearray()
        while True:
            chunk = fp.read(blocksize)
            if not chunk:
                break
            sent.extend(chunk)
            if callback is not None:
                callback(chunk)
        store["cmd"] = cmd
        store["blocksize"] = blocksize
        store["sent"] = bytes(sent)

    mock_ftp = MagicMock()
    mock_ftp.__enter__.return_value = mock_ftp
    mock_ftp.storbinary.side_effect = _store
    return mock_ftp


def test_upload_waveform_tcp_binary_block(tmp_path) -> None:
    payload = b"\x00\x01\x02\x03" * 4
    waveform = _waveform(tmp_path, payload)
    transport = RfStubTransport()
    seen: dict[str, int] = {}

    @contextmanager
    def large_binary_write(nbytes: int):
        seen["nbytes"] = nbytes
        seen["chunk_size"] = nbytes
        yield

    transport.large_binary_write = large_binary_write  # type: ignore[method-assign]
    inst, transport = _esg(
        {"resource": "TCPIP0::192.168.0.10::inst0::INSTR"},
        transport,
    )
    inst.upload_waveform(str(waveform), "WFM1:IQ.bin", method="tcpip")
    assert len(transport.raw_written) == 1
    assert b'MMEM:DATA "WFM1:IQ.bin", ' in transport.raw_written[0]
    assert transport.raw_written[0].endswith(b"\n")
    assert seen["chunk_size"] == seen["nbytes"] == len(transport.raw_written[0])


def test_large_binary_write_sets_chunk_size_and_nodelay() -> None:
    transport = VISATransport.__new__(VISATransport)
    session = MagicMock()
    session.chunk_size = 20480
    session.get_visa_attribute.return_value = 0
    transport._inst = session
    transport._timeout = 5.0
    transport._resource = "TCPIP0::10.0.0.5::inst0::INSTR"
    with transport.large_binary_write(1_000_000):
        assert session.chunk_size == 1_000_000
        assert transport._timeout > 5.0
    assert session.chunk_size == 20480
    assert transport._timeout == 5.0
    session.set_visa_attribute.assert_any_call(
        pyvisa.constants.VI_ATTR_TCPIP_NODELAY,
        pyvisa.constants.VI_TRUE,
    )


def test_upload_waveform_auto_tcpip_uses_ftp(tmp_path) -> None:
    payload = b"\x00\x01\x02\x03" * 4
    waveform = _waveform(tmp_path, payload)
    inst, transport = _esg({"resource": "TCPIP0::192.168.0.10::inst0::INSTR"})
    store: dict = {}
    mock_ftp = _pump_ftp(store)
    with patch(
        "colosseum_equipment.instruments.vsg.waveform_upload.ftplib.FTP",
        return_value=mock_ftp,
    ):
        inst.upload_waveform(str(waveform), "WFM1:IQ.bin")
    assert transport.raw_written == []
    assert store["cmd"] == "STOR /USER/BBG1/WAVEFORM/IQ.bin"
    assert store["blocksize"] == 8192
    assert store["sent"] == payload
    mock_ftp.login.assert_called_once_with(user="anonymous", passwd="")


def test_ftp_progress_bar_stays_below_console_logs(tmp_path, monkeypatch) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    terminal = Terminal()
    monkeypatch.setattr("sys.stderr", terminal)
    console = logging.StreamHandler(terminal)
    console.setFormatter(logging.Formatter("%(message)s"))
    colosseum_logger = logging.getLogger("colosseum")
    colosseum_logger.addHandler(console)

    def store_with_log_between_blocks(cmd, fp, blocksize=8192, callback=None, rest=None):
        payload = fp.read()
        callback(payload[: len(payload) // 2])
        colosseum_logger.warning("device message")
        callback(payload[len(payload) // 2 :])

    mock_ftp = MagicMock()
    mock_ftp.__enter__.return_value = mock_ftp
    mock_ftp.storbinary.side_effect = store_with_log_between_blocks
    waveform = _waveform(tmp_path, b"\x00\x01\x02\x03" * 4)
    inst, _transport = _esg({"resource": "TCPIP0::192.168.0.10::inst0::INSTR"})
    try:
        with patch(
            "colosseum_equipment.instruments.vsg.waveform_upload.ftplib.FTP",
            return_value=mock_ftp,
        ):
            inst.upload_waveform(str(waveform), "WFM1:IQ.bin")
    finally:
        colosseum_logger.removeHandler(console)

    assert re.search(r"device message\n\rFTP IQ\.bin \[#{12}\.{12}\]  50\.0% 8/16", terminal.getvalue())
    assert console.emit.__func__ is logging.StreamHandler.emit


def test_upload_waveform_auto_without_ftp_host_uses_scpi(tmp_path) -> None:
    waveform = _waveform(tmp_path, b"\x00\x01\x02\x03" * 4)
    inst, transport = _esg({"resource": "GPIB::19::INSTR"})
    inst.upload_waveform(str(waveform), "WFM1:IQ.bin")
    assert len(transport.raw_written) == 1
    assert b"MMEM:DATA" in transport.raw_written[0]


def test_upload_waveform_ftp_fallback(tmp_path) -> None:
    payload = b"\x00\x01\x02\x03" * 4
    waveform = _waveform(tmp_path, payload)
    inst, _transport = _esg({"resource": "GPIB::19::INSTR", "ftp_host": "10.0.0.5"})
    store: dict = {}
    mock_ftp = _pump_ftp(store)
    with patch(
        "colosseum_equipment.instruments.vsg.waveform_upload.ftplib.FTP",
        return_value=mock_ftp,
    ):
        inst.upload_waveform(str(waveform), "WFM1:IQ.bin")
    assert store["cmd"] == "STOR /USER/BBG1/WAVEFORM/IQ.bin"
    assert store["blocksize"] == 8192
    assert store["sent"] == payload


def test_upload_method_config_selects_tcpip(tmp_path) -> None:
    waveform = _waveform(tmp_path, b"\x00\x01\x02\x03" * 4)
    inst, transport = _esg(
        {
            "resource": "TCPIP0::192.168.0.10::inst0::INSTR",
            "upload_method": "tcpip",
        },
    )
    inst.upload_waveform(str(waveform), "WFM1:IQ.bin")
    assert len(transport.raw_written) == 1
    assert b"MMEM:DATA" in transport.raw_written[0]


def test_upload_method_call_overrides_config(tmp_path) -> None:
    payload = b"\x00\x01\x02\x03" * 4
    waveform = _waveform(tmp_path, payload)
    inst, transport = _esg(
        {
            "resource": "GPIB::19::INSTR",
            "ftp_host": "10.0.0.5",
            "upload_method": "tcpip",
        },
    )
    store: dict = {}
    mock_ftp = _pump_ftp(store)
    with patch(
        "colosseum_equipment.instruments.vsg.waveform_upload.ftplib.FTP",
        return_value=mock_ftp,
    ):
        inst.upload_waveform(str(waveform), "WFM1:IQ.bin", method="ftp")
    assert transport.raw_written == []
    assert store["sent"] == payload
    assert store["blocksize"] == 8192


def test_upload_waveform_tcpip_without_write_raw_raises(tmp_path) -> None:
    waveform = _waveform(tmp_path, b"\x00\x01\x02\x03" * 4)

    class _TextOnly(RfStubTransport):
        write_raw = None  # type: ignore[assignment]

    inst, _transport = _esg({"resource": "GPIB::19::INSTR"}, _TextOnly())
    with pytest.raises(EquipmentResponseError, match="write_raw"):
        inst.upload_waveform(str(waveform), "WFM1:IQ.bin", method="tcpip")


def test_upload_waveform_first_last_blanking(tmp_path) -> None:
    waveform = _waveform(tmp_path, b"\x00\x01\x02\x03" * 5)
    inst, transport = _esg({"resource": "TCPIP0::192.168.0.10::inst0::INSTR"})
    inst.upload_waveform(str(waveform), "WFM1:IQ.bin", first_last_blanking=True, method="tcpip")
    assert 'RAD:ARB:MARK:CLEAR:ALL "WFM1:IQ.bin",1' in transport.written
    assert 'RAD:ARB:MARK:SET "WFM1:IQ.bin",1,1,1,1,0' in transport.written
    assert 'RAD:ARB:MARK:SET "WFM1:IQ.bin",1,5,1,1,0' in transport.written
    assert "RAD:ARB:MDEStination:PULSe M1" in transport.written


class _Recorder(RfStubTransport):
    def __init__(self, responses: dict[str, object] | None = None) -> None:
        super().__init__(responses)
        self.queried: list[str] = []

    def query(self, data: str) -> str:
        self.queried.append(data)
        return super().query(data)


def _vsg(model: str, responses: dict[str, object] | None = None, **config: object):
    transport = _Recorder(responses)
    return build_instrument("vsg", 1, {"model": model, **config}, transport), transport


def _refuses(call, transport: _Recorder) -> None:
    written, queried = list(transport.written), list(transport.queried)
    with pytest.raises(EquipmentCapabilityError):
        call()
    assert (transport.written, transport.queried) == (written, queried)


def _gated(call, transport: _Recorder) -> None:
    """Refusal after the option probe: queries are allowed, writes are not."""
    written, raw = list(transport.written), list(transport.raw_written)
    with pytest.raises(EquipmentCapabilityError):
        call()
    assert (transport.written, transport.raw_written) == (written, raw)


def test_hp83650l_output_uses_power_state_header() -> None:
    inst, io = _vsg("keysight-83650l", {"POW:STAT?": "0"})
    inst.set_output(False)
    inst.set_output(True)
    assert inst.measure_output_state() is False
    assert io.written == ["POW:STAT OFF", "POW:STAT ON"]
    assert io.queried == ["POW:STAT?"]


def test_hp8648c_writes_explicit_headers_and_units() -> None:
    inst, io = _vsg("keysight-8648c", {"OUTP:STAT?": "1"})
    inst.set_frequency(1e9)
    inst.set_power(-10)
    inst.set_output(True)
    assert inst.measure_output_state() is True
    assert io.written == ["FREQ:CW 1000000000.000000 HZ", "POW:AMPL -10.000000 DBM", "OUTP:STAT ON"]


@pytest.mark.parametrize("model", ["keysight-83650l", "keysight-8648c", "rohde-smiq04b", "anritsu-mg3692c"])
def test_legacy_cw_confirmed_commands_are_quiet(model: str, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    from colosseum_equipment.instruments.registry import reset_best_effort_warnings

    reset_best_effort_warnings()
    inst, _io = _vsg(model, {"*OPC?": "1"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_frequency(1e9)
        inst.set_output(False)
        inst.preset()
        inst.wait_complete()
    assert "using generic SCPI" not in caplog.text

_AUDITED_VSG_SLUGS = [
    "rigol-dsg3030", "rigol-dsg3060", "rigol-dsg3060b", "rigol-dsg3136b", "rigol-dsg800", "rigol-dsg5000",
    "siglent-ssg3000x", "siglent-ssg5000x", "siglent-ssg6000a",
    "keysight-n5166b", "keysight-n5171b", "keysight-n5172b", "keysight-esg",
]


@pytest.mark.parametrize("model", _AUDITED_VSG_SLUGS)
def test_audited_vsg_core_commands_are_quiet(model: str, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    from colosseum_equipment.instruments.registry import reset_best_effort_warnings

    reset_best_effort_warnings()
    inst, _io = _vsg(model, {"*OPC?": "1", "UNIT:POW?": "DBM"})
    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        inst.set_frequency(1e9)
        inst.set_power(-10)
        inst.set_output(False)
        inst.measure_frequency()
        inst.measure_power_dbm()
        inst.measure_output_state()
        inst.preset()
        inst.wait_complete()
    assert "using generic SCPI" not in caplog.text.replace("rigol-dsg3060b has no exact", "")


def test_rigol_core_uses_native_headers_and_no_opc() -> None:
    inst, io = _vsg("rigol-dsg3030", {"FREQ?": "1e9", "LEV?": "-10", "OUTP:STAT?": "1"})
    inst.set_frequency(1e9)
    inst.set_power(-10)
    inst.set_output(True)
    assert (inst.measure_frequency(), inst.measure_power_dbm(), inst.measure_output_state()) == (1e9, -10.0, True)
    inst.preset()
    assert io.written == ["FREQ 1000000000.000000HZ", "LEV -10.00", "OUTP:STAT ON", "SYST:PRES", "*WAI"]
    assert "*OPC?" not in io.queried
    assert io.queried[-1] == "FREQ?"


@pytest.mark.parametrize("model", ["rigol-dsg800", "rigol-dsg3136b"])
def test_rigol_guides_without_wai_preset_and_sync_with_documented_commands_only(model: str) -> None:
    inst, io = _vsg(model, {"FREQ?": "1e9"})
    inst.preset()
    inst.wait_complete()
    assert io.written == ["SYST:PRES"]
    assert io.queried == ["FREQ?", "FREQ?"]


def test_rigol_pulse_and_sources() -> None:
    inst, io = _vsg("rigol-dsg3030")
    inst.set_pulsemod_output(True)
    inst.set_pulsegen_output(True)
    inst.set_pulse_period(0.001)
    inst.set_pulse_width(0.0001)
    inst.pulse_source("PULSE")
    inst.pulse_source("EXT1")
    assert io.written == [
        "PULM:STAT ON", "PULM:OUT:STAT ON", "PULM:PER 0.001000000", "PULM:WIDT 0.000100000",
        "PULM:SOUR INT", "PULM:SOUR EXT",
    ]
    for source in ("SQUARE", "EXT2"):
        with pytest.raises(ValueError, match="pulse source"):
            inst.pulse_source(source)
    assert len(io.written) == 6


def test_rigol_step_sweep_and_list_use_native_sequence() -> None:
    inst, io = _vsg("rigol-dsg3030", {"SWE:LIST:CPOint?": "3"}, list_dwell_s=0.01)
    inst.freq_sweep(1e9, 2e9, 11, 0.5)
    assert io.written == [
        "SWE:TYPE STEP", "SWE:STEP:SPAC LIN", "SWE:STEP:STAR:FREQ 1000000000.000000HZ",
        "SWE:STEP:STOP:FREQ 2000000000.000000HZ", "SWE:DIR FWD", "SWE:STEP:POIN 11",
        "SWE:STEP:DWEL 0.500000000", "SWE:MODE CONT", "SWE:SWE:TRIG:TYPE AUTO", "SWE:STAT FREQ",
    ]
    io.written.clear()
    inst.configure_list([1e9, 2e9], [-10, -20])
    assert io.written == [
        "SWE:TYPE LIST", "SWE:LIST:INIT:PRES",
        "SWE:LIST:ADDL 1000000000.000000HZ,-10.00,0.010000000s",
        "SWE:LIST:ADDL 2000000000.000000HZ,-20.00,0.010000000s",
        "SWE:LIST:DEL 1", "SWE:MODE CONT", "SWE:SWE:TRIG:TYPE AUTO", "SWE:STAT LEV,FREQ",
    ]


@pytest.mark.parametrize("model", ["rigol-dsg3030", "siglent-ssg5000x"])
def test_native_list_requires_dwell_before_io(model: str) -> None:
    inst, io = _vsg(model)
    with pytest.raises(ValueError, match="list_dwell_s"):
        inst.configure_list([1e9], [-10])
    assert (io.written, io.queried) == ([], [])


def test_rigol_dsg5000_prefixes_the_configured_channel() -> None:
    idn = {"*IDN?": "Rigol Technologies,DSG5204,SN,1.0"}
    inst, io = _vsg("rigol-dsg5000", idn, rf_channel=2)
    inst.set_frequency(1e9)
    inst.set_output(True)
    inst.preset()
    assert io.written == ["RF2:FREQ 1000000000.000000HZ", "RF2:OUTP:STAT ON", "SYST:PRES", "*WAI"]
    for channel in (5, 0, True):
        with pytest.raises((EquipmentCapabilityError, ValueError)):
            _vsg("rigol-dsg5000", idn, rf_channel=channel)
    default, io = _vsg("rigol-dsg5000")
    default.set_frequency(1e9)
    assert io.written == ["RF1:FREQ 1000000000.000000HZ"]


def test_rigol_dsg5000_refuses_iq_and_level_control() -> None:
    inst, io = _vsg("rigol-dsg5000")
    for call in (lambda: inst.set_arb_state(True), lambda: inst.set_alc(True), lambda: inst.set_attenuation(5)):
        _refuses(call, io)


class _ListRecorder(_Recorder):
    """DSG5000 stand-in whose sweep list grows only for ``ADDL`` writes ``accepts`` approves."""

    def __init__(self, accepts) -> None:
        super().__init__({"*IDN?": "Rigol Technologies,DSG5204,SN,1.0"})
        self.rows = 1
        self._accepts = accepts

    def write(self, data: str) -> None:
        super().write(data)
        if "INIT:PRES" in data:
            self.rows = 1
        elif "ADDL" in data and self._accepts(data):
            self.rows += 1
        elif "LIST:DEL 1" in data:
            self.rows -= 1

    def query(self, data: str) -> str:
        if data.strip().endswith("CPOint?"):
            self.queried.append(data)
            return str(self.rows)
        return super().query(data)


def _dsg5000_list(accepts):
    transport = _ListRecorder(accepts)
    config = {"model": "rigol-dsg5000", "rf_channel": 2, "list_dwell_s": 0.01}
    return build_instrument("vsg", 1, config, transport), transport


def test_rigol_dsg5000_list_rows_use_the_leading_channel_prefix() -> None:
    inst, io = _dsg5000_list(lambda command: command.startswith("RF2:SWE:LIST:ADDL"))
    inst.configure_list([1e9, 2e9], [-10, -20])
    assert io.written == [
        "RF2:SWE:TYPE LIST", "RF2:SWE:LIST:INIT:PRES",
        "RF2:SWE:LIST:ADDL 1000000000.000000HZ,-10.00,0.010000000s",
        "RF2:SWE:LIST:ADDL 2000000000.000000HZ,-20.00,0.010000000s",
        "RF2:SWE:LIST:DEL 1", "RF2:SWE:MODE CONT", "RF2:SWE:SWE:TRIG:TYPE AUTO", "RF2:SWE:STAT LEV,FREQ",
    ]


def test_rigol_dsg5000_list_rows_fall_back_to_the_guides_addlist_example() -> None:
    inst, io = _dsg5000_list(lambda command: command.startswith("SWE:RF2:LIST:ADDL"))
    inst.configure_list([1e9, 2e9], [-10, -20])
    assert io.written[:6] == [
        "RF2:SWE:TYPE LIST", "RF2:SWE:LIST:INIT:PRES",
        "RF2:SWE:LIST:ADDL 1000000000.000000HZ,-10.00,0.010000000s",
        "SWE:RF2:LIST:ADDL 1000000000.000000HZ,-10.00,0.010000000s",
        "SWE:RF2:LIST:ADDL 2000000000.000000HZ,-20.00,0.010000000s",
        "RF2:SWE:LIST:DEL 1",
    ]


def test_rigol_dsg5000_list_rows_raise_when_no_form_changes_the_list() -> None:
    inst, io = _dsg5000_list(lambda command: False)
    with pytest.raises(EquipmentResponseError, match="did not grow"):
        inst.configure_list([1e9], [-10])
    assert sum("ADDL" in command for command in io.written) == 2


def test_rigol_dsg800_iq_gate_uses_the_model_name_without_option_query() -> None:
    plain, io = _vsg("rigol-dsg800", {"*IDN?": "Rigol Technologies,DSG830,SN,1.0"})
    _gated(lambda: plain.set_arb_state(True), io)
    assert "*OPT?" not in io.queried
    inst, io = _vsg("rigol-dsg800", {"*IDN?": "Rigol Technologies,DSG830-IQ,SN,1.0"})
    inst.set_arb_state(True)
    assert io.written == ["IQ:MOD INT", "IQ:MOD:STAT ON"]
    assert "*OPT?" not in io.queried


def test_rigol_dsg3000_iq_gate_accepts_an_option_string() -> None:
    inst, io = _vsg("rigol-dsg3030", {"*IDN?": "Rigol Technologies,DSG3030,SN,1.0", "*OPT?": "PUG,IQ-DSG3000,"})
    inst.set_arb_state(True)
    assert io.queried == ["*IDN?", "*OPT?"]


def test_rigol_iq_gate_and_download(tmp_path) -> None:
    samples = np.array([[n, -n] for n in range(1, 7)], dtype="<i2")
    path = tmp_path / "iq.bin"
    path.write_bytes(samples.tobytes())
    plain, io = _vsg("rigol-dsg3030", {"*IDN?": "Rigol Technologies,DSG3030,SN,1.0"})
    _gated(lambda: plain.upload_waveform(str(path), "wave.arb"), io)
    _gated(lambda: plain.set_arb_state(True), io)
    inst, io = _vsg("rigol-dsg3030", {"*IDN?": "Rigol Technologies,DSG3030-IQ,SN,1.0"})
    inst.upload_waveform(str(path), "wave.arb")
    inst.set_arb_sample_clock(10e6)
    inst.set_arb_state(True)
    inst.set_arb_trigger_source("bus")
    inst.arm_arb_trigger()
    assert io.written == [
        "MMEM:DATA:IQ wave.arb,0,3,#9000000015,1,-1,2,-2,3,-3",
        "MMEM:DATA:IQ wave.arb,2,3,#9000000015,4,-4,5,-5,6,-6",
        "IQ:SAMP 10000000.000000", "IQ:MOD INT", "IQ:MOD:STAT ON", "IQ:TRIG:MOD BUS", "*TRG",
    ]
    for call in (lambda: inst.select_waveform("wave.arb"), lambda: inst.play_iq("wave.arb", 1e9, -10, 1e6)):
        _refuses(call, io)


def test_rigol_dsg3000b_has_no_download_and_gates_on_iq_suffix(tmp_path) -> None:
    path = tmp_path / "iq.bin"
    path.write_bytes(b"\x01\x00\x02\x00" * 4)
    inst, io = _vsg("rigol-dsg3136b", {"*IDN?": "Rigol Technologies,DSG3136B-IQ,SN,1.0"})
    inst.set_arb_state(True)
    _refuses(lambda: inst.upload_waveform(str(path), "wave.arb"), io)
    bare, io = _vsg("rigol-dsg3136b", {"*IDN?": "Rigol Technologies,DSG3136B,SN,1.0"})
    _gated(lambda: bare.set_arb_state(True), io)


def test_rigol_dsg3060b_warns_once_at_construction(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    with caplog.at_level(logging.WARNING, logger="colosseum.equipment"):
        _vsg("rigol-dsg3060b")
    assert caplog.text.count("no exact programming guide") == 1


def test_rigol_phase_and_level_control_follow_the_guides() -> None:
    inst, io = _vsg("rigol-dsg3030")
    inst.set_phase(45)
    inst.set_alc(True)
    inst.set_attenuation(10)
    assert io.written == ["PHAS 45.000", "LEV:ALC:MODE ON", "LEV:ATT:MODE FIX", "LEV:ATT 10DB"]
    _refuses(lambda: _vsg("rigol-dsg800")[0].set_phase(1), _vsg("rigol-dsg800")[1])
    with pytest.raises(ValueError, match="attenuation"):
        inst.set_attenuation(7)


def test_rigol_modulation_uses_type_switches() -> None:
    inst, io = _vsg("rigol-dsg3030", {"*IDN?": "Rigol Technologies,DSG3030-IQ,SN,1.0"})
    inst.set_modulation(True, "AM")
    inst.set_modulation(False, "none")
    inst.set_modulation(True, "DM")
    assert io.written == ["AM:STAT ON", "MOD:STAT ON", "MOD:STAT OFF", "IQ:MOD:STAT ON"]


def test_siglent_core_and_modulation_headers() -> None:
    inst, io = _vsg("siglent-ssg3000x", {"*OPC?": "1"})
    inst.set_frequency(1e9)
    inst.set_power(-10)
    inst.set_output(True)
    inst.set_alc(False)
    inst.set_phase(5)
    inst.set_modulation(True, "FM")
    inst.preset()
    assert io.written == [
        "FREQ 1000000000.000000HZ", "POW:AMPL -10.000DBM", "OUTP:STAT ON", "POW:ALC OFF", "PHAS 5.000",
        "FM:STAT ON", "OUTP:MOD ON", "*RST",
    ]
    assert io.queried == ["*OPC?"]


def test_siglent_ssg6000a_refuses_phase() -> None:
    inst, io = _vsg("siglent-ssg6000a")
    _refuses(lambda: inst.set_phase(1), io)


def test_siglent_ssg3000x_refuses_every_waveform_call() -> None:
    inst, io = _vsg("siglent-ssg3000x")
    for call in (
        lambda: inst.set_arb_state(True), lambda: inst.select_waveform("a.wfm"),
        lambda: inst.upload_waveform("a.bin", "a.wfm"), lambda: inst.delete_all_waveforms(),
        lambda: inst.play_iq("a.wfm", 1e9, -10, 1e6),
    ):
        _refuses(call, io)


def test_siglent_ssg5000x_arb_subset() -> None:
    vector = {"*IDN?": "Siglent Technologies,SSG5060X-V,SN,1.0"}
    inst, io = _vsg("siglent-ssg5000x", vector)
    inst.play_iq("wave", 1e9, -10, 1e6)
    inst.set_arb_trigger_source("ext")
    inst.arm_arb_trigger()
    inst.delete_waveform("wave")
    inst.delete_all_waveforms()
    assert io.written == [
        'RAD:ARB:WAV "WFM:wave"', "FREQ 1000000000.000000HZ", "POW:AMPL -10.000DBM",
        "RAD:ARB:SCL:RATE 1000000.000000", "RAD:ARB:STAT ON", "FUNC:DM:STAT ON", "IQ:DUAL:TRIG:SOUR EXT",
        "IQ:DUAL:TRG", 'IQ:DUAL:SEGM:DEL "wave"', "IQ:DUAL:SEGM:CLE",
    ]
    assert "OUTP:MOD ON" not in io.written
    assert "*OPT?" not in io.queried
    with pytest.raises(ValueError, match="ARB clock"):
        inst.set_arb_sample_clock(300e6)


def test_siglent_arb_gate_uses_only_the_vector_model_name() -> None:
    plain, io = _vsg("siglent-ssg5000x", {"*IDN?": "Siglent Technologies,SSG5060X,SN,1.0", "*OPT?": "ARB"})
    for call in (lambda: plain.set_arb_state(True), lambda: plain.delete_all_waveforms()):
        _gated(call, io)
    assert "*OPT?" not in io.queried


def test_siglent_upload_sends_wdbin_samples_with_memory_data(tmp_path) -> None:
    path = tmp_path / "iq.bin"
    path.write_bytes(b"\x01\x00\x02\x00" * 2)
    inst, io = _vsg("siglent-ssg5000x", {"*IDN?": "Siglent Technologies,SSG5060X-V,SN,1.0", "*OPC?": "1"})
    inst.upload_waveform(str(path), "wave.WDbin")
    assert io.raw_written == [b'MMEM:DATA "wave.WDbin", #18\x01\x00\x02\x00\x01\x00\x02\x00\n']
    inst.select_waveform("wave.WDbin")
    assert io.written[-1] == 'RAD:ARB:WAV "WFM:wave.WDbin"'
    with pytest.raises(ValueError, match="WDbin"):
        inst.upload_waveform(str(path), "wave.arb")
    with pytest.raises(ValueError, match="method"):
        inst.upload_waveform(str(path), "wave.WDbin", method="ftp")
    _refuses(lambda: inst.upload_waveform(str(path), "wave.WDbin", first_last_blanking=True), io)
    plain, io = _vsg("siglent-ssg5000x", {"*IDN?": "Siglent Technologies,SSG5060X,SN,1.0"})
    _gated(lambda: plain.upload_waveform(str(path), "wave.WDbin"), io)


def test_siglent_ssg6000a_vector_parts_play_by_file_path() -> None:
    vector = {"*IDN?": "Siglent Technologies,SSG6082A-V,SN,1.0"}
    inst, io = _vsg("siglent-ssg6000a", vector)
    inst.play_iq("Local/iq_wave/SINE_WAVE.ARB", 1e9, -10, 1.25e9)
    inst.set_arb_trigger_source("bus")
    inst.arm_arb_trigger()
    assert io.written == [
        'RAD:ARB:WAV "Local/iq_wave/SINE_WAVE.ARB"', "FREQ 1000000000.000000HZ", "POW:AMPL -10.000DBM",
        "RAD:ARB:SCL:RATE 1250000000.000000", "RAD:ARB:STAT ON", "FUNC:DM:STAT ON",
        "IQ:DUAL:TRIG:SOUR BUS", "IQ:DUAL:TRG",
    ]
    inst.select_waveform("plain.ARB")
    assert io.written[-1] == 'RAD:ARB:WAV "plain.ARB"'
    for call in (lambda: inst.delete_waveform("a"), lambda: inst.delete_all_waveforms()):
        _refuses(call, io)
    scalar, io = _vsg("siglent-ssg6000a", {"*IDN?": "Siglent Technologies,SSG6082A,SN,1.0"})
    _gated(lambda: scalar.set_arb_state(True), io)


def test_x_series_option_tables_gate_arb_and_modulation() -> None:
    analog, io = _vsg("keysight-n5171b", {"*OPT?": "653,UNT,UNW"})
    for call in (
        lambda: analog.set_arb_state(True), lambda: analog.arm_arb_trigger(),
        lambda: analog.delete_all_waveforms(),
    ):
        _refuses(call, io)
    analog.set_modulation(True, "AM")
    analog.set_pulsemod_output(True)
    assert io.written == ["AM:STAT ON", "OUTP:MOD ON", "PULM:STAT ON"]
    for model, installed in (("keysight-n5171b", "UNU"), ("keysight-n5172b", "UNW"), ("keysight-n5166b", "UNW")):
        pulse, io = _vsg(model, {"*OPT?": installed})
        pulse.set_pulsemod_output(True)
        assert io.written == ["PULM:STAT ON"]
    for model in ("keysight-n5171b", "keysight-n5172b", "keysight-n5166b"):
        stripped, io = _vsg(model, {"*OPT?": "653"})
        _gated(lambda stripped=stripped: stripped.set_modulation(True, "FM"), io)
        _gated(lambda stripped=stripped: stripped.set_pulsemod_output(True), io)
    vector, io = _vsg("keysight-n5172b", {"*OPT?": "653"})
    vector.arm_arb_trigger()
    vector.set_arb_sample_clock(1e6)
    assert io.written == ["*TRG", "RAD:ARB:SCL:RATE 1000000.000000"]
    bare, io = _vsg("keysight-n5166b", {"*OPT?": "UNT"})
    _gated(lambda: bare.set_arb_state(True), io)
    bare.set_modulation(False)
    assert io.written == ["OUTP:MOD OFF"]


def test_x_series_waveform_upload_preserves_file_bytes(tmp_path) -> None:
    path = tmp_path / "iq.bin"
    payload = b"\x01\x00\x02\x00" * 2
    path.write_bytes(payload)
    inst, io = _vsg("keysight-n5172b", {"*OPT?": "655", "*OPC?": "1"})
    inst.upload_waveform(str(path), "WFM1:IQ.bin", method="tcpip")
    assert io.raw_written == [b'MMEM:DATA "WFM1:IQ.bin", #18' + payload + b"\n"]


def test_esg_reference_and_arb_gates() -> None:
    vector = {"*IDN?": "Agilent Technologies,E4438C,1,1"}
    inst, io = _vsg("keysight-esg", {**vector, "*OPT?": "001"})
    inst.set_ref_source("EXT")
    inst.set_ref_source("INT")
    inst.set_arb_trigger_source("key")
    inst.arm_arb_trigger()
    inst.set_arb_sample_clock(1e6)
    assert io.written == [
        "ROSC:SOUR:AUTO ON", "ROSC:SOUR:AUTO OFF", "RAD:ARB:TRIG:SOUR KEY", "*TRG", "RAD:ARB:SCL:RATE 1000000.000000",
    ]
    for call in (lambda: inst.get_ref_locked(), lambda: inst.set_arb_marker_enable(1, True),
                 lambda: inst.set_arb_marker_position(1, 5)):
        _refuses(call, io)
    unj, io = _vsg("keysight-esg", {**vector, "*OPT?": "UNJ,001"})
    _gated(lambda: unj.set_ref_source("EXT"), io)
    no_options, io = _vsg("keysight-esg", {**vector, "*OPT?": "0"})
    _gated(lambda: no_options.arm_arb_trigger(), io)
    analog, io = _vsg("keysight-esg", {"*IDN?": "Agilent Technologies,E4428C,1,1", "*OPT?": "001"})
    _refuses(lambda: analog.set_arb_sample_clock(1e6), io)

def test_esg_step_sweep_accepts_the_reference_point_range() -> None:
    inst, io = _vsg("keysight-esg", {"*IDN?": "Agilent Technologies,E4438C,1,1"})
    inst.freq_sweep(1e9, 2e9, 65535, 0.001)
    assert "SWE:POIN 65535" in io.written
    for points in (1, 65536):
        with pytest.raises(ValueError, match="2..65535"):
            inst.freq_sweep(1e9, 2e9, points, 0.001)
    with pytest.raises(ValueError, match="1601"):
        inst.configure_list([1e9] * 1602)
