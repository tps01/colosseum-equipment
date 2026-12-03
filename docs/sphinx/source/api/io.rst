Digital I/O (``col.io``)
========================


Colosseum exposes bench digital I/O through ``col.io.dio``, I2C/SPI masters
through ``col.io.i2c`` / ``col.io.spi``, 1-Wire through ``col.io.onewire``, and
passive captures through ``col.io.analyzer``. Use ``driver = sim`` for offline
runs and CI.

**First-contact addressing:** NI adapters use USB ``resource=`` (for example
``USB0::...`` from NI-VISA / MAX). Non-NI SCPI DIO and Maxim DS9481R 1-Wire use
serial ``port=`` (for example ``COM5``). FTDI keeps its USB URL ``resource=``;
Total Phase / USB2ANY / Beagle keep vendor serial-number ``resource=``.

Live USB adapters use vendor runtimes loaded via ctypes (not pip packages):

* ``ftdi-ft232h`` — FT232H GPIO (pyftdi)
* ``ni-6501`` — NI USB-6501 static DIO (NI-DAQmx: ``nicaiu.dll`` / ``libnidaqmx.so``)
* ``ni-845x`` — NI USB-8451/8452 DIO, I2C, and SPI (NI-845x: ``Ni845x.dll`` / ``libni845x.so``)
* ``maxim-ds9481r`` — DS9481R (DS2480B-over-COM) 1-Wire master via pyserial

See :doc:`/config_io` for bench configuration and :doc:`/guides/api_conventions` for evidence and failures.

I/O evidence
------------

``read_port``, ``read_pin``, ``i2c.read``, ``i2c.write_read``, ``spi.transfer``,
and ``onewire.search`` / ``read`` / ``write_read`` require ``key=`` and persist
measurement rows under domain ``equipment`` in ``execution.sqlite``. Byte
payloads are stored as hex. Writes and configure calls are ``@command`` APIs.
Live backends raise ``IoConnectionError`` (not only ``EquipmentConnectionError``)
on transport failures.


.. _io-usb-protocol-adapters:

USB protocol adapters
---------------------

The active adapters use the existing ``col.io.i2c`` and ``col.io.spi`` APIs.
Beagle analyzers use ``col.io.analyzer`` to observe traffic. They cannot issue
master transactions.

.. list-table:: Backend capabilities
   :header-rows: 1
   :widths: 25 30 45

   * - Device
     - Driver / model
     - Supported operations
   * - Aardvark
     - ``totalphase-aardvark``
     - I2C controller (7/10-bit) and target (7-bit), pull-ups, repeated START as
       controller. SPI controller and target on CS 0.
   * - Cheetah
     - ``totalphase-cheetah``
     - SPI master, CS 0..2, queued transfers
   * - USB2ANY
     - ``ti-usb2any``
     - I2C master (7/10-bit), pull-ups, repeated START; SPI master, dedicated CS 0
   * - Beagle I2C/SPI
     - ``totalphase-beagle`` / ``i2c-spi``
     - I2C or SPI capture, one protocol per capture
   * - Beagle USB 12
     - ``totalphase-beagle`` / ``usb-12``
     - Low/full-speed USB capture
   * - Beagle USB 480
     - ``totalphase-beagle`` / ``usb-480``
     - Low/full/high-speed USB capture; excludes USB 480 Power

Master SPI uses 8-bit words, MSB first, active-low chip select, and modes 0..3.
Each transfer is one chip-select transaction. Oversized transfers are rejected
rather than split across chip-select or STOP boundaries. Aardvark I2C and Cheetah
SPI accept at most 65,535 bytes per operation; Aardvark SPI is limited to 4096
bytes, and USB2ANY accepts at most 255. The installed
firmware may impose tighter limits and return an error. Cheetah supports
100 kHz..40 MHz; Aardvark SPI supports 125 kHz..8 MHz. Aardvark I2C supports
1..800 kHz. USB2ANY I2C rates are 10, 100, and 400 kHz; SPI requests are
367 Hz..8 MHz. SPI dividers are rounded down in frequency for USB2ANY.
Vendor-selected actual rates are available as backend ``actual_clock_hz``;
SPI backends and Aardvark I2C also write them to the debug log.

.. _io-target-mode:

SPI and I2C target mode
~~~~~~~~~~~~~~~~~~~~~~~

Set ``role = "target"`` on the bus row to make the adapter respond to a
separate controller. The Aardvark supports both buses. NI USB-8452 supports
I2C target mode through the NI-845x slave API. The USB-8451, Cheetah, and
USB2ANY profiles continue to provide their controller operations.

.. code-block:: toml

   [io.spi]
   spi_id = 1
   driver = "totalphase-aardvark"
   resource = "FILL_IN_HERE"
   role = "target"
   mode = 0

