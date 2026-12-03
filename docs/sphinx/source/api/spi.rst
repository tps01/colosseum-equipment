Controller usage
----------------

SPI full-duplex transfer::

   col.io.spi.configure(spi_id=1, mode=0, chip_select=0, clock_hz=1000000)
   col.io.spi.transfer(spi_id=1, data=b"\x01\x02", key="xfer")


See :ref:`io-target-mode` for responder setup and :ref:`io-usb-protocol-adapters` for capabilities. The :doc:`/api/i2c` page also gives a shared NI-845x bus configuration example.
