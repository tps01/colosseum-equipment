.. _equipment-transports:

Instrument connections
----------------------

Choose a transport
~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1

   * - Connection
     - Configuration and prerequisite
   * - VISA USB, GPIB, or Ethernet
     - Supply the full ``resource`` and install a compatible system VISA backend.
       The Python pyVISA package alone does not install vendor VISA libraries.
       Linux GPIB needs host **linux-gpib** (see below). USBTMC may also use a
       kernel ``/dev/usbtmcN`` path when libusb cannot claim the interface.
   * - Serial / COM / ASRL
     - Set the actual port/resource and the instrument's baud/framing settings.
       COM ports normalize to ASRL. USB CDC instruments appear as
       ``/dev/ttyUSB*`` / ``/dev/ttyACM*`` (or ``COMn``) — use ASRL, not
       ``USB...::RAW``. See :doc:`/api/serial`.
   * - Simulation
     - ``driver="sim"`` uses fixtures. PyVISA-sim is a separate backend path;
       ``visa_backend="sim"`` also needs ``sim_definition``.
   * - HTTP-controlled equipment
     - Use only a model/driver implementing the required HTTP operations.
       Network connectivity does not make a SCPI instrument an HTTP API.
   * - USB I/O adapters
     - Install the matching vendor runtime and configure the adapter section.
       See :doc:`/api/io` for GPIO, I2C, SPI, and analyzer limits.

``interface`` alone does not choose the transport. Follow the driver/resource
rules in the configuration reference. For several PSUs, use
``[[equipment.psu]]`` with distinct ``psu_id`` values; a PSU and a DMM can each
use ID 1. Select those IDs explicitly in API calls.

USB personalities (CDC, USBTMC, RAW)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A USB cable does not imply one VISA class:

* **USB CDC / serial** — the OS creates a TTY (``ttyUSB`` / ``ttyACM`` / ``COM``).
  Configure that as serial/ASRL. Autoconfig already probes pyserial COM ports.
* **USBTMC** — prefer ``USB...::INSTR``, or ``resource = "/dev/usbtmcN"`` on Linux
  when the kernel ``usbtmc`` driver owns the device.
* **``USB...::RAW``** — raw bulk endpoints, not a generic SCPI pipe. Incomplete
  udev permissions often show ``USB0::VID::PID::???::RAW``; fix permissions or
  use the CDC/USBTMC path for the instrument. Do not set ``resource`` to RAW
  unless a supported model documents that protocol.

.. _linux-gpib:

Linux GPIB
----------

GPIB instruments use a controller board plus a primary address. Configure the
listener, not the board node::

    resource = "GPIB0::4::INSTR"

``/dev/gpib0`` is the **adapter** character device created by linux-gpib. It is
not a SCPI message pipe like ``/dev/usbtmc0``. Do **not** set
``resource = "/dev/gpib0"``; Colosseum would treat that as ASRL and fail.

Host prerequisites (not shipped in the wheel):

1. Install linux-gpib kernel and userspace; configure ``/etc/gpib.conf`` and run
   ``gpib_config`` so ``/dev/gpib0`` exists.
2. Membership in the ``gpib`` group (or equivalent udev rules).
3. Python ``gpib`` bindings from that linux-gpib install (what pyvisa-py loads).
   Do not rely on PyPI ``gpib-ctypes`` in this package (GPL-2.0; not allowlisted).
4. Confirm with ``pyvisa-info`` that the ``@py`` backend reports GPIB available.

``col.equipment.autoconfig(..., gpib_scan=True)`` probes primary addresses
``0``–``30`` on board ``0`` when ``list_resources`` returned no ``GPIB`` names
but a board appears present. Leave ``gpib_scan`` off unless you need that sweep.

.. _scpi-over-serial:

SCPI over serial
----------------

Supply ``serial_id`` to use an ``[equipment.serial]`` row. See :ref:`serial-ports` for configuration and raw I/O.

::

   col.equipment.scpi.query(serial_id=2, command="*IDN?")

``col.equipment.autoconfig()`` also probes local COM ports (Genesys bare
``IDN?`` with CR termination on VISA ASRL; Fluke ``QM`` / GNSS only with
``qm=True`` / ``gnss=True``). Raw ``[equipment.serial]`` rows for DUT consoles
are still configured explicitly.

IEEE 488.2 common commands
--------------------------

For a SCPI-compliant instrument, pass exactly one configured target ID to
the common-command helpers. The same helpers accept ``serial_id`` for SCPI
over serial. A VISA resource or a successful identity query alone does
not establish support for the full set.

.. code-block:: python

   identity = col.equipment.scpi.identify(psu_id=1)
   col.equipment.scpi.wait_opc(psu_id=1)
   status = col.equipment.scpi.status_byte(psu_id=1)

``wait_opc()`` sends ``*OPC?`` and blocks the caller until the instrument
responds. ``opc()`` sends ``*OPC`` to request an event in the standard
event status register when pending operations finish. ``wait_to_continue()``
sends ``*WAI`` to delay subsequent command processing on the instrument.
Both write helpers return when the write finishes. Blocking queries use the
configured transport timeout, including ``self_test()``, which returns
zero on success or the instrument's nonzero result code.

Use ``get_ese()`` and ``set_ese(mask=...)`` for the standard event enable
register and ``get_sre()`` and ``set_sre(mask=...)`` for the service request
enable register. Masks are integers from 0 through 255.

``esr()`` reads and clears the event register. ``drain_error_queue()`` removes
entries. Read these before ``clear_status()`` when the error history matters.
``reset()`` sends ``*RST``, which can change operating settings and outputs.

Troubleshooting
---------------

If a resource is missing, enumerate it with the installed VISA backend and
confirm access independently of Colosseum. If a call raises capability errors,
check the selected model and operation subset. If a measurement cannot be
verified, check its command/key identity; a ``fetch`` row is different from a
``measure_voltage`` row. Required command errors abort later steps; keep local
hardware cleanup in ``finally``. See :doc:`/guides/api_conventions`.
