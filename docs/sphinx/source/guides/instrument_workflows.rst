Instrument acquisition recipes
==============================

These recipes show how configuration, acquisition, readback, acceptance and
export fit together. The runnable simulator procedures are
``examples/test_power_rails.py``, ``test_rf_sweep.py``, ``test_rf_vector_mod.py``,
and ``test_vsg_waveform_matrix.py``.
Run from the repository root with their documented config files. Simulator
fixtures establish command flow and known responses, not hardware support or
instrument accuracy.

The other fragments below are **live-bench recipes**. Put the selected fragment
inside ``main``. Create ``config.toml`` with the matching instrument rows and
replace example resources/limits with your bench values.

CLI path (``colosseum run recipe.py -g config.toml`` loads config; omit
``load_config`` / ``endex``)::

   import colosseum as col

   def main() -> None:
       # Insert one recipe here.
       pass

Direct-Python path (script loads config and finalizes)::

   import colosseum as col

   def main() -> None:
       col.config.load_config("config.toml")
       # Insert one recipe here.

   if __name__ == "__main__":
       main()
       col.endex()

Each kind has its own integer ``<kind>_id``; the examples use 1. A typical VISA
row is::

   [equipment.dmm]
   dmm_id = 1
   resource = "TCPIP0::192.0.2.10::inst0::INSTR"
   model = "keysight-edu34450a"

Use the matching table/id/model for each recipe. The driver/capability notes
list aliases and model limitations. A catalog slug can inherit generic SCPI;
it does not establish support for every method. Vendor overrides and explicit
refusals take priority. Review the instrument's supported commands before use.

PSU and DMM: setpoint versus measured rail
------------------------------------------

The complete offline acceptance script includes required and optional checks::

   colosseum run examples/test_power_rails.py -g examples/configs/config.sim.toml

It deliberately records one optional FAIL on a valid DMM acquisition and exits
0 when required checks pass. Inspect ``summary.txt`` for the required PASS
checks, ``execution.sqlite`` for the recorded rail values, and ``debug.log``
for the attempted output-off. See :doc:`/api/dmm` and :doc:`/api/psu`.
Optional measurement and verification rules are in the
`core evidence guide <https://tps01.github.io/colosseum-core/guides/measurements_verifications.html>`__.
The generic DMM has one channel unless configured otherwise; a channel-count
setting does not create a physical scanner.

For the live example below, wire PSU output 1 to the DMM's voltage input with
the correct polarity. Confirm the DUT can tolerate the voltage/current limits.
Save **config.toml**, replacing these documentation addresses with your bench
resources::

   [equipment.psu]
   psu_id = 1
   model = "rigol-dp832"
   resource = "TCPIP0::192.0.2.20::inst0::INSTR"

   [equipment.dmm]
   dmm_id = 1
   model = "keysight-edu34450a"
   resource = "TCPIP0::192.0.2.21::inst0::INSTR"

Put the following calls inside the ``recipe.py`` scaffold above and run
``colosseum run recipe.py -g config.toml``. For an energized bench, establish
output-off behavior before connecting the DUT. The local ``finally`` attempts
output-off even if acquisition raises; suite teardown runs later and is not a
substitute. A transport failure can also prevent cleanup, so independently
confirm the output state after an interrupted run.

For a live supply with multiple outputs (for example ``rigol-dp832``), pass
``channel=`` on every operation. Programmed readback and measured output have
different meanings::

   col.equipment.psu.set_voltage(psu_id=1, channel=1, voltage=3.3)
   col.equipment.psu.set_current_limit(psu_id=1, channel=1, current=0.5)
   col.equipment.psu.set_ovp_v(psu_id=1, channel=1, voltage=3.6)
   col.equipment.psu.toggle_ovp(psu_id=1, channel=1, enabled=True)
   try:
       col.equipment.psu.set_output(psu_id=1, channel=1, enabled=True)
       col.equipment.psu.get_voltage(psu_id=1, channel=1, key="programmed")
       col.equipment.psu.measure_voltage(psu_id=1, channel=1, key="supply_output")
       col.equipment.psu.verify_voltage(key="supply_output", expected_val=3.3, tolerance=0.1)
       col.equipment.dmm.measure_voltage(dmm_id=1, channel=1, key="dut_rail")
       col.equipment.dmm.verify_voltage(key="dut_rail", expected_val=3.3, tolerance=0.1)
   finally:
       col.equipment.psu.set_output(psu_id=1, channel=1, enabled=False)

