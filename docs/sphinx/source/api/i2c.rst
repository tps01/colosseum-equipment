Controller usage
----------------

I2C master (empty write is an address-only ACK probe)::

   col.io.i2c.configure(i2c_id=1, address=0x50, clock_hz=100000)
   col.io.i2c.write(i2c_id=1, data=b"")
   col.io.i2c.write_read(i2c_id=1, write_data=b"\x00", read_nbytes=2, key="reg0")


See :ref:`io-target-mode` for responder setup. Use :doc:`/config_io` for bus settings.

NI-845x and simulated bus configuration
---------------------------------------

Configure compatible voltage on all rows that share a device::


   [io.i2c]
   i2c_id = 1
   driver = "ni-845x"
   resource = "USB0::0x3923::0x12D8::01B67890::RAW"
   model = "usb-8452"
   voltage = 3.3
   clock_hz = 100000
   address = 0x50
   address_bits = 7
   pullup = true
   timeout_ms = 500

   [io.spi]
   spi_id = 1
   driver = "ni-845x"
   resource = "USB0::0x3923::0x12D8::01B67890::RAW"
   model = "usb-8452"
   voltage = 3.3
   clock_hz = 1000000
   mode = 0
   chip_select = 0
   bits_per_word = 8
   timeout_ms = 500


8451 limits:  I2C ≤ 250 kHz, SPI ≤ 12 MHz. 8452 limits: I2C ≤ 3.3 MHz, SPI ≤ 50 MHz.
Simulated protocol adapters::

   [io.i2c]
   i2c_id = 1
   driver = "sim"
   address = 0x50
   read_data = "aabb"

   [io.spi]
   spi_id = 1
   driver = "sim"
   mode = 0
