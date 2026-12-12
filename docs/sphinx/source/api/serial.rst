.. _serial-ports:

Raw serial ports
----------------

Each ``[equipment.serial]`` row defines a port for raw line and block I/O.
Use it for a DUT console, a debug header, or a USB-serial adapter. See
:doc:`/config_instruments` for the serial row and :ref:`scpi-over-serial`
for instrument commands over the same port.

Port setup
~~~~~~~~~~

This bench has a DUT console on one port and a SCPI instrument on another::

   [[equipment.serial]]
   serial_id = 1
   port = "COM5"
   baudrate = 115200
   driver = "serial"

   [[equipment.serial]]
   serial_id = 2
   port = "COM3"
   baudrate = 9600
   driver = "serial"

Simulated port for CI (``driver = "sim"``)::

   [equipment.serial]
   serial_id = 1
   driver = "sim"
   port = "SIM4"
   sim_read = "BOOT OK\r\nREADY\r\n"

Line and block I/O
~~~~~~~~~~~~~~~~~~

::

   col.equipment.serial.write(serial_id=1, data="AT", append_newline="\r\n")
   col.equipment.serial.read_until(serial_id=1, terminator="OK", key="boot", strip_ansi=True)
   col.shared.regex.verify_match(key="boot", pattern=r"OK")  # requires Shared installed
