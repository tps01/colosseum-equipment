Scope: measure and export a completed capture
---------------------------------------------

For ``model="tektronix-mdo4000"`` on a wired channel-1 signal::

   col.equipment.oscope.set_channel_display(oscope_id=1, channel=1, enabled=True)
   col.equipment.oscope.set_channel_scale_v(oscope_id=1, channel=1, volts_per_div=0.5)
   col.equipment.oscope.set_timebase_scale(oscope_id=1, seconds_per_div=1e-6)
   col.equipment.oscope.set_trigger_source(oscope_id=1, source="CH1")
   col.equipment.oscope.set_trigger_level_v(oscope_id=1, level_v=0.5)
   col.equipment.oscope.set_trigger_slope(oscope_id=1, slope="rising")
   col.equipment.oscope.acquire(oscope_id=1, timeout_s=10.0)
   col.equipment.oscope.measure_vpp(oscope_id=1, channel=1, key="pulse_vpp")
   col.equipment.oscope.verify_vpp(key="pulse_vpp", expected_val=1.0, tolerance=0.1)
   col.equipment.oscope.save_waveform(oscope_id=1, channel=1, path="scope/pulse.csv", key="pulse_trace")
   col.equipment.oscope.save_screenshot(oscope_id=1, path="scope/pulse.png", key="pulse_screen")

``acquire`` arms and waits with a timeout. Fetch-style measurements/exports use
the completed capture; make a new acquisition deliberately when another record
is wanted. Timeout is an acquisition failure, not a zero waveform. Probe ratio,
coupling, termination and record length also belong in a real bench procedure.
See the external-event sequence below when the procedure supplies the trigger.

Use :doc:`/guides/masks` for time-domain mask setup and CSV acceptance.
For Analog Discovery 3 setup and loopback, see :ref:`io-digilent-ad3`.

Arming before an external event
-------------------------------

Configure a normal trigger, then call ``oscope.arm_single(oscope_id=1)`` before
producing a load step or another external event. The call returns immediately.
Generate the event and call ``oscope.wait_complete(oscope_id=1, timeout_s=10.0)``
before fetching. Use blocking ``acquire`` when the stimulus is already running
or repeats. Qualify generic SCPI arming on the bench. The Tek MDO4000
``wait_complete`` polls acquisition state until the scope reports it has stopped.

T3DSO Vpp setup
---------------

Use ``configure_vpp`` to select a T3DSO custom Vpp slot when required. Fetching
validates the slot's reported channel and calculation type.