When the bench TOML lists more than one PSU and every supply should see the
same command, pass ``psu_id="all"`` (for example
``col.equipment.psu.set_output(psu_id="all", enabled=False)``). See
:doc:`/guides/api_conventions` for broadcast behavior and limits.

Read trip state with ``get_fault_status`` and clear it with
``clear_protection`` only when the bench procedure calls for it. A readback of a
setpoint alone does not establish voltage at the DUT.

Electronic load: a CC step with cleanup
---------------------------------------

Use a supported load such as ``itech-it8600`` with a wired, powered source. For
a 0.5 A step, choose current limits/protection for the DUT before engaging::

   col.equipment.eload.set_mode(eload_id=1, mode="CC", channel=1)
   col.equipment.eload.set_current(eload_id=1, current=0.5, channel=1)
   try:
       col.equipment.eload.engage(eload_id=1, channel=1)
       col.equipment.eload.measure_current(eload_id=1, channel=1, key="load_current")
       col.equipment.eload.verify_current(key="load_current", expected_val=0.5, tolerance=0.02)
       col.equipment.eload.measure_voltage(eload_id=1, channel=1, key="loaded_rail")
       col.equipment.eload.verify_voltage(key="loaded_rail", expected_val=3.3, tolerance=0.1)
   finally:
       col.equipment.eload.disengage(eload_id=1, channel=1)

Transient/list mode is a different acquisition: configure its levels, timing
and trigger first, then run it and acquire the DUT response. Steady-state
current readback alone does not characterize a transient. Protection trip/clear
and list support depend on the selected model; consult its API page.

ASG plus counter: amplitude units and input setup
-------------------------------------------------

For a ``rigol-dg822`` ASG and ``keysight-53220a`` counter, wire output 1 to
input 1. Use waveform voltage amplitude rather than RF dBm. State the load
impedance so the displayed Vpp has a clear meaning::

   col.equipment.asg.set_waveform(asg_id=1, channel=1, waveform="sine")
   col.equipment.asg.set_load_ohms(asg_id=1, channel=1, ohms=50.0)
   col.equipment.asg.set_amplitude_vpp(asg_id=1, channel=1, vpp=1.0)
   col.equipment.asg.set_offset_v(asg_id=1, channel=1, offset_v=0.0)
   col.equipment.asg.set_frequency(asg_id=1, channel=1, frequency=1e6)
   col.equipment.freqcounter.set_coupling(freqcounter_id=1, channel=1, coupling="AC")
   col.equipment.freqcounter.set_impedance(freqcounter_id=1, channel=1, ohms=50.0)
   col.equipment.freqcounter.set_trigger_level_v(freqcounter_id=1, channel=1, level_v=0.0)
   col.equipment.freqcounter.set_gate_time(freqcounter_id=1, seconds=0.1)
   try:
       col.equipment.asg.set_output(asg_id=1, channel=1, enabled=True)
       col.equipment.freqcounter.measure_frequency(freqcounter_id=1, channel=1, key="clock")
       col.equipment.freqcounter.verify_frequency(key="clock", expected_val=1e6, tolerance=10.0)
   finally:
       col.equipment.asg.set_output(asg_id=1, channel=1, enabled=False)

Do not substitute a statistical result for a single reading without configuring
the counter's statistics count/function. Input channel count, coupling and
impedance restrictions are model-specific.

SpecA, VSG and RTSA: numerical acceptance and export
----------------------------------------------------

The RF simulator bench supplies an E4438C generator, E4407B analyzer and RSA5100B::

   colosseum run examples/test_rf_sweep.py -g examples/configs/config.rf.visa-sim.toml
   colosseum run examples/test_rf_vector_mod.py -g examples/configs/config.rf.visa-sim.toml
   colosseum run examples/test_vsg_waveform_matrix.py -g examples/configs/config.vsg_waveform_matrix.toml --parameters examples/vsg_waveform_matrix/parameters.toml

An IQ upload uses the sample format expected by the VSG loader (16-bit
interleaved I/Q for the supplied ``.bin``). RTSA exported bytes have the
receiver's acquisition format; do not assume an exported file can be fed back
to a generator without conversion. Sample clock, RF reference, trigger and
analysis bandwidth are separate settings. ``save_IQ_data`` saves the capture;
``iq.tar`` includes metadata and ``bin`` is raw payload.

