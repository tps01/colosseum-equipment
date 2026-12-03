"""Catalog models from the programming-manual spreadsheet.

Each class extends a family driver (``rigol_dsg``, ``siglent_ssg`` or
``keysight_swept``) that sends manual-backed commands and refuses the rest
before any I/O. The class docstring is the manual link.
"""

from __future__ import annotations

from typing import Any

from colosseum.logging import get_logger

from colosseum_equipment.instruments.registry import instrument_model
from colosseum_equipment.instruments.vsg.keysight_swept import KeysightSweptGenerator
from colosseum_equipment.instruments.vsg.rigol_dsg import (
    RigolDsg800Family,
    RigolDsg3000bFamily,
    RigolDsg3000Family,
    RigolDsg5000Family,
)
from colosseum_equipment.instruments.vsg.siglent_ssg import (
    SiglentSsg3000xFamily,
    SiglentSsg5000xFamily,
    SiglentSsg6000aFamily,
)

_logger = get_logger("colosseum.equipment")

@instrument_model("vsg", "rigol-dsg3030")
class RigolDsg3030(RigolDsg3000Family):
    """Manual: https://www.rigolna.com/support/downloads/ (DSG3000 programming guide)."""


@instrument_model("vsg", "rigol-dsg3060")
class RigolDsg3060(RigolDsg3000Family):
    """Manual: https://www.rigolna.com/support/downloads/ (DSG3000 programming guide)."""


@instrument_model("vsg", "rigol-dsg3060b")
class RigolDsg3060b(RigolDsg3000bFamily):
    """No exact manual; uses the DSG3000B programming guide (sibling DSG3136B).

    A one-time warning at construction names that evidence.
    """

    def _validate_config(self, config: dict[str, Any]) -> None:
        _logger.warning(
            "rigol-dsg3060b has no exact programming guide; commands follow the DSG3000B family guide",
        )
        super()._validate_config(config)


@instrument_model("vsg", "rigol-dsg3136b")
class RigolDsg3136b(RigolDsg3000bFamily):
    """Manual: https://www.rigolna.com/support/downloads/ (DSG3000B programming guide)."""


@instrument_model("vsg", "rigol-dsg800")
class RigolDsg800(RigolDsg800Family):
    """Manual: https://www.rigolna.com/support/downloads/ (DSG800 programming guide)."""


@instrument_model("vsg", "rigol-dsg5000")
class RigolDsg5000(RigolDsg5000Family):
    """Manual: https://www.rigolna.com/support/downloads/ (DSG5000 programming guide; config ``rf_channel``)."""


@instrument_model("vsg", "siglent-ssg3000x")
class SiglentSsg3000x(SiglentSsg3000xFamily):
    """Manual: https://www.siglent.com/na/service-support/resource-center/?current=siglent-manual-download"""


@instrument_model("vsg", "siglent-ssg5000x")
class SiglentSsg5000x(SiglentSsg5000xFamily):
    """Manual: https://www.siglent.com/na/service-support/resource-center/?current=siglent-manual-download"""


@instrument_model("vsg", "siglent-ssg6000a")
class SiglentSsg6000a(SiglentSsg6000aFamily):
    """Manual: https://www.siglent.com/na/service-support/resource-center/?current=siglent-manual-download"""

@instrument_model("vsg", "keysight-n5166b")
class KeysightN5166b(KeysightSweptGenerator):
    """Manual: https://www.keysight.com/vn/en/support/N5182B/mxg-x-series-rf-vector-signal-generator-9-khz-6-ghz.html"""

@instrument_model("vsg", "keysight-n5171b")
class KeysightN5171b(KeysightSweptGenerator):
    """Manual: https://www.keysight.com/vn/en/support/N5182B/mxg-x-series-rf-vector-signal-generator-9-khz-6-ghz.html"""

@instrument_model("vsg", "keysight-n5172b")
class KeysightN5172b(KeysightSweptGenerator):
    """Manual: https://www.keysight.com/vn/en/support/N5182B/mxg-x-series-rf-vector-signal-generator-9-khz-6-ghz.html"""

@instrument_model("vsg", "keysight-n5181b")
class KeysightN5181b(KeysightSweptGenerator):
    """Manual: https://www.keysight.com/vn/en/support/N5182B/mxg-x-series-rf-vector-signal-generator-9-khz-6-ghz.html"""

@instrument_model("vsg", "keysight-n5182b")
class KeysightN5182b(KeysightSweptGenerator):
    """Manual: https://www.keysight.com/vn/en/support/N5182B/mxg-x-series-rf-vector-signal-generator-9-khz-6-ghz.html"""
