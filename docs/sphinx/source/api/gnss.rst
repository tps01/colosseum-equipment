GNSS freshness and acquisition
------------------------------

Use a receiver-specific ``equipment.gnss`` row. Serial receivers typically need
only ``port`` and a family ``model`` such as ``ublox`` (baudrate defaults to
9600; ``driver=serial`` is inferred from ``port``). Ethernet Septentrio uses a
VISA SOCKET ``resource``. Provide an antenna/signal and enabled position
messages. A fix-dependent scalar flow is::

   col.equipment.gnss.mark_acquisition_start(gnss_id=1)
   col.equipment.gnss.wait_for_fix(gnss_id=1, timeout_s=60.0)
   col.equipment.gnss.measure_hdop(gnss_id=1, max_age_s=5.0, key="hdop")
   col.equipment.gnss.verify_hdop(key="hdop", limit=2.0)
   col.equipment.gnss.measure_satellites(gnss_id=1, max_age_s=5.0, key="satellites")

``cold_start`` deliberately changes receiver navigation state; use it instead
of merely marking T0 only when testing a cold acquisition. Missing/stale data
is an error, not a usable zero or an old fix. Background logging, continuity
summaries and plot exports are described in the driver notes. Listener threads
record epochs with ``enqueue_measurement``; finalize drains that queue before
the database closes, so the rows are durable in ``execution.sqlite``. This
requires ``colosseum-core>=0.17.1`` (the write queue is not in tagged 0.17.0).
Epoch identity is ``(equipment, track_epoch, logging key, row_index)``.
``@measurement`` values that are ``bytes`` are returned unchanged and stored as
``{"encoding": "hex", "data": "...", "nbytes": N}``.

``save_config`` exports supported u-blox CFG data or driver-managed NovAtel/
Septentrio log/stream settings. It is not a complete receiver backup. Stop
logging before load/save and preserve arbitrary configuration scripts yourself.


Message subscriptions
---------------------

Call ``set_message_profile`` or ``set_message_rate`` before logging when a
specific subscription is required. Construction and ``start_logging`` leave
subscriptions alone. NovAtel profile changes remove only previously managed
subscriptions.
