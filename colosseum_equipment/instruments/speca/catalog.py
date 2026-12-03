"""Catalog models from the programming-manual spreadsheet.

Each class binds a slug to a family base and its documented command subset;
commands outside that subset raise `EquipmentCapabilityError`. The class
docstring is the manual link.
"""

from __future__ import annotations

from colosseum_equipment.instruments.speca.rigol_dsa import RigolDsa, rigol_model
from colosseum_equipment.instruments.speca.rigol_rsa import RigolRsa
from colosseum_equipment.instruments.speca.siglent_ssa import (
    SiglentSsa3000x,
    SiglentSsa3000xPlus,
    SiglentSsa5000aBase,
    ssa3000x_model,
    ssa3000x_plus_model,
    ssa5000a_model,
)


@rigol_model("rigol-dsa815")
class RigolDsa815(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-dsa815-tg")
class RigolDsa815Tg(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-dsa832")
class RigolDsa832(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-dsa875")
class RigolDsa875(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-dsa800e")
class RigolDsa800e(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-dsa1000")
class RigolDsa1000(RigolDsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@rigol_model("rigol-rsa3030")
class RigolRsa3030(RigolRsa):
    """Manual: https://www.rigolna.com/support/downloads/"""

@rigol_model("rigol-rsa3045")
class RigolRsa3045(RigolRsa):
    """Manual: https://www.rigolna.com/support/downloads/"""

@rigol_model("rigol-rsa5065")
class RigolRsa5065(RigolRsa):
    """Manual: https://www.rigolna.com/support/downloads/"""


@ssa3000x_model("siglent-ssa3021x")
class SiglentSsa3021x(SiglentSsa3000x):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""


@ssa3000x_model("siglent-ssa3032x")
class SiglentSsa3032x(SiglentSsa3000x):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""


@ssa3000x_plus_model("siglent-ssa3021x-plus")
class SiglentSsa3021xPlus(SiglentSsa3000xPlus):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""


@ssa3000x_plus_model("siglent-ssa3032x-plus")
class SiglentSsa3032xPlus(SiglentSsa3000xPlus):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""


@ssa3000x_plus_model("siglent-ssa3075x-plus")
class SiglentSsa3075xPlus(SiglentSsa3000xPlus):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""


@ssa5000a_model("siglent-ssa5000a")
class SiglentSsa5000a(SiglentSsa5000aBase):
    """Manual: https://siglentna.com/resources/documents/spectrum-analyzers/"""
