Bench instruments (``col.equipment``)
=====================================

Configure bench instruments, issue low-level commands, and collect measurement evidence.
See :doc:`/config_instruments` for instrument settings.

.. _equipment-native-adapters:

Native protocol adapters
------------------------

These paths require an explicit model. See
``examples/configs/config.native-protocols.toml`` for complete bench rows.

* **Original B&K 8500** (``bk-8500``): COM/ASRL at the configured baud rate
  (default 9600, 8N1). The adapter disables serial terminators and exchanges
  checksummed 26-byte packets. ``device_address`` defaults to 0 (range 0–254).
  Static CC/CV/CP/CR, setpoints, input switching, voltage/current/power/state
  readback, derived resistance and short-function selection are implemented.
  Construction selects remote control without enabling the input. Transient/list,
  protection, slew and preset operations refuse before I/O; 8500B is not covered.
* **Mini-Circuits RCM/ZTM** (``minicircuits-rcm-ztm``): use ``driver="http"``,
  ``driver="minicircuits-telnet"`` or ``driver="minicircuits-usb"``. Configure
  ``block`` (1–99), a default ``channel`` (or ``path``), and
  ``channels_per_block`` (4 by default, or 8 for RS8DAT). A row addresses one
  installed block, not an inferred mesh path. Set/read replies must match that
  block. Rejected or clamped attenuation raises an error; status 2 means the rack
  has already set its maximum rather than the requested value. Range/step getters
  require ``min_attenuation_db``, ``max_attenuation_db`` and ``step_db`` from the
  installed module's specification. Fractional block/channel values are refused;
  they are never rounded to another physical path. Rack-wide preset remains
  unsupported. These adapters do not issue address-assignment commands or infer
  mesh paths from endpoint numbers.
* **Tektronix USB RSA306/306B/503A/507A/603A/607A**: use ``driver="rsa-api"``.
  Install the matching Tektronix RSA API runtime separately and set
  ``rsa_api_library`` to its absolute library path. The default is
  ``C:/Tektronix/RSA_API/lib/x64/RSA_API.dll``. No vendor runtime is included in
  the wheel. ``resource`` is the exact serial number; ``"auto"`` is accepted only
  with one device connected. The reported model must match the configured model.
  One native device context may be open per process; use separate processes for
  multiple devices. Close SignalVu-PC before claiming a device through this API.

USB RSA ``run``/``wait_complete``/``acquire`` capture finite IQ blocks.
``iq_bandwidth_hz`` (default 40 MHz) determines the actual IQ sample rate;
``num_samples`` defaults to 1024 and is checked against the runtime's current
limit. ``sample_rate_hz``, if supplied, must match the resulting rate. ``span``
and ``rbw`` configure spectrum span and resolution bandwidth; they do not set
IQ sample rate. ``capture_iq`` configures the requested spectrum span and IQ
bandwidth separately and calculates record length from the actual rate. Immediate,
external and IF-power triggers are implemented; trigger position is 1–99 percent
through the ``position_dbm`` argument. Continuous streaming,
DPX and peak-marker control are outside this subset.

Completed IQ records are retained for export without reacquisition; configuration
changes, aborts, failed captures and timeouts invalidate them. Short records,
nonfinite data and acquisition status flags (including overrange/USB transfer
errors) refuse export. ``save_IQ_data`` retains the established interleaved
little-endian float64 layout. ``capture_iq`` uses the shared f32/i16/c64 encodings
and bin/MAT/iq.tar containers. Metadata records the actual sample rate/bandwidth
and native timestamp ticks without claiming those ticks are UTC. Spectrum CSV
exports acquire trace 1 in dBm and use the actual frequency grid returned by the API.

These paths have manual-backed recording/ABI tests, not physical hardware
qualification. Runtime, firmware, sensor settling and installed rack topology
still need validation on the bench.