Call ``target_start(response=..., key=...)`` with the configured bus ID to arm
the target. After the external controller starts, call
``target_receive(timeout_ms=..., key=...)`` for each event. A received event
contains ``event="received"``, ``nbytes``, and ``data_hex``. I2C also reports
completed read responses as ``event="transmitted"`` with the count of bytes
the adapter sent. A wait with no event raises ``EquipmentTimeoutError``; zero
milliseconds polls without waiting. Use ``target_stop(key=...)`` in cleanup.
Colosseum also stops owned targets at run end.

For I2C, use ``[io.i2c]`` and configure an unshifted non-reserved 7-bit
``address``. Use ``driver = "ni-845x"`` and ``model = "usb-8452"`` for NI.
The external controller supplies the clock. Aardvark responses are preloaded
and may be up to 64 bytes. NI waits for the host to service read requests.
Keep calling ``target_receive`` while the external controller is active;
an NI ``read_requested`` event means Colosseum supplied the response
to the adapter, and a later ``transmitted`` event reports the actual count.
NI reports the vendor event flags, and a received event can represent a
buffer-sized chunk of a longer controller write. See the NI manual for
event flag definitions.

A target row reserves its adapter for the run. Use a separate adapter for
the controller and match the voltage, ground, pull-ups, and SPI mode to the
fixture. For SPI, compare the DUT's recorded MISO bytes separately from the
MOSI bytes received by the adapter.

References: `Aardvark target API <https://www.totalphase.com/support/articles/200468316-aardvark-i2c-spi-host-adapter-user-manual/>`_,
`NI-845x manual (chapter 10) <https://download.ni.com/support/manuals/371746e.pdf>`_.

Runtime installation and licensing
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``pip install -e .`` installs the package and its runtime dependencies.
``pip install -r requirements.txt`` adds development and test tools.
Tests and simulated runs require no vendor SDK or attached hardware. Live
access requires the bench's separately installed vendor runtime, as with NI:

* Total Phase: install the vendor USB driver and matching Python 3 Software API.
  Place the unpacked SDK directory on ``PYTHONPATH`` so ``aardvark_py``,
  ``cheetah_py``, or ``beagle_py`` and their matching native libraries can be
  imported. Keep each SDK's files intact. The vendor Python bindings handle
  their own native symbol and version negotiation; ``library=`` is not used.
  Match SDK architecture to Python and use a vendor-supported Windows, Linux,
  or macOS runtime. Linux also needs the vendor's USB permission/udev setup.
* USB2ANY: the initial ABI is TI SDK 2.7's Windows x86 DLL. Use 32-bit Python
  3.10+ and the corresponding ``USB2ANY.dll``; ``library=`` can specify its
  path. Other OSes and the x64 ABI are explicitly refused. The loader binds
  stdcall exports with explicit argument types. Install/qualify matching
  firmware on the bench; this plugin never upgrades firmware.

No SDK package, vendor source, or vendor binary is copied into this repository,
added to pip dependencies, or included in its wheel. Total Phase's SDK license
is proprietary, outside ``RULES.md``'s dependency allowlist; it is not treated
as an approved redistributable dependency. Operators obtain external runtimes
from the vendor under their terms. Redistributing SDKs or adding SDK packages
would require a separate license review. USB2ANY SDK redistribution has not
been approved either.

References: `Aardvark manual <https://www.totalphase.com/support/articles/200468316-aardvark-i2c-spi-host-adapter-user-manual/>`_,
`Cheetah manual <https://www.totalphase.com/support/articles/200472636-cheetah-spi-host-adapter-user-manual/>`_,
`Beagle manual <https://www.totalphase.com/support/articles/200472426-beagle-protocol-analyzer-user-manual/>`_,
`Total Phase license <https://github.com/totalphase/aardvark_py/blob/master/LICENSE.txt>`_,
and `TI USB2ANY SDK 2.7 API reference <https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/48/api_5F00_reference_5F00_for_5F00_usb2any_5F00_sdk_5F00_2.7.0.pdf>`_.

Configuration and ownership
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use ``examples/configs/config.usb-adapters.toml.example`` as a hardware template.
``resource`` is a stable serial number, not the USB enumeration port. Total
Phase serials may include their printed hyphen. Devices already in use are
refused. Aardvark and USB2ANY I2C/SPI rows share a reference-counted handle;
configuration and each complete transaction are serialized. Rows sharing a
device must agree on target power, timeout, and USB2ANY library path.
Per-row protocol settings are reapplied before each transaction. One Beagle
serial may be owned by only one analyzer row at a time.

``target_power`` defaults to false and is distinct from logic voltage.
For Aardvark, true enables both vendor target-power outputs; for Cheetah,
true enables its target supply. USB2ANY enables only its 3.3 V supply, leaving
5 V and adjustable supplies off. Beagle I2C/SPI can explicitly enable target
power and pull-ups; both default off. USB 12/480 do not expose power control.
The USB adapter master backends do not implement programmable logic voltage; a
``voltage`` other than 3.3 is refused. Outputs are disabled when the final
device reference closes.

