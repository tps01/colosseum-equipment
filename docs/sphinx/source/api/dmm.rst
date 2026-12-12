DMM fixed configuration and fetch
---------------------------------

``measure_voltage`` validates DC voltage mode and fetches an existing result.
Configure and initiate explicitly (``keysight-edu34450a``)::

   col.equipment.dmm.set_function(dmm_id=1, function="VOLT:DC", channel=1)
   col.equipment.dmm.set_auto_range(dmm_id=1, enabled=False, channel=1)
   col.equipment.dmm.set_range(dmm_id=1, value=10.0, channel=1)
   col.equipment.dmm.set_nplc(dmm_id=1, nplc=1.0, channel=1)
   col.equipment.dmm.set_trigger_source(dmm_id=1, source="IMM", channel=1)
   col.equipment.dmm.initiate(dmm_id=1, channel=1)
   col.equipment.dmm.fetch(dmm_id=1, channel=1, key="fixed_dc")

``fetch`` has its own measurement command identity; ``verify_voltage`` looks up
``measure_voltage`` evidence, not arbitrary fetch rows. Install the Shared
plugin and use
``col.shared.verify.verify_field(key="fixed_dc", expected_val=3.3, tolerance=0.1)``
for a generic fetch comparison. AC volts/current and four-wire resistance use
their matching ``measure_*`` methods; do not reuse DC voltage acceptance limits
or invent a second channel on a single-input meter.


Keithley 2001 fetch format
--------------------------

Select ``SYST:FETC:FORM SCPI`` before fetching on the Keithley 2001. FRESH
semantics start another conversion.
