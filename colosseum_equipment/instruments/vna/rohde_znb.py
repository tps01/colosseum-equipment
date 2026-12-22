"""Channel-prefixed VNA controls shared by Rohde ZNB and Tektronix TTR500.

ZNB manual: R&S ZNB User Manual — ``SENS<n>:FREQuency:STARt/STOP``, sweep points, initiate.
TTR500 manual: 077-1257-00 Programmer Manual — ``SENS<n>:FREQ:STAR/STOP``, ``SWE:POIN``, ``INIT:IMM``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from colosseum_equipment.instruments.registry import instrument_model
from colosseum_equipment.instruments.vna.generic import GenericVna

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport


class ChannelPrefixedVna(GenericVna):
    """Channel-aware SCPI prefixes without InventoryVna averaging or trace rules."""

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._channel_num = int(config.get("channel", 1))

    def _channel(self) -> int:
        return self._channel_num

    def _sens(self) -> str:
        return f"SENS{self._channel_num}"

    def _calc(self) -> str:
        return f"CALC{self._channel_num}"

    def _init(self, channel: int | None = None) -> str:
        return f"INIT{channel or self._channel_num}"

    def _disp(self) -> str:
        return f"DISP:WIND{self._channel_num}"

    def set_start_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"{self._sens()}:FREQ:STAR {frequency_hz:.6f}")

    def set_stop_frequency(self, frequency_hz: float) -> None:
        self._scpi.write(f"{self._sens()}:FREQ:STOP {frequency_hz:.6f}")

    def set_points(self, count: int) -> None:
        self._scpi.write(f"{self._sens()}:SWE:POIN {int(count)}")

    def single_sweep(self) -> None:
        self._scpi.write(f"{self._init()}:IMM")
        self._scpi.wait_opc()


@instrument_model("vna", "rohde-znb")
class RohdeZnbVna(ChannelPrefixedVna):
    """Rohde & Schwarz ZNB vector network analyzer (SCPI).

    Manual: R&S ZNB User Manual — ``SENS<n>:FREQuency:STARt/STOP``, sweep points, initiate.
    """

    _model = "rohde-znb"


@instrument_model("vna", "tektronix-ttr500")
class TekTtr500Vna(ChannelPrefixedVna):
    """Tektronix TTR500 series VNA (SCPI).

    Manual: 077-1257-00 Programmer Manual — ``SENS<n>:FREQ:STAR/STOP``, ``SWE:POIN``, ``INIT:IMM``.
    """

    _model = "tektronix-ttr500"