``test_vsg_waveform_matrix.py`` shows a reusable pack: each waveform lists
center frequencies per ``vsg_id`` in ``parameters.toml`` (``col.load_parameter``
for the matrix, ``key=`` tables for marker limits). The example config uses two
``rohde-smbv100b`` VSGs and a ``keysight-e4407b`` SpecA; edit the resources for
the bench.

For numeric acceptance on the supplied analyzer, place a marker then record
and verify its power::

   col.equipment.speca.single_sweep(speca_id=1)
   col.equipment.speca.set_marker_frequency(speca_id=1, marker=1, frequency_hz=1e9)
   col.equipment.speca.measure_marker_power(speca_id=1, marker=1, key="carrier")
   col.equipment.speca.verify_marker_power(key="carrier", expected_val=-42.5, tolerance=0.5)

The simulator's -42.5 dBm is a canned response. Channel power, ACPR and occupied
bandwidth require their corresponding instrument measurement setup; ordinary
marker power cannot substitute. Trace exporters, including E4407B, fetch existing
data without changing display, detector, trace mode, or acquisition. Use
``single_sweep`` explicitly when fresh data is required. HP 8563EC is an
exception: its native transfer leaves trace A in view mode. Select dBm amplitude
units explicitly before exporting that model. Mask setup uses the same CWD → parameters-file directory → run
directory lookup order as verification. File exports require artifacts enabled.

Path-loss calibration from a VNA sweep
--------------------------------------

Capture fixture/cable loss on a VNA (S21 or S12), then reuse it on sources and
power measurements. CSV / TXT (``frequency_hz,value`` or headerless
frequency/loss) and Touchstone ``.s2p`` are accepted. Loss is nearest-bin only;
``programmed = desired - loss_db`` and ``corrected = raw - loss_db``::

   col.equipment.vna.set_trace_parameters(vna_id=1, trace=1, parameter="S21", format="MLOG")
   col.equipment.vna.single_sweep(vna_id=1)
   col.equipment.vna.save_trace_data(vna_id=1, path="vna/s21.csv", parameter="S21")
   col.equipment.load_calibration(filename="outputs/.../vna/s21.csv", key="fixture_a")
   col.equipment.vsg.set_frequency(vsg_id=1, frequency=1e9)
   col.equipment.vsg.set_power(vsg_id=1, power_dbm=0.0, calibration="fixture_a")
   # Retune instrument power so post-cal 0 dBm is held at the new frequency:
   col.equipment.vsg.set_frequency(vsg_id=1, frequency=2e9, calibration="fixture_a")
   col.equipment.speca.save_trace_data(speca_id=1, path="traces/dut.csv", calibration="fixture_a")

``set_power(..., calibration=)`` and ``play_iq`` store the desired post-path
level (and bind the carrier for later lookups). ``set_frequency(...,
calibration=)`` on ASG/VSG requires that prior desired level. SpecA /
power-meter frequency setters only bind the lookup frequency; measure and
trace APIs subtract loss when ``calibration=`` is passed.

VNA and phase-noise results
---------------------------

A supported VNA recipe configures a trace before sweeping. For ``rohde-znb``
use the matching ``equipment.vna`` row::

   col.equipment.vna.set_start_frequency(vna_id=1, frequency_hz=1e9)
   col.equipment.vna.set_stop_frequency(vna_id=1, frequency_hz=2e9)
   col.equipment.vna.set_trace_parameters(vna_id=1, trace=1, parameter="S11", format="MLOG")
   col.equipment.vna.single_sweep(vna_id=1)
   col.equipment.vna.wait_complete(vna_id=1)
   col.equipment.vna.set_marker(vna_id=1, marker=1, frequency_hz=1.5e9, trace=1)
   col.equipment.vna.measure_marker_value(vna_id=1, marker=1, key="s11_db")
   col.equipment.vna.verify_marker_value(key="s11_db", expected_val=-20.0, tolerance=2.0)
   col.equipment.vna.save_trace_data(vna_id=1, trace=1, parameter="S11", file_format="csv", path="vna/s11.csv")

The marker is explicitly placed at 1.5 GHz before the scalar readback. The
example accepts -20 +/- 2 dB in MLOG format; tailor that limit to the DUT.
Negative S11 log magnitude and positive return loss have opposite signs.
``measure_s_parameter`` validates the existing parameter/format and returns the
peak of the existing formatted trace as one scalar. Its units depend on ``format``; it is neither a
complex S-parameter array nor automatically a value at your chosen frequency.
Use the explicit marker workflow for a frequency-specific check. Trace export
does not initiate another sweep. Freeze or complete acquisition explicitly when
trace and marker evidence must refer to one stable acquisition.
A CSV is not a calibrated Touchstone network. Record calibration kit,
reference plane and state outside the trace as appropriate. ``anritsu-541xx``
has explicit export/operation limitations; another model's sequence is not
automatically portable to it.

