RF power sensor: zero and calibrate before measuring
----------------------------------------------------

With ``model="keysight-u2000"`` and the correct sensor resource, remove RF for
zeroing, then reconnect/apply the intended -10 dBm stimulus. In the recipe below
the stimulus is applied externally after zeroing::

   col.equipment.pwrmeter.zero_sensor(pwrmeter_id=1, channel=1)
   col.equipment.pwrmeter.set_frequency(pwrmeter_id=1, channel=1, frequency_hz=1e9)
   col.equipment.pwrmeter.set_averaging_count(pwrmeter_id=1, channel=1, count=16)
   # Apply the known RF stimulus here before the measurement.
   col.equipment.pwrmeter.acquire(pwrmeter_id=1, channel=1)
   col.equipment.pwrmeter.measure_power_dbm(pwrmeter_id=1, channel=1, key="rf_power")
   col.equipment.pwrmeter.verify_power_dbm(key="rf_power", expected_val=-10.0, tolerance=0.5)

``measure_power_w`` reports watts; ``measure_power_dbm`` reports dBm. Select the
matching verifier/units, sensor range, calibration frequency and averaging.
The U2000 is single-channel; extra channel IDs are not additional sensors.
Use ``pwrmeter.acquire`` for a new measurement before fetch-style
statistics. Configure the sensor's measurement/gate/trigger mode first; generic
SCPI commands require qualification on the actual model. U2000 sensors provide
average power and explicitly refuse envelope-peak queries; see the
`Keysight average/peak comparison <https://www.keysight.com/us/en/assets/7018-03996/application-notes/5991-2642.pdf>`_.
A peak-capable sensor uses ``measure_power_peak_dbm`` after its fresh acquisition;
setting averaging count to one does not turn an average sensor into a peak sensor.

Qualify sensor mode, trigger, gate, and timeout for peak measurements.
Average-only U2000 profiles can refuse envelope-peak reads.


Averaging and acquisition
-------------------------

Configure averaging with ``configure_average``. Acquire the result separately
before calling a fetch-style measurement.
