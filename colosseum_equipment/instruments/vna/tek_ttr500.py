"""Tektronix TTR500 series VNA (SCPI).

The driver lives with the shared channel-prefixed implementation in ``rohde_znb``.
"""

from colosseum_equipment.instruments.vna.rohde_znb import TekTtr500Vna

__all__ = ["TekTtr500Vna"]
