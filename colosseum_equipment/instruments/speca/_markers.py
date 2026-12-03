"""Marker operations shared by analyzers whose delta markers use ``CALC:MARK<n>:MODE``."""

from __future__ import annotations

from colosseum_equipment.instruments.speca.generic import GenericSpecA


class ModeMarkerSpecA(GenericSpecA):
    """Validated marker numbers and mode-based delta markers.

    Delta readings are valid only while the marker is in delta mode, so the reads
    require that mode (and dBm for power) instead of silently returning an
    absolute value. Families that document a reference command allow
    ``set_marker_delta_reference``; the others refuse it.
    """

    _marker_count = 4

    def _marker(self, marker: int) -> str:
        if isinstance(marker, bool) or not isinstance(marker, int) or not 1 <= marker <= self._marker_count:
            raise ValueError(f"{self._model} marker number must be 1..{self._marker_count}")
        return f"CALC:MARK{marker}"

    def next_peak_right(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker(marker)}:MAX:RIGH")

    def next_peak_left(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker(marker)}:MAX:LEFT")

    def next_highest_peak(self, marker: int = 1) -> None:
        self._scpi.write(f"{self._marker(marker)}:MAX:NEXT")

    def set_marker_to_center(self, marker: int = 1) -> None:
        command = self._marker(marker)
        center = self._scpi.query_float("FREQ:CENT?")
        self._scpi.write(f"{command}:X {center:.6f}")

    def toggle_delta_marker(self, marker: int, enabled: bool) -> None:
        self._scpi.write(f"{self._marker(marker)}:MODE {'DELT' if enabled else 'POS'}")

    def measure_marker_delta_frequency(self, marker: int = 1) -> float:
        command = self._marker(marker)
        self._scpi.require_setting(f"{command}:MODE?", "DELT")
        return self._scpi.query_float(f"{command}:X?")

    def measure_marker_delta_power(self, marker: int = 1) -> float:
        command = self._marker(marker)
        self._scpi.require_setting("UNIT:POW?", "DBM")
        self._scpi.require_setting(f"{command}:MODE?", "DELT")
        return self._scpi.query_float(f"{command}:Y?")
