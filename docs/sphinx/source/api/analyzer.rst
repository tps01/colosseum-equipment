Protocol capture and evidence
-----------------------------

Start capture before creating bus activity. Export in an inner ``finally`` so a
``stop`` worker error still leaves the capture in evidence::

   path = col.io.analyzer.start(analyzer_id=1, path="capture/raw.jsonl")
   try:
       col.io.i2c.write_read(i2c_id=1, write_data=b"\x00", read_nbytes=2, key="reg0")
   finally:
       try:
           summary = col.io.analyzer.stop(analyzer_id=1, timeout_s=2.0)
       finally:
           col.io.analyzer.export(analyzer_id=1, path=path, key="bus")

``start`` enables monitoring, waits briefly for capture readiness, then returns
the resolved relative capture path while a worker streams packets to disk.
Omit ``path`` for a unique file name under ``captures/``. Existing
capture/export destinations are never overwritten. Configure an idle analyzer
with ``configure(analyzer_id=..., protocol=..., mode=..., sample_rate_hz=...)``.
USB models have a fixed sampling rate; I2C/SPI defaults to 50 MHz. SPI capture
uses active-low CS and MSB first. The selected mode determines the sample edge.
Use ``is_running`` / ``status`` for mid-soak checks.

``stop`` drains until the bus is idle or its deadline expires, then disables
monitoring. An SDK read can add up to 1.1 seconds beyond the drain deadline.
USB 12/480 and Beagle I2C/SPI lack an atomic stop-and-drain operation:
``bg_disable`` discards unread buffers. Therefore all live summaries explicitly
set ``tail_may_be_discarded = true``, even when ``drained_to_idle`` is true.
Quiesce the source before stopping when the end of a transaction matters.
This API does not promise lossless full-rate USB 480 capture.

Captures have finite ``max_duration_s`` (default 60), ``max_records`` (100,000),
and ``max_bytes`` (64 MiB of serialized packet records, excluding metadata and
summary). Reaching the record/byte limit stops capture and marks detected loss;
a duration limit with zero packets, drain timeout, or worker error also fails
evidence. Packet lines are flushed periodically. There is no unbounded
in-memory packet queue. Shutdown stops active workers before closing handles;
if a native read hangs beyond its timeout, the handle is retained rather than
closed beneath a running read.

JSON Lines contains metadata, packet records, and a final summary. Packets
retain numeric vendor status/events, device timestamps in sampling-clock ticks,
and data offsets/durations. I2C keeps 16-bit words including ACK/NACK bits;
SPI stores separate MOSI/MISO hex; USB stores raw packet hex and events.
Short buffers and loss flags remain visible. USB class decoding, PCAP export,
and proprietary Data Center formats are outside the capture API.

``export`` registers one artifact and summary measurement under domain
``equipment``, command ``io.analyzer.export``. Empty captures (``records==0``),
detected loss, incomplete stop reasons, or worker errors produce a FAIL
measurement. Failed captures remain exportable for diagnosis, while ``stop``
raises their error. Inspect stop reason, flagged records, and stop-boundary
uncertainty when accepting evidence; a PASS artifact row alone does not
establish a valid protocol exchange.

``examples/test_protocol_capture.py`` uses
``examples/configs/config.analyzer.sim.toml`` for an offline example. Simulated
analyzer ``records`` are canned events, independent of the simulated master;
they do not validate a real bus or model electrical behavior.
