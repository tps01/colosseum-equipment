"""Teledyne LeCroy T3DSO1000/2000 oscilloscope (SCPI).

Manual: T3DSO1000/2000 Programming Guide: ``TDIV``, ``PACU``, ``PAVA?``, ``ARM``. It speaks the
same legacy dialect as the SDS1000X-E, with ``ARM`` as the single-acquisition command. Coupling
tokens and the screen dump are not pinned for this family and are refused.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from colosseum_equipment.exceptions import EquipmentCapabilityError
from colosseum_equipment.instruments.oscope._family import family_model
from colosseum_equipment.instruments.oscope.siglent_sds1000x_e import (
    LEGACY_REFUSED,
    SiglentSds1000xE,
    _seconds_to_tdiv,
)

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

__all__ = ["TekT3dso2000Oscope", "_seconds_to_tdiv"]


@family_model(
    "tektronix-t3dso2000",
    refused=(*LEGACY_REFUSED, "set_channel_coupling", "get_channel_coupling", "save_screenshot"),
    extra=("configure_vpp",),
)
class TekT3dso2000Oscope(SiglentSds1000xE):
    _model = "tektronix-t3dso2000"
    _arm_commands = ("ARM",)
    _coupling_tokens = None

    def __init__(self, transport: Transport, config: dict[str, Any]) -> None:
        super().__init__(transport, config)
        self._meas_slot = int(config.get("measurement_slot", 1))

    def configure_vpp(self, channel: int = 1) -> None:
        self._require_channel(channel)
        self._scpi.write(f"PACU PKPK,C{channel}")

    def measure_vpp(self, channel: int = 1) -> float:
        ch = self._require_channel(channel)
        self._require_completed()
        response = self._scpi._setting_value(f"PAVA? CUST{self._meas_slot}")
        match = re.search(rf"CUST{self._meas_slot}:C{ch},PKPK,([0-9.Ee+-]+)", response)
        if not match:
            raise EquipmentCapabilityError(
                f"custom slot is not Vpp on channel {ch}; call configure_vpp(channel=...) first: {response!r}",
            )
        return self._number(match.group(1), "custom Vpp measurement")
