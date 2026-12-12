RF equipment (VSG, ASG, spectrum analyzer, RTSA, VNA)
=======================================================

Colosseum exposes RF bench instruments through ``col.equipment.vsg`` (vector/signal generator),
``col.equipment.asg`` (analog signal generator), ``col.equipment.speca`` (classic spectrum analyzer),
``col.equipment.rtsa`` (real-time spectrum analyzer / IQ acquisition), and ``col.equipment.vna``.

Configure instruments in TOML (see the core configuration guide and the
complete bench files under ``examples/configs/``).
Select vendor behavior with ``model``. Per-function parameters and return types are documented in the
Python docstrings on ``colosseum_equipment.api`` modules (``vsg``, ``asg``, ``speca``, ``rtsa``, ``vna``).

Supported vendor models
-----------------------

* ``keysight-esg`` - Agilent/Keysight E4428C (analog) and E4438C (vector arb)
* ``keysight-e4407b`` - Agilent/Keysight E4407B ESA-E spectrum analyzer
* ``tektronix-rsa5100b`` - Tektronix RSA5100B / RSA6000 family RTSA (aliases
  ``tektronix-rsa5103b`` and ``tektronix-rsa6000``; configure under
  ``equipment.rtsa``). Exact models ``tektronix-rsa5115b`` and
  ``tektronix-rsa5126b`` use native spectrum commands and still provide
  ``capture_iq``.
* ``generic`` - Keysight-style SCPI for offline PyVISA-sim or compatible lab gear

Example workflows
-----------------

* CW stimulus and swept spectrum: ``examples/test_rf_sweep.py`` (uses ``config.rf.visa-sim.toml`` or hardware config)
* Vector arb and RTSA capture: ``examples/test_rf_vector_mod.py``
* Multi-VSG IQ matrix from ``parameters.toml``: ``examples/test_vsg_waveform_matrix.py``
* Offline trace plot: ``python examples/plot_trace.py outputs/<run>/traces/carrier.csv``

Offline smoke without hardware uses ``examples/configs/config.rf.visa-sim.toml``.
Hardware template: ``examples/configs/config.rf.hardware.toml.example``.
Contributor visa-sim pytest markers are documented with the package's
development and fixture notes.

Trace and capture artifacts
---------------------------

``save_trace_data`` on ``col.equipment.speca`` writes a CSV under the active output directory and registers an
artifact row. Pass ``save_plot=True`` or ``plot_path=`` for an optional PNG (``speca_trace_plot``);
matplotlib support is included in the default installation.

RTSA spectrum export uses ``save_spectrum_trace_data``; opaque IQ download uses
``save_IQ_data``. Length-mode IQ records
(center, span, acquisition bandwidth, duration) use ``col.equipment.rtsa.capture_iq``,
which decodes samples and writes ``mat`` / ``bin`` / ``iq.tar`` with
``sample_format`` ``f32``, ``i16``, or ``c64``. Models that do not implement the
call raise ``EquipmentCapabilityError``. On Tektronix RSA5100B / RSA6000 family
instruments, prefer a VISA socket resource such as
``TCPIP0::<ip>::4000::SOCKET``. Drivers override ``capture_iq`` for other RTSAs.

Capability errors
-----------------

See :doc:`/api/speca` for trace analysis and :doc:`/api/rtsa` for IQ, sample rate and controls.

An explicit RTSA workflow
-------------------------

The Tek RSA5100B/native and USB RSA paths support the following workflow.
Configure the instrument as ``equipment.rtsa`` ID 1 before running it. The first measurement acquires one spectrum and annotates its bandwidth::

    col.equipment.rtsa.set_reference_level(rtsa_id=1, level_dbm=0)
    col.equipment.rtsa.set_center_freq(rtsa_id=1, frequency_hz=1e9)
    col.equipment.rtsa.set_span(rtsa_id=1, span_hz=20e6)
    col.equipment.rtsa.set_rbw(rtsa_id=1, rbw=100e3)
    col.equipment.rtsa.measure_bw(
        rtsa_id=1, start_hz=990e6, stop_hz=1010e6,
        key="signal_bw", method="fwhm", save_plot=True,
    )
    col.equipment.rtsa.capture_iq(
        rtsa_id=1, center_hz=1e9, span_hz=20e6, bandwidth_hz=10e6,
        seconds=0.01, path="captures/big-endian.iq.tar", file_format="iq.tar",
        sample_format="i16", endianness="big", key="iq_capture",
    )

For repeatable analysis of the same record, save a trace and pass its path to all
measurements. On Tek SCPI call ``acquire`` before exporting. On USB RSA call
``acquire_spectrum`` before exporting::

    col.equipment.rtsa.save_spectrum_trace_data(
        rtsa_id=1, path="traces/signal.csv", key="signal_trace", save_plot=True,
    )
    col.equipment.rtsa.measure_center_frequency_hz(
        rtsa_id=1, start_hz=990e6, stop_hz=1010e6,
        trace_path="traces/signal.csv", key="signal_center", method="fwhm",
        save_plot=True,
    )
