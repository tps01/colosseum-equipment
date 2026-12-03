"""Catalog models from the programming-manual spreadsheet.

Each class names its family driver. Operations the manual does not document
raise a capability error before any command is sent. The class docstring is
the manual link.
"""

from __future__ import annotations

from colosseum_equipment.instruments.psu.bench import KeysightN6705A
from colosseum_equipment.instruments.psu.rigol_dp800 import RigolDp700, RigolDp800
from colosseum_equipment.instruments.psu.rigol_dp900 import RigolDp900, RigolDp1116, RigolDp2031
from colosseum_equipment.instruments.psu.siglent_spd_single import SiglentSpd3303, SiglentSpdSingle
from colosseum_equipment.instruments.registry import instrument_model


@instrument_model("psu", "rigol-dp811")
class RigolDp811(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    One output; remote sense on CH1. LAN and RS-232 need the installed interface option.
    """

    _sense_channels = (1,)


@instrument_model("psu", "rigol-dp813")
class RigolDp813(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    One output; remote sense on CH1. LAN and RS-232 need the installed interface option.
    """

    _sense_channels = (1,)


@instrument_model("psu", "rigol-dp821")
class RigolDp821(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Two outputs; remote sense on CH2 only. LAN and RS-232 need the installed interface option.
    """

    _outputs = 2
    _sense_channels = (2,)


@instrument_model("psu", "rigol-dp821a")
class RigolDp821a(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Two outputs; remote sense on CH2 only. LAN and RS-232 are standard.
    """

    _outputs = 2
    _sense_channels = (2,)


@instrument_model("psu", "rigol-dp822")
class RigolDp822(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Two outputs; remote sense on CH2 only. LAN and RS-232 need the installed interface option.
    """

    _outputs = 2
    _sense_channels = (2,)


@instrument_model("psu", "rigol-dp831")
class RigolDp831(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Three outputs; tracking on CH2/CH3 only; no remote sense. LAN and RS-232 need the
    installed interface option.
    """

    _outputs = 3
    _tracking_channels = (2, 3)


@instrument_model("psu", "rigol-dp832")
class RigolDp832(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Three outputs; tracking on CH1/CH2 only; no remote sense. LAN and RS-232 need the
    installed interface option.
    """

    _outputs = 3
    _tracking_channels = (1, 2)


@instrument_model("psu", "rigol-dp832a")
class RigolDp832a(RigolDp800):
    """Manual: https://www.rigolna.com/products/dc-power-loads/dp800/

    Three outputs; tracking on CH1/CH2 only; no remote sense. LAN and RS-232 are standard.
    """

    _outputs = 3
    _tracking_channels = (1, 2)


@instrument_model("psu", "rigol-dp711")
class RigolDp711(RigolDp700):
    """Manual: https://www.batronix.com/files/Rigol/Labornetzteile/DP700/DP700_ProgrammingGuide_EN.pdf

    RS-232, 30 V/5 A. Default RS-232 is 9600 baud with LF line ends.
    """


@instrument_model("psu", "rigol-dp712")
class RigolDp712(RigolDp700):
    """Manual: https://www.batronix.com/files/Rigol/Labornetzteile/DP700/DP700_ProgrammingGuide_EN.pdf

    RS-232, 50 V/3 A. Default RS-232 is 9600 baud with LF line ends.
    """


@instrument_model("psu", "rigol-dp932u")
class RigolDp932u(RigolDp900):
    """Manual: https://download.rigol.com/en/Manual/DC%20Power%26Loads/DP900/DP900_ProgrammingGuide_en.pdf

    Three outputs. USB Device and LAN.
    """


@instrument_model("psu", "rigol-dp932a")
class RigolDp932a(RigolDp900):
    """Manual: https://download.rigol.com/en/Manual/DC%20Power%26Loads/DP900/DP900_ProgrammingGuide_en.pdf

    Three outputs. USB Device and LAN.
    """


@instrument_model("psu", "rigol-dp2000")
class RigolDp2000(RigolDp2031):
    """Manual: https://download.rigol.com/en/Manual/DC%20Power%26Loads/DP2000/DP2000_ProgrammingGuide_EN.pdf

    The documented model is DP2031 (three outputs). USB Device, LAN and RS-232. An RS-232
    row needs explicit `baudrate` and `line_ending`.
    """


@instrument_model("psu", "rigol-dp1116a")
class RigolDp1116a(RigolDp1116):
    """Manual: https://www.batronix.com/files/Rigol/Labornetzteile/DP1116A/DP1116A_ProgrammingGuide_EN.pdf

    One output. USB Device, LAN and GPIB.
    """


@instrument_model("psu", "siglent-spd3303x")
class SiglentSpd3303x(SiglentSpd3303):
    """Manual: https://siglentna.com/wp-content/uploads/dlm_uploads/2022/11/SPD3303X_QuickStart_E02A.pdf

    USBTMC and LAN.
    """


@instrument_model("psu", "siglent-spd3303x-e")
class SiglentSpd3303xE(SiglentSpd3303):
    """Manual: https://siglentna.com/wp-content/uploads/dlm_uploads/2022/11/SPD3303X_QuickStart_E02A.pdf

    USBTMC and LAN.
    """


@instrument_model("psu", "siglent-spd3303c")
class SiglentSpd3303c(SiglentSpd3303):
    """Manual: https://siglentna.com/wp-content/uploads/dlm_uploads/2024/10/SPD3303C_QuickStart_E02A.pdf

    USBTMC only. No direct power query is documented, so power is voltage times current.
    """

    def measure_power_w(self, *, channel: int = 1) -> float:
        return self.measure_voltage(channel=channel) * self.measure_current(channel=channel)


@instrument_model("psu", "siglent-spd1168x")
class SiglentSpd1168x(SiglentSpdSingle):
    """Manual: https://siglentna.com/wp-content/uploads/dlm_uploads/2025/06/SPD1000X_UserManual_E03B_0613.pdf

    16 V/8 A. USBTMC and LAN.
    """


@instrument_model("psu", "siglent-spd1305x")
class SiglentSpd1305x(SiglentSpdSingle):
    """Manual: https://siglentna.com/wp-content/uploads/dlm_uploads/2025/06/SPD1000X_UserManual_E03B_0613.pdf

    30 V/5 A. USBTMC and LAN.
    """


@instrument_model("psu", "keysight-n6705c")
class KeysightN6705c(KeysightN6705A):
    """Manual: https://www.keysight.com/us/en/assets/9018-04227/service-manuals/9018-04227.pdf

    Inherits the confirmed N6705A subset.
    """
