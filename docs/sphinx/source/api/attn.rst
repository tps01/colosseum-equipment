.. _rcm-ztm-connections:

RCM/ZTM connection details
--------------------------

HTTP resources are origin URLs such as ``http://192.0.2.10:800/``. Configure
``password`` only when rack password security is enabled; leave ``username``
unset because the native protocol does not use HTTP Basic authentication.
The transport sends the documented ``PWD=...;``
prefix, percent-encodes the password, and preserves the trailing ``?`` on queries.
Connection failures redact the password-bearing URL.

For Telnet, set ``driver="minicircuits-telnet"`` and
``resource="telnet://192.0.2.10:23"`` (23 is the default port). The transport
consumes the connection greeting, performs password login when configured, and
uses CRLF command/reply framing. Telnet option requests are refused without
passing control bytes to the instrument parser. Each transaction has one
``timeout`` deadline, including fragmented replies. Timed-out, disconnected or
malformed sessions close; commands are not automatically retried, since a set
may already have executed. Close/reopen the row to establish a new session.

For USB, set ``driver="minicircuits-usb"`` and ``resource`` to the controller's
actual serial number. ``"auto"`` requires exactly one distinct matching HID
path. The transport selects VID 0x20CE / PID 0x0022, verifies the serial with
``:SN?``, and sends native 64-byte SCPI reports through HIDAPI. The HID report
ID is transport framing, separate from the native interrupt code. Commands are
limited to 63 ASCII bytes; returned reports must have the documented size,
command code and NUL terminator. Each block can have its own configuration row;
rows for one USB rack share one handle and serialize complete exchanges.
The handle closes when the final row releases it. A failed exchange invalidates
the shared session; close all rows for that rack before reopening, so a delayed
reply cannot be assigned to another command.
Use one controlling USB application per rack; close the vendor GUI before using
the plugin's USB connection.

USB uses the packaged ``hidapi`` dependency with its BSD-3-Clause license
alternative. No vendor .NET/ActiveX DLL or WinUSB driver replacement is required.
Linux hosts need HID device permissions (udev rules) and HIDAPI's system runtime
requirements. Host/runtime setup and actual firmware remain bench qualification
items; tests here use simulated sockets and HID handles.
