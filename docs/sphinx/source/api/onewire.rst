1-Wire setup and transactions
-----------------------------

1-Wire example configuration::


   [io.onewire]
   onewire_id = 1
   driver = "maxim-ds9481r"
   port = "COM5"
   baudrate = 9600
   speed = "standard"


1-Wire (presence, ROM search, select, write/read)::

   col.io.onewire.configure(onewire_id=1, speed="standard")
   present = col.io.onewire.reset(onewire_id=1)
   roms = col.io.onewire.search(onewire_id=1, key="roms")
   col.io.onewire.select(onewire_id=1, rom=roms[0] if roms else None)


See :doc:`/config_io` for available adapters and settings.