For ``rohde-fswp`` phase noise, configure carrier and offset interval, initiate,
wait and then read/export::

   col.equipment.phasenoiseanalyzer.set_carrier_frequency_hz(phasenoiseanalyzer_id=1, frequency_hz=1e9)
   col.equipment.phasenoiseanalyzer.set_offset_start_hz(phasenoiseanalyzer_id=1, offset_hz=100.0)
   col.equipment.phasenoiseanalyzer.set_offset_stop_hz(phasenoiseanalyzer_id=1, offset_hz=1e6)
   col.equipment.phasenoiseanalyzer.set_integration_bounds_hz(phasenoiseanalyzer_id=1, start_hz=100.0, stop_hz=1e6)
   col.equipment.phasenoiseanalyzer.initiate(phasenoiseanalyzer_id=1)
   col.equipment.phasenoiseanalyzer.wait_complete(phasenoiseanalyzer_id=1, timeout_s=120.0)
   col.equipment.phasenoiseanalyzer.measure_integrated_jitter_s(phasenoiseanalyzer_id=1, start_hz=100.0, stop_hz=1e6, key="jitter")
   col.equipment.phasenoiseanalyzer.save_trace_data(phasenoiseanalyzer_id=1, path="phase_noise/trace.csv")

Jitter is seconds integrated over a stated offset interval; spot phase noise is
dBc/Hz at an offset. Preserve those settings with evidence. An instrument/driver
that rejects explicit integration bounds cannot be assumed to have used them.

Routing, digital I/O and diagnostics
------------------------------------

Attenuator settling matters before the next RF reading::

   col.equipment.attn.set_attenuation_db(attn_id=1, channel=1, attenuation_db=10.0, settle_s=0.05)
   col.equipment.attn.measure_attenuation_db(attn_id=1, channel=1, key="attenuation")
   col.equipment.attn.verify_attenuation_db(key="attenuation", expected_val=10.0, tolerance=0.25)

Choose the channel/range/step supported by the model (for example ``adaura-r3``).
Read ``measure_min_attenuation_db``, ``measure_max_attenuation_db`` and
``measure_step_db`` when validating a sweep; do not round a requested value
silently in your test.

An RF switch path is a model-defined route, not an attenuation setting. For
``minicircuits-rc`` select a documented switch/state, settle, then
``measure_path`` and compare the normalized route text. ``set_path(path=...)``
accepts a routing string appropriate to the configured driver. Relay operations
similarly need known wiring: use ``set_relay`` / ``measure_relay`` for one
channel, ``set_all`` / ``measure_all`` for a bank, or ``pulse_relay`` for a timed
pulse. Declare bank size; a generic bank and ControlByWeb HTTP relay need not
offer the same operations. See :doc:`/api/io` for DIO pin setup, pulls and
backend restrictions, and :ref:`serial-ports` for line/block serial I/O.

For a known two-switch Mini-Circuits unit whose ``SWPORT?`` reports both A and
B states, this recipe selects A=1/B=0 and compares normalized readback (install
the Shared plugin for the text comparison)::

   col.equipment.rfswitch.set_path(rfswitch_id=1, path="A=1;B=0", wait_settle_s=0.05)
   col.equipment.rfswitch.measure_path(rfswitch_id=1, key="rf_route")
   col.shared.verify.verify_field(key="rf_route", expected_val="A=1;B=0")

For a relay with a supported channel 1, energize, read back and restore it::

   try:
       col.equipment.relay.set_relay(relay_id=1, channel=1, enabled=True)
       col.equipment.relay.measure_relay(relay_id=1, channel=1, key="relay_closed")
       col.shared.verify.verify_field(key="relay_closed", expected_val=True)
   finally:
       col.equipment.relay.set_relay(relay_id=1, channel=1, enabled=False)

See also:

* :doc:`/api/dmm` — fixed-configuration reads
* :doc:`/api/pwrmeter` — sensor calibration and fetch
* :doc:`/api/oscope` — capture and external triggering
* :doc:`/api/gnss` — GNSS freshness
* :doc:`/api/autoconfig` — discovery
