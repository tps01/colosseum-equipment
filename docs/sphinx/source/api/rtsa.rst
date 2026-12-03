IQ sample rate
~~~~~~~~~~~~~~

Use ``col.equipment.rtsa.set_sample_rate(rtsa_id=1, sample_rate_hz=1e6)``
to set a finite, positive IQ rate in samples per second. ``rtsa_id="all"``
broadcasts to configured RTSAs; ``key=`` supports parameter-file overrides.
Signal Hound BB60C/SM200C Spike drivers support this operation through
``SENS:ZS:CAP:SRAT``. Their optional ``sample_rate_hz`` bench configuration
uses the same setter. Set the rate before a sample count when the driver
derives acquisition duration from count and rate.

Other current drivers raise ``EquipmentCapabilityError`` rather than send
an unverified command. Tektronix IQ rates follow acquisition bandwidth;
this setter does not adjust bandwidth. USB RSA ``sample_rate_hz`` configuration
remains a check against the bandwidth-derived rate. Unsupported SCPI drivers
now reject that configuration field rather than silently ignoring it.
``capture_iq`` and export sample formats are unchanged.

Use ``measure_sample_rate`` to read and record the IQ rate in samples per
second. Tek SCPI models with decoded IQ capture read the header of the first
record in the completed acquisition, matching ``capture_iq``. USB RSA and
Spike read back the instrument's current IQ rate. For an uploaded waveform
corresponding to the current acquisition, pass the rate to VSG playback::

    rate = col.equipment.rtsa.measure_sample_rate(rtsa_id=1, key="iq_rate")
    col.equipment.vsg.play_iq(
        vsg_id=1, filename="WFM1:IQ.bin", center_freq_hz=1e9,
        amplitude_dbm=-10, sample_clock_hz=rate,
    )

For a previously saved waveform, use its recorded ``sample_rate_hz``. For
example, ``capture_iq`` returns it in the capture metadata.

Explicitly refused operations raise ``EquipmentCapabilityError``. Inherited
generic methods may instead send best-effort SCPI and warn once per model
and command. A successful write does not prove hardware support; the error
queue is not checked automatically. Distinguish vendor overrides, simulator
coverage, and actual bench validation. See the driver/capability notes for
per-model limits. Use ``col.equipment.scpi.write`` / ``query`` with exactly
one instrument ``*_id`` for manual-backed bespoke SCPI.

RTSA bandwidth and front-end controls
-------------------------------------

Use ``set_rbw(rbw=...)`` for spectrum resolution bandwidth and
``set_iq_bandwidth(bandwidth_hz=...)`` for IQ acquisition bandwidth. The existing
``set_bandwidth`` keeps its historical meaning: RBW on generic and Tek drivers,
IQ IF bandwidth on Spike. An IQ bandwidth change may change the actual sample
rate; it does not make independent ``set_sample_rate`` control available.

RF controls use ``set_reference_level(level_dbm=...)``,
``set_attenuation_db(attenuation_db=...)``, ``set_auto_attenuation(enabled=...)``,
and ``toggle_preamp(enabled=...)``. These commands support ``rtsa_id="all"`` and
parameter-file overrides. Disable automatic attenuation before selecting manual
attenuation. Tek SCPI uses the instrument's signed attenuation value; USB RSA
accepts an attenuation magnitude and sends the API's negative-dB value. Rigol and
Siglent accept positive attenuation in dB. Preamp operation requires the relevant
installed hardware option. Unsupported controls raise ``EquipmentCapabilityError``.

The ``position_dbm`` argument to ``set_trigger_position()`` takes a percentage
on USB RSA and Spike. Other models use their native trigger-position units.

.. list-table:: RTSA implementation support (manual-backed, hardware qualification pending)
   :header-rows: 1
   :widths: 28 22 18 20 12

   * - Driver family
     - Front end
     - IQ bandwidth
     - Live spectrum / decoded IQ capture
     - Independent sample rate
   * - Tek RSA5100B/RSA6000 family
     - All four controls; preamp option required
     - Yes
     - Yes / Yes
     - No
   * - Tek RSA5115B/RSA5126B native
     - All four controls; preamp option required
     - Yes
     - Yes / Yes
     - No
   * - Tek RSA6114A native
     - All four controls; preamp option required
     - Yes
     - Yes / No
     - No
   * - USB RSA306/RSA306B
     - Reference level only
     - Yes
     - Yes / Yes
     - No
   * - USB RSA503A/507A/603A/607A
     - All four controls
     - Yes
     - Yes / Yes
     - No
   * - Signal Hound BB60C/SM200C Spike
     - Reference level only in zero-span mode
     - Yes
     - No / No (use existing finite IQ download)
     - Yes
   * - Rigol RSA5032/RSA5065; Siglent SSA3032X-R/SSA3075X-R
     - All four controls
     - Not implemented
     - No / No
     - No
   * - Other catalog and generic models
     - Not verified; new RF controls refuse operation
     - Not implemented
     - No / No
     - No

Existing inherited commands on unverified catalog models retain their documented
best-effort status. The new controls do not establish verified support for the
rest of those drivers. Explicit CSV analysis works without live spectrum support.

Command references:
`Tek RSA5100B programmer manual <https://download.tek.com/manual/RSA5100B-Series-Real-Time-Spectrum-Analyzers-Programmer-Manual-077090103.pdf>`_,
`Tek USB RSA API reference <https://download.tek.com/manual/RSA300-500-600-Series-Spectrum-Analyzers-API-Programming-Reference-077103104.pdf>`_,
`Spike SCPI reference <https://signalhound.com/sigdownloads/Spike/docs/html/scpi_programming.html>`_,
`Rigol RSA5000 programming guide <https://www.rigol.com/dam/global/downloads/brochures/en/program-guide/spectrum-analyzers/RSA5000_ProgrammingGuide_EN.pdf>`_,
and the SSA3000X-R programming guide from
`Siglent document downloads <https://siglentna.com/resources/documents/spectrum-analyzers/>`_.

Decoded IQ byte order
---------------------

``rtsa.capture_iq(..., endianness="little")`` preserves the default byte order.
Use ``endianness="big"`` for big-endian ``bin`` and ``iq.tar`` output with any
supported ``sample_format`` (``f32``, ``i16``, or ``c64``). Binary metadata records
``endianness``; IQ archives include it in ``metadata.json``. Int16 samples retain
peak scaling and interleaved I/Q order. To create an int16 stream that MATLAB
can read with ``ieee-be``, use ``file_format="bin", sample_format="i16",
endianness="big"``. The option controls the saved encoding.

MATLAB files store complex samples directly; requesting big-endian export for
``file_format="mat"`` is rejected. ``save_IQ_data`` retains each driver's existing
opaque or decoded download format. The VSG loader retains its little-endian
contract; big-endian captures require conversion before upload.

See :doc:`/api/speca` for shared bandwidth analysis and :doc:`/guides/rf_equipment` for an end-to-end capture.


USB RSA application setup
-------------------------

Select the intended instrument application before using the API. Native USB
RSA connections do not preset on open. Configure and acquire a spectrum before
export, and respect the configured native IQ bandwidth and record limits.
