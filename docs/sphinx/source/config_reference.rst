Config reference
================

A config row is one TOML table. One row uses ``[dotted.path]``. Use
``[[dotted.path]]`` only when the sample shows two or more rows of that same
section. When the section is present, the integer id field is required. Other
required keys are checked when that row is used.

Comments on each line come from the code that reads the key: the transport
factory, ``VISATransport``, and the instrument or I/O backend. A key that is
registered but not read says so on that line.

Each instrument block in :doc:`config_instruments` repeats the common keys so
the block stands alone. I/O blocks are in :doc:`config_io`.

Common VISA keys
----------------

VISA kinds require ``resource``. ``address="either"`` kinds (``serial``,
``gnss``, ``rfswitch``, ``attn``) accept ``port`` or ``resource`` and require
neither. ``open_transport`` accepts an explicit ``driver`` of ``sim``,
``visa``, ``serial``, ``http``, ``rsa-api``, ``minicircuits-usb`` or
``minicircuits-telnet``. The Mini-Circuits transports require the explicit
``minicircuits-rcm-ztm`` attenuator model. Their resources are a controller serial
number (USB) or ``telnet://host[:port]``; HTTP uses a rack origin URL.
The ``rsa-api`` path requires an
explicit supported USB RSA model and the installed vendor runtime; its resource
is a serial number rather than a VISA address. See
:ref:`equipment-transports` for the native protocol configuration.
With no driver, kind ``serial`` or a
``port`` without ``resource`` selects serial; an HTTP kind or an ``http://``
or ``https://`` resource selects HTTP; otherwise the driver is ``visa``.
``driver = "serial"`` still opens through pyVISA.

.. code-block:: toml

   # Shared lines for a VISA-backed equipment.* row. Not itself a section.
   # The integer id is the kind name plus _id, for example psu_id.
   resource = "TCPIP0::192.0.2.10::INSTR"     # required on VISA kinds
   driver = "visa"                            # optional; sim, visa, serial, or http; else inferred
   model = "generic"                          # optional; default generic; non-empty skips *IDN?
   interface = "usb"                          # optional; accepted and ignored by open_transport and instruments
   timeout = 5.0                              # optional; seconds; default 5.0
   visa_backend = "sim"                       # optional; "sim" requires sim_definition; any other value keeps the default manager
   visa_library = "visa32.dll"                # optional; ResourceManager argument when visa_backend is not sim
   sim_definition = "sim.yaml"                # optional YAML path; required when visa_backend is sim

``visa_backend = "sim"`` opens a resource manager on the resolved YAML path
with ``@sim`` appended. ``resolve_sim_definition`` uses the path when it is
already a file, otherwise the path under the current directory or the
equipment checkout. An empty ``visa_library`` calls
``ResourceManager()`` with no argument. ``COM5`` in ``resource`` or ``port``
becomes ``ASRL5::INSTR``. Line mode (serial driver or a ``COM`` address) sets
the baud rate from ``baudrate``, default ``115200``, or ``9600`` for kind
``gnss``. An ``ASRL`` resource that is not line mode sets the baud only when
``baudrate`` is present.

RCM/ZTM rows also require an integer ``block`` (1–99) and default ``channel`` or
``path`` within that block. ``channels_per_block`` is 4 by default, or 8 for an
installed RS8DAT module. ``password`` supplies native HTTP/Telnet authentication;
the adapter accepts at most 20 printable ASCII characters without semicolons.
``timeout`` controls HTTP socket I/O, the full Telnet transaction deadline, or
the USB reply read (seconds; default 5, maximum 3600).
See :ref:`rcm-ztm-connections` for shared USB ownership and recovery after
a timeout. These transports never treat USB HID as VISA SCPI.

The original ``bk-8500`` model uses raw binary serial at 9600 baud by default
and disables CR/LF termination. Its explicit ``baudrate`` overrides that default.

JTAG keys
---------

JTAG uses an installed vendor toolchain. The default ``driver`` is ``vivado``.
Select ``quartus`` for Intel FPGA targets. See :ref:`jtag-setup` for
vendor-specific settings and examples.

.. code-block:: toml

   [equipment.jtag]
   jtag_id = 1                                  # required integer id
   driver = "vivado"
   # vivado_path = "/opt/amd/Vivado/2025.2"      # launcher or installation root
   # hw_server_path = "/opt/amd/Vivado/2025.2"   # server launcher or installation root
   # hw_server_url = "lab.example:3121"         # optional externally managed server
   # xvc_url = "xvc.example:2542"               # optional Xilinx Virtual Cable endpoint
   # xvc_programming = true                     # enable only for a qualified XVC endpoint
   # target = "TARGET_SELECTOR"                 # from list_targets
   # device = "DEVICE_SELECTOR"                 # from list_devices
   # clock_hz = 1000000                          # optional requested JTAG clock
   # timeout_s = 300                             # per-operation timeout in seconds

HTTP relay keys
---------------

Kind ``relay`` is ``address="http"``. ``resource`` is required.
``HttpTransport`` reads ``timeout`` (default ``5.0`` seconds), ``username``,
and ``password`` (both default to an empty string). Omit ``model`` to probe
the relay type. The instrument page repeats this row with ``channel`` and
``relay_count``.

.. code-block:: toml

   [equipment.relay]
   relay_id = 1                    # required integer id
   resource = "http://192.0.2.20/" # required; missing resource fails the open
   driver = "http"                 # optional; explicit driver, else http for this kind
   model = "controlbyweb-webrelay" # optional; omit to probe; nonempty skips probe
   timeout = 5.0                   # optional; seconds; default 5.0
   username = ""                   # optional; HTTP basic user; default empty
   password = ""                   # optional; HTTP basic password; default empty
   channel = 1                     # optional; GenericRelay default channel; default 1
   relay_count = 8                 # optional; omit to infer channels from state


Startup settings and outputs
----------------------------

Use instrument-row operating settings to request specific startup actions.
For power supplies and signal generators that implement startup setpoints,
the driver applies settings before enabling a configured output. A cached
connection does not reapply startup settings after a procedure changes them.
An explicit ``output = false`` turns a supported generator output off.
Omitting an output setting leaves that output alone.
