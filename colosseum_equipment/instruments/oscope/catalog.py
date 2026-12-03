"""Catalog models from the programming-manual spreadsheet.

The Rigol and Siglent classes are thin attribute holders over their family drivers
(``rigol_scope.py``, ``siglent_sds1000x_e.py``, ``siglent_sds.py``). Each family sends only manual-backed commands and
refuses the rest before any I/O. The class docstring names the manual.
"""

from __future__ import annotations

from colosseum_equipment.instruments.oscope._family import family_model
from colosseum_equipment.instruments.oscope.rigol_scope import (
    RigolDho800,
    RigolDho1000,
    RigolDs1000z,
    RigolDs2000aScope,
    RigolDs4000Scope,
    RigolDs70000Scope,
    RigolMso5000Scope,
    RigolMso8000Scope,
)
from colosseum_equipment.instruments.oscope.siglent_sds import SiglentSds
from colosseum_equipment.instruments.oscope.siglent_sds1000x_e import LEGACY_REFUSED, SiglentSds1000xE


@family_model("rigol-ds1054z")
class RigolDs1054z(RigolDs1000z):
    """RIGOL DS1000Z/MSO1000Z Programming Guide."""


@family_model("rigol-ds1074z")
class RigolDs1074z(RigolDs1000z):
    """RIGOL DS1000Z/MSO1000Z Programming Guide."""


@family_model("rigol-ds1104z")
class RigolDs1104z(RigolDs1000z):
    """RIGOL DS1000Z/MSO1000Z Programming Guide."""


@family_model("rigol-mso1074z")
class RigolMso1074z(RigolDs1000z):
    """RIGOL DS1000Z/MSO1000Z Programming Guide."""


@family_model("rigol-mso1104z")
class RigolMso1104z(RigolDs1000z):
    """RIGOL DS1000Z/MSO1000Z Programming Guide."""


@family_model("rigol-dho802")
class RigolDho802(RigolDho800):
    """RIGOL DHO800/DHO900 Programming Guide."""

    _fixed_channels = 2


@family_model("rigol-dho804")
class RigolDho804(RigolDho800):
    """RIGOL DHO800/DHO900 Programming Guide."""

    _fixed_channels = 4


@family_model("rigol-dho914")
class RigolDho914(RigolDho800):
    """RIGOL DHO800/DHO900 Programming Guide."""

    _fixed_channels = 4


@family_model("rigol-dho924")
class RigolDho924(RigolDho800):
    """RIGOL DHO800/DHO900 Programming Guide."""

    _fixed_channels = 4


@family_model("rigol-dho1074")
class RigolDho1074(RigolDho1000):
    """RIGOL DHO1000/DHO4000 Programming Guide."""


@family_model("rigol-dho1104")
class RigolDho1104(RigolDho1000):
    """RIGOL DHO1000/DHO4000 Programming Guide."""


@family_model("rigol-ds2000a")
class RigolDs2000a(RigolDs2000aScope):
    """RIGOL DS2000A/MSO2000A Programming Guide."""


@family_model("rigol-ds4000")
class RigolDs4000(RigolDs4000Scope):
    """RIGOL DS4000/MSO4000 Programming Guide."""


@family_model("rigol-mso5000")
class RigolMso5000(RigolMso5000Scope):
    """RIGOL MSO5000 Programming Guide."""


@family_model("rigol-mso8000")
class RigolMso8000(RigolMso8000Scope):
    """RIGOL MSO8000 Programming Guide."""


@family_model("rigol-ds70000")
class RigolDs70000(RigolDs70000Scope):
    """RIGOL DS70000 Programming Guide."""


@family_model("siglent-sds1102x-e", refused=LEGACY_REFUSED)
class SiglentSds1102xE(SiglentSds1000xE):
    """Siglent SDS1000X-E programming guide EN02E."""

    _fixed_channels = 2


@family_model("siglent-sds1104x-e", refused=LEGACY_REFUSED)
class SiglentSds1104xE(SiglentSds1000xE):
    """Siglent SDS1000X-E programming guide EN02E."""

    _fixed_channels = 4


@family_model("siglent-sds1202x-e", refused=LEGACY_REFUSED)
class SiglentSds1202xE(SiglentSds1000xE):
    """Siglent SDS1000X-E programming guide EN02E."""

    _fixed_channels = 2


@family_model("siglent-sds1204x-e", refused=LEGACY_REFUSED)
class SiglentSds1204xE(SiglentSds1000xE):
    """Siglent SDS1000X-E programming guide EN02E."""

    _fixed_channels = 4

@family_model("siglent-sds2000x-plus", refused=("set_record_length",))
class SiglentSds2000xPlus(SiglentSds):
    """SDS Series Programming Guide EN11D (SDS2000X Plus)."""


@family_model("siglent-sds5000x", refused=("set_record_length",))
class SiglentSds5000x(SiglentSds):
    """SDS Series Programming Guide EN11D (SDS5000X)."""


@family_model("siglent-sds6000a", refused=("set_record_length",))
class SiglentSds6000a(SiglentSds):
    """SDS Series Programming Guide EN11D (SDS6000A)."""


@family_model("siglent-sds7000a", refused=("set_record_length",))
class SiglentSds7000a(SiglentSds):
    """SDS7000A Programming Guide EN11G."""


@family_model("siglent-sds800x-hd", refused=("set_record_length",))
class SiglentSds800xHd(SiglentSds):
    """SDS800X HD Programming Guide EN11G."""
