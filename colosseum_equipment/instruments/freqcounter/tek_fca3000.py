"""Tektronix FCA3000/FCA3100/MCA3000 timer/counter (SCPI).

Manual: 077-0494-00 Programmer Manual — frequency measurement subsystem.
Catalog: https://www.tek.com/en/frequency-counter/mca3000-manual/fca3000-and-fca3100-series-mca3000-series
"""

from __future__ import annotations

from colosseum_equipment.instruments.freqcounter.generic import GenericFreqCounter
from colosseum_equipment.instruments.registry import _confirmed_generic_commands, instrument_model


@instrument_model(
    "freqcounter",
    "tektronix-fca3000",
    "tektronix-fca3100",
    "tektronix-mca3000",
    "tektronix-fca3003",
    "tektronix-fca3020",
    "tektronix-fca3103",
    "tektronix-fca3120",
    "tektronix-mca3027",
    "tektronix-mca3040",
)
@_confirmed_generic_commands("measure_frequency", "measure_period")
class TekFca3000FreqCounter(GenericFreqCounter):
    def set_gate_time(self, seconds: float) -> None:
        self._scpi.write(f"SENSe:FREQuency:GATE:TIME {seconds}")
