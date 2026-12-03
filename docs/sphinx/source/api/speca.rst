Bandwidth methods and annotated plots
--------------------------------------

The same analysis is available through ``rtsa.measure_bw`` and
``rtsa.measure_center_frequency_hz``. Both accept a required measurement ``key``
and the SpecA analysis options described below. Live RTSA measurements acquire
one spectrum; ``save_plot=True`` uses that same record. Passing ``trace_path``
analyzes an existing run-relative frequency/amplitude CSV without contacting
hardware. ``rtsa.measure_trace_power_at_frequency`` reads the nearest frequency
bin and accepts a loaded ``calibration`` key, evaluated at that bin's frequency.

``rtsa.save_spectrum_trace_data`` accepts ``key`` and ``save_plot=False``. It
exports the current spectrum. Use ``acquire_spectrum`` first on USB RSA.
The optional PNG uses the existing trace style, minor ticks, and scientific
notation. Bandwidth plots mark both edges; center plots mark the midpoint.

``speca.measure_bw`` and ``speca.measure_center_frequency_hz`` share the same
edge analysis. Bandwidth is the distance between the edges; center frequency
is their midpoint, not the peak frequency or a power centroid.

* The default threshold method uses a 3 dB drop when both ``method`` and
  ``threshold_db`` are omitted. An explicit ``threshold_db`` selects another
  drop below the reference power. This method interpolates in dBm. When it finds
  no crossing on one side, it uses the outermost sampled frequency on that side.
* ``method="fwhm"`` measures full width at half the peak's **linear power**,
  equivalent to a 3.0103 dB drop. It interpolates in linear power, so it can
  differ from dBm threshold interpolation on a coarsely sampled trace.
* ``method="occupied_power"`` integrates linear power over frequency and finds
  equal-tail edges enclosing ``occupied_power_pct`` (default 99). This uses
  cumulative trapezoidal integration and interpolates the cumulative curve;
  it includes all in-window power, including background noise.
* ``method="half_prominence"`` measures the dominant peak at half its prominence
  above its local baseline in linear power. This differs from FWHM when the
  peak sits on an elevated background.

For threshold analysis, ``ref_pwr_meas_method="max"`` (the default), ``"mean"``
or ``"median"`` selects the reference power from smoothed dBm samples inside
``start_hz`` / ``stop_hz``. The crossing level is that statistic minus
``threshold_db`` (or 3 dB when omitted). Mean and median are arithmetic statistics
of dBm samples, not averages in linear watts or frequency-weighted integrals.
Crossings are still searched outward from the maximum sample, so a lower
reference generally produces a wider measured band. Non-default reference
methods cannot be combined with a named bandwidth ``method``.

For example::

   col.equipment.speca.measure_bw(
       speca_id=1, start_hz=850e3, stop_hz=1150e3,
       threshold_db=6.0, ref_pwr_meas_method="median",
       save_plot=True, key="bandwidth",
   )

A named ``method`` and an explicit ``threshold_db`` are mutually exclusive.
``occupied_power_pct`` is only accepted with ``occupied_power`` and must be
strictly between 0 and 100. New methods require finite samples, an increasing
frequency axis and at least two samples inside ``start_hz`` / ``stop_hz``.
Peak methods choose the highest peak, resolving ties toward lower frequency;
flat peaks use the middle of the plateau. Missing crossings or an unmeasurable
prominence raise ``ValueError``. Choose analysis bounds that isolate the desired
waveform and include its edges; occupied-power results also depend on those bounds.

``smoothing_order`` is a moving-average half-window in samples, not a
Savitzky-Golay polynomial order. Zero disables smoothing. Threshold analysis
smooths dBm; named methods smooth linear power before analysis.

For example::

   col.equipment.speca.measure_bw(
       speca_id=1, start_hz=850e3, stop_hz=1150e3,
       method="fwhm", save_plot=True, key="bandwidth",
   )
   col.equipment.speca.measure_center_frequency_hz(
       speca_id=1, start_hz=850e3, stop_hz=1150e3,
       method="occupied_power", occupied_power_pct=99.0,
       save_plot=True, key="center_frequency",
   )

``save_plot`` defaults to false. When true, a PNG under the run's ``plots/``
directory uses the same style as ``save_trace_data``: the full source trace
in dBm against frequency in Hz. Center measurements add a black dot on the trace
at the calculated center; bandwidth measurements add two dashed vertical lines
at the calculated edges. The upper-left box displays the measured frequencies
in scientific notation. The displayed trace remains unsmoothed even when
analysis uses smoothing. Each image has a unique filename and a separate plot
evidence key with source-key, method, edges and result metadata. Numeric
measurements and their verification keys remain unchanged.

Plotting uses the same trace arrays as analysis and never triggers another
sweep. An explicit ``trace_path`` analyzes a saved CSV; otherwise the existing
driver trace-selection behavior applies, including reuse of its last saved trace.
Calibration already applied to a saved trace is preserved. Plotting does not
apply an additional correction. An error saving a requested plot fails the
measurement normally.

These methods run in host trace analysis. The separate ``measure_obw_hz`` API
queries the instrument first and falls back to host threshold interpolation.
Use ``measure_bw(method="occupied_power")`` for the percentage-based host method.

Analyzer self-alignment
-----------------------

Run ``col.equipment.speca.align_all(speca_id=...)`` on Keysight X-Series
analyzers, or ``col.equipment.rtsa.align_all(rtsa_id=...)`` on Tektronix
RSA5100B-family SCPI and direct USB RSA analyzers. These commands wait for
the instrument's result and raise on failure. Allow several minutes for SCPI
alignment. On the direct USB path, alignment stops an active acquisition
and discards cached IQ data.

``col.equipment.rtsa.preset(rtsa_id=...)`` resets the native RSA5115B and
RSA5126B and waits for reset completion. Use ``align_all`` to explicitly run
self-alignment.

Trace center frequency
----------------------

``col.equipment.speca.measure_center_frequency_hz`` measures the midpoint of
threshold crossings using the same bounds, smoothing, and trace selection as
``measure_bw``. Use ``verify_center_frequency`` to check the recorded value
against an expected frequency and tolerance.

See :doc:`/guides/masks` for mask setup and verification.


Read an existing trace
----------------------

Measure or acquire explicitly before fetching. Trace export leaves display and
acquisition settings alone. HP 8563EC native ``TDF P`` / ``TRA?`` leaves trace
A in view mode. Set dBm units before export using the panel or the documented
``AUNITS DBM;`` command. It does not initiate a sweep.