``timeout_ms`` controls Aardvark's I2C bus timeout (1..1000), Beagle read
timeout (1..1000), or USB2ANY's DLL receive timeout (2..200; default 25).
Cheetah has no configurable batch-shift timeout and refuses this setting.
USB2ANY serializes access across devices because its receive timeout is global.
Existing VISA autoconfig does not discover these adapters; configure them
explicitly.

.. _io-digilent-ad3:

Digilent Analog Discovery 3
---------------------------

Install Digilent WaveForms and the Adept Runtime for your Windows or Linux host. On Linux install the vendor USB rules and make sure your user can access the device. Close the WaveForms application before running a procedure. Colosseum loads the installed ``dwf.dll`` or ``libdwf.so`` on first use. Set ``library`` to an absolute path in every configured role if your installation needs a custom location. See the `WaveForms installer guide <https://files.digilent.com/manuals/WaveForms/3.25.1/main.html>`__.

Copy `the AD3 bench config <https://github.com/tps01/colosseum-equipment/blob/develop/examples/configs/config.digilent-ad3.toml>`__ and replace the example serial with the serial in the WaveForms Device Manager. Keep the same serial in every row for a shared board. The scope and Wavegen use channels 1 and 2. Digital I/O uses pins 0 through 15 and 3.3 V logic. See the `AD3 pinout and electrical limits <https://files.digilent.com/manuals/WaveForms/3.25.1/start10.html>`__.

Loopback check
~~~~~~~~~~~~~~

With outputs inactive, connect W1 to 1+, connect 1− to GND, and jumper DIO 0 to DIO 1. Run the following with artifacts enabled. A successful run records a sine wave near 1 Vpp, exports its time and voltage samples, and reads both logic levels on DIO 1.

.. code:: python

   import colosseum as col

   col.config.load_config("examples/configs/config.digilent-ad3.toml")
   try:
       col.equipment.asg.set_waveform(asg_id=1, waveform="sine")
       col.equipment.asg.set_frequency(asg_id=1, frequency=1000)
       col.equipment.asg.set_amplitude_vpp(asg_id=1, vpp=1.0)
       col.equipment.asg.set_offset_v(asg_id=1, offset_v=0.0)
       col.equipment.asg.set_output(asg_id=1, enabled=True)

       col.equipment.oscope.set_channel_display(oscope_id=1, channel=2, enabled=False)
       col.equipment.oscope.set_channel_scale_v(oscope_id=1, channel=1, volts_per_div=0.5)
       col.equipment.oscope.set_trigger_source(oscope_id=1, source="CHAN1")
       col.equipment.oscope.set_trigger_slope(oscope_id=1, slope="rising")
       col.equipment.oscope.set_trigger_level_v(oscope_id=1, level_v=0.0)
       col.equipment.oscope.acquire(oscope_id=1, timeout_s=5.0)
       voltage = col.equipment.oscope.measure_vpp(oscope_id=1, key="loopback_vpp")
       col.equipment.oscope.save_waveform(oscope_id=1, channel=1, path="ad3-loopback.csv")
       assert 0.9 <= voltage <= 1.1

       col.io.dio.configure(dio_id=1, direction=0b01, initial=0)
       assert col.io.dio.read_pin(dio_id=1, line=1, key="loopback_low") is False
       col.io.dio.write_pin(dio_id=1, line=0, value=True)
       assert col.io.dio.read_pin(dio_id=1, line=1, key="loopback_high") is True
   finally:
       col.endex()

Use ``source="NONE"`` for an immediate single capture. Scope settings use ten display divisions for mapping V/div and s/div to the SDK range and sample rate. Measurements and CSV export use the last completed capture. Wavegen amplitude is peak-to-peak, and the programmed offset plus or minus half of Vpp must stay within ±5 V. A stopped Wavegen output sits near 0 V. The driver covers standard Wavegen shapes, finite scope capture, and static digital I/O.

Physical Windows and Linux qualification is pending.


Bench qualification
-------------------

Automated tests use fake SDKs and simulation. Physical devices and vendor
SDK binaries were unavailable during implementation; these backends require
bench qualification before production use. For each OS/SDK/firmware combination,
verify serial selection, target power, I2C ACK/NACK and repeated START, SPI modes
and chip-select boundaries, disconnect handling, and final-handle cleanup.
For each Beagle model, compare capture payload and device timing with known
traffic, exercise overflow/limits and active shutdown, and confirm the USB 12
versus USB 480 speed capabilities. Archive the runtime versions with those
results. USB2ANY's zero-status write/combined APIs do not expose independent
byte counts; qualify their transfer-completeness behavior on hardware.
