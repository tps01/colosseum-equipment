"""Rigol RSA3000 and RSA5000 analyzers in the general-purpose spectrum analyzer (GPSA) mode.

Manuals: RSA3000 and RSA5000 programming guides
(https://download.rigol.com/en/Manual/Spectrum%20Analyzer/RSA5000/RSA5000_ProgrammingGuide_EN.pdf).
"""

from __future__ import annotations

from colosseum_equipment.instruments.speca.rigol_dsa import RigolDsa


class RigolRsa(RigolDsa):
    """GPSA subset. RTSA, EMI and other personalities use other command sets and are not driven.

    Differences from the DSA family: more traces and markers (the instrument still
    rejects a number its options do not provide), the GPSA trigger sources
    (``EXT1``, ``EXT2``, ``FMT`` and ``POW`` besides ``IMM`` and ``VID``) and no
    scalar channel-power fetch (``CONF:MCHP`` has no documented ``FETC`` result).
    Trigger delay is refused because ``TRIG:SEQ:HOLD`` and ``TRIG:SEQ:VID:DEL`` are
    different controls. Auto-detection routes these models to ``rtsa``; this class
    serves explicitly configured ``speca`` rows.
    """

    _max_trace = 6
    _marker_count = 10
    _trigger_sources = frozenset({"IMM", "VID", "EXT1", "EXT2", "FMT", "POW"})
    _chp_query = None
