.. _equipment-driver-selection:

Driver selection
----------------

1. A configured nonempty ``model`` skips automatic identity-based selection.
   Choose the registered slug for the actual model.
2. With no model, the plugin queries identity and tries a matching registration
   for that equipment kind. Genesys serial devices also use a bare ``IDN?``
   probe on serial/ASRL resources.
3. A failed/unknown identity, wrong-kind match, or unregistered identified
   model falls back to the kind's generic driver. Serial kinds skip identity
   probing. GNSS uses a vendor stream probe. Relay rows probe ``state.json``
   then ``state.xml``. Other sim and HTTP transports use generic when no
   explicit model is configured. The generic driver is not proof that every
   generic command works on the instrument.

Connection/open failures can still raise; identity query failures are logged
and use generic. Fallback is not a replacement
for a working backend or resource. Inspect the resolved-model log entry before
qualifying a procedure. ``col.equipment.autoconfig`` discovers VISA ``?*INSTR``
and serial COM (Genesys bare ``IDN?`` with CR on ASRL; opt-in ``qm=True`` /
``gnss=True`` for Fluke ``QM`` and GNSS after IDN misses); review
its generated configuration before enabling outputs. Opt-in ``gpib_scan=True``
sweeps GPIB primary addresses when the board is present but enumeration is
empty. ControlByWeb WebRelay and X-410 modules are probed over HTTP on local
ARP-cache neighbors. Configure FTDI adapters manually.

On Linux, an ASRL device path and its serial symlinks are treated as the
same port. Autoconfig keeps the resource or port that first identifies the
instrument successfully.

If a working TCPIP INSTR resource is missing from VISA enumeration, pass
``subnets="192.168.0.0/24"`` to ``col.equipment.autoconfig``. To search
more than one IPv4 subnet, use ``subnets=["192.168.0.0/24", "192.168.2.0/24"]``.
The additional search defaults to addresses already in the local ARP cache
on Windows and Linux. Pass ``exhaustive=True`` to check every usable address
in the supplied subnets, including instruments absent from the cache.
Both modes check standard VXI-11
(``inst0``, TCP port 111 for the port mapper) and HiSLIP (``hislip0``,
TCP port 4880) endpoints. The same host set is also checked on TCP port 80
for ControlByWeb ``state.json`` / ``state.xml``. Default ``autoconfig()``
HTTP-probes ARP-cache neighbors on local IPv4 interface subnets even when
``subnets`` is omitted. It respects the subnet blacklist and skips IPv4
addresses already identified. Each TCP port check uses at most 200 ms, or
less if the requested probe timeout is shorter. Only instruments with a
classifiable identity are added, using the resource string that responded. Raw SCPI socket
resources, password-protected relays, HTTPS, and nonstandard HTTP ports still
require explicit configuration.

What support means
------------------

.. list-table::
   :header-rows: 1

   * - Evidence of support
     - What it establishes
   * - Physical hardware qualification
     - A specified model, firmware, options, transport, and operation were checked
       on hardware. Do not infer it from a driver registration or simulated test.
   * - Specific driver implemented
     - The driver implements a documented subset. Hardware qualification can
       still be outstanding.
   * - Generic SCPI
     - The common dialect may work; qualify each operation on the actual model.
   * - Explicitly unsupported operation
     - ``EquipmentCapabilityError``; choose an implemented path or another driver.

Representative capability matrix
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table:: Implemented subsets; physical qualification is separate
   :header-rows: 1

   * - Kind and model examples
     - Implemented path
     - Limits to check
   * - DMM: ``keysight-34410a``, ``keithley-2001``
     - Scalar function/range setup, trigger/initiate/fetch, one-shot readings.
     - No scanner or buffered acquisition in these profiles.
   * - PSU: ``keysight-e3644a``, ``keysight-n6705a``
     - Voltage/current, output, measurements, protection subsets.
     - E3644A panel range; N6705A fitted modules/channels; no digitizer/sequencing.
   * - Scope: ``tektronix-tds3034b``, ``rohde-rtb2004``
     - Single acquisition, completion, scaled voltage-waveform CSV.
     - No segmented/history or logic export; R&S scalar automatic readings absent.
   * - Spectrum: ``keysight-n9020a``
     - SA sweep, markers, dBm trace CSV, host bandwidth calculation.
     - Linear frequency sweeps; no licensed-app, IQ, or screenshot support implied.
   * - VNA: ``keysight-e5071b``, ``rohde-znle6``
     - Sweep/averaging, scalar S-parameters, actual-stimulus CSV.
     - Scalar CSV is not a full Touchstone matrix; ECal/S2P refused.
   * - RF power: ``keysight-u8487a``, ``rohde-nrp18s``
     - Average-power acquire/fetch and correction.
     - No envelope peak/gates; direct NRP requires a SCPI-capable vendor/VISA path.
   * - Load: ``chroma-63600-5``, ``teledyne-t3el150303p``
     - Static CC/CV/CP/CR and scalar readback.
     - No transient/list/parallel controls in these profiles.

See the
`inventory implementation and qualification table <https://github.com/tps01/colosseum-equipment/blob/develop/docs/equipment/inventory-rollout.md>`__
for model coverage. Scope capture, IQ export, triggering, and analyzer
applications need per-operation checks; an installed option or matching model
name does not establish those capabilities.

Autoconfig
----------

``col.equipment.autoconfig()`` scans VISA ``?*INSTR`` resources, local COM
ports, and ControlByWeb HTTP relays on local ARP neighbors, logging each
assignment as it happens. Serial ports try bare ``IDN?``
then, for Genesys, ``ADR 6`` + ``IDN?`` (default bus address) before ``*IDN?``;
VISA ASRL sessions use CR termination.
Hard ASRL open errors (for example parity) abort further baud tries on that
port. Pass ``qm=True`` / ``gnss=True`` to enable Fluke handheld ``QM`` or GNSS
vendor probes after IDN fails (both off by default). Unreachable TCPIP hosts
may still need ``blacklist=``. FTDI / digital IO adapters are
not discovered. When a config is already loaded, discovery replaces only the
equipment kinds it scans; other ``equipment`` sections (such as ``serial`` and
``jtag``) and other tables (messaging, ``io``, metadata) stay.
To review a reusable
file, pass ``export_path="config.toml"`` and inspect model, resource/port, and
assigned IDs before writing acceptance tests. An explicit config gives stable
IDs across benches and avoids accidentally selecting a different device.
