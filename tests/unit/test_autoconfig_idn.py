"""Unit tests for autoconfig *IDN? classification."""

from __future__ import annotations

import pytest
from colosseum_equipment.autoconfig.idn_registry import classify_idn


def test_tier1_vendor_models() -> None:
    match = classify_idn("Keysight Technologies,EDU34450A,MY123,1.0.0")
    assert match is not None
    assert match.kind == "dmm"
    assert match.model == "keysight-edu34450a"

    match = classify_idn("TDK-Lambda,GENESYS-28-80,1,1.2")
    assert match is not None
    assert match.kind == "psu"
    assert match.model == "tdk-genesys"

    match = classify_idn("Agilent Technologies,E4438C,US0001,1.0")
    assert match is not None
    assert match.kind == "vsg"
    assert match.model == "keysight-esg"


@pytest.mark.parametrize("model", ["DSA71254", "DSA71254B", "DSA71254C"])
def test_dsa71254_is_tektronix_and_a_keysight_reply_is_not_classified(model: str) -> None:
    match = classify_idn(f"TEKTRONIX,{model},B010001,CF:91.1CT FV:6.7.0")
    assert match is not None
    assert (match.kind, match.model) == ("oscope", "tektronix-dsa71254")
    assert classify_idn(f"Keysight Technologies,{model},US1,1.0") is None


def test_tier2_generic_heuristics() -> None:
    match = classify_idn("ACME,DMM-1000,1,1")
    assert match is not None
    assert match.kind == "dmm"
    assert match.model == "generic"


def test_unknown_idn_returns_none() -> None:
    assert classify_idn("UNKNOWN,WIDGET,1,1") is None
    assert classify_idn("") is None
    assert classify_idn("ACME,GEN30-50,1,1") is None


@pytest.mark.parametrize(
    "identity",
    [
        "TDK-Lambda,Z20-30,25B1234,1.0-C1",
        "TDK-Lambda,UNKNOWN,GEN60-25,1.0",
        "ACME,UNKNOWN,SIGNAL GENERATOR,1.0",
        "ACME,UNKNOWN,1,POWER SUPPLY",
    ],
)
def test_autoconfig_requires_model_evidence(identity: str) -> None:
    assert classify_idn(identity) is None


@pytest.mark.parametrize("model", ["G40-85", "GH40-38", "GS40-85", "GBS40-85"])
def test_lambda_genesys_plus_model_identifies_the_scpi_driver(model: str) -> None:
    match = classify_idn(f"TDK-Lambda,{model},1234,G:1.2")
    assert match is not None
    assert (match.kind, match.model) == ("psu", "tdk-genesys")


def test_lambda_gen_family_maps_to_genesys_scpi() -> None:
    identities = (
        "LAMBDA,GEN60-25-LAN,S/N:26M5470,REV:1U:4.0-AP17",
        "LAMBDA,GENH12.5-60-LAN,1,1",
        "LAMBDA_GEN30-50",
        "LAMBDA_GEN30-80",
        "LAMBDA_GEN40-38-IEEE",
        "LAMBDA_GENH40-19-IEMD",
        "LAMBDA, GEN30-50",
    )
    for identity in identities:
        match = classify_idn(identity)
        assert match is not None, identity
        assert (match.kind, match.model) == ("psu", "tdk-genesys")


def test_rohde_idn_fswp_before_fsw() -> None:
    fswp = classify_idn("Rohde&Schwarz,FSWP,100123,1.0")
    assert fswp is not None
    assert fswp.kind == "phasenoiseanalyzer"
    assert fswp.model == "rohde-fswp"
    fsw = classify_idn("Rohde&Schwarz,FSW-26,200123,1.0")
    assert fsw is not None
    assert fsw.kind == "speca"
    assert fsw.model == "rohde-fsw"
    smbv = classify_idn("Rohde&Schwarz,SMBV100B,300123,1.0")
    assert smbv is not None
    assert smbv.kind == "vsg"
    assert smbv.model == "rohde-smbv100b"


def test_catalog_idn_prefers_the_longer_model_token() -> None:
    dp832a = classify_idn("RIGOL TECHNOLOGIES,DP832A,DP8A0001,00.01.01")
    assert dp832a is not None
    assert dp832a.model == "rigol-dp832a"
    dp832 = classify_idn("RIGOL TECHNOLOGIES,DP832,DP800001,00.01.01")
    assert dp832 is not None
    assert dp832.model == "rigol-dp832"
    plus = classify_idn("Siglent Technologies,SSA3021X Plus,1,1")
    assert plus is not None
    assert plus.model == "siglent-ssa3021x-plus"
    plain = classify_idn("Siglent Technologies,SSA3021X,1,1")
    assert plain is not None
    assert plain.model == "siglent-ssa3021x"
    scope = classify_idn("TEKTRONIX,MDO3024,C0001,1.0")
    assert scope is not None
    assert scope.kind == "oscope"
    assert scope.model == "tektronix-mdo3024"


def test_classify_tek_rsa5115b() -> None:
    match = classify_idn("TEKTRONIX,RSA5115B,B010100,1.0.0")
    assert match is not None
    assert match.kind == "rtsa"
    assert match.model == "tektronix-rsa5115b"
    family = classify_idn("TEKTRONIX,RSA5103B,B010100,1.0.0")
    assert family is not None
    assert family.model == "tektronix-rsa5100b"


def test_inventory_exact_models_resolve_to_registered_builders() -> None:
    from colosseum_equipment.autoconfig.idn_registry import _INVENTORY_MODELS
    from colosseum_equipment.instruments.registry import registered_models

    manufacturers = {
        "anritsu": "ANRITSU",
        "gwinstek": "GW INSTEK",
        "ametek": "AMETEK",
        "keysight": "Agilent Technologies",
        "rohde": "Rohde&Schwarz",
        "keithley": "KEITHLEY INSTRUMENTS INC.",
        "tektronix": "TEKTRONIX",
        "chroma": "CHROMA",
        "srs": "Stanford Research Systems",
        "teledyne": "Teledyne LeCroy",
        "bk": "B&K Precision",
        "itech": "ITECH",
    }
    for token, (kind, model) in _INVENTORY_MODELS.items():
        vendor = manufacturers[model.split("-", 1)[0]]
        # Keithley uses MODEL prefixes; model identifiers cannot match serial numbers.
        field = f"MODEL {token}" if model.startswith("keithley-") else token
        match = classify_idn(f"{vendor},{field},123,1.0")
        assert match is not None, model
        assert (match.kind, match.model) == (kind, model)
        assert model in registered_models(kind)
        unknown = classify_idn(f"{vendor},UNKNOWN,{token},1.0")
        assert unknown is None or unknown.model != model
        unrelated = classify_idn(f"UNRELATED,{token},123,1.0")
        assert unrelated is None or unrelated.model != model


def test_bk_9115_and_keithley_2260b_identities() -> None:
    bk = classify_idn("B&K Precision, 9115, 00000000000004, V1.01-V1.00")
    assert bk is not None
    assert (bk.kind, bk.model) == ("psu", "bk-9115")
    at = classify_idn("B&K Precision,9115-AT,1,1.00")
    assert at is not None
    assert at.model == "bk-9115"
    # Issue 167: the bench unit puts the BK prefix in the model field.
    for identity in (
        "BK PRECISION, BK9115, 600422016726740093, 0.02-0.02",
        "B&K Precision,BK9115-AT,1,1.00",
    ):
        match = classify_idn(identity)
        assert match is not None, identity
        assert (match.kind, match.model) == ("psu", "bk-9115")
    assert classify_idn("ACME,WIDGET,9115,1") is None
    assert classify_idn("UNRELATED,9115,123,1.0") is None
    assert classify_idn("B&K Precision,9116,123,1.0") is None
    for identity in (
        "KEITHLEY INSTRUMENTS INC.,MODEL 2260B-30-72,01234567,01.02",
        "Keithley Instruments, 2260B-80-13, 1, 1.0",
        "KEITHLEY,2260B-30-36,1,1",
    ):
        match = classify_idn(identity)
        assert match is not None
        assert (match.kind, match.model) == ("psu", "keithley-2260b")


def test_itech_it8600_members_match_the_series() -> None:
    for member in ("IT8615", "IT8616"):
        match = classify_idn(f"ITECH,{member},123,1.0")
        assert match is not None, member
        assert (match.kind, match.model) == ("eload", "itech-it8600")
    chroma = classify_idn("CHROMA,8600,123,1.0")
    assert chroma is not None
    assert chroma.model == "chroma-8600"


def test_catalog_token_must_come_from_the_vendor_and_model_fields() -> None:
    # Family variants share the base model's SCPI; other vendors and serials never match.
    variant = classify_idn("Keysight,N9010B-OTHER,1,1")
    assert variant is not None
    assert variant.model == "keysight-n9010b"
    assert classify_idn("Keysight,WIDGET,N9010B,1") is None
    assert classify_idn("UNRELATED,N9010B,1,1") is None


def test_different_models_tied_at_the_longest_length_do_not_match() -> None:
    assert classify_idn("Keysight,N9010AN9010B,1,1") is None

def test_siglent_sdg7000a_family_identities() -> None:
    # SDG7000A units report their own model code, not the series name.
    for model_code in ("SDG7102A", "SDG7052A", "SDG7032A"):
        match = classify_idn(f"Siglent Technologies,{model_code},SDG1XAAD4R0004,1.1.1.35T")
        assert match is not None, model_code
        assert (match.kind, match.model) == ("asg", "siglent-sdg7000a")


def test_rigol_dsa832e_is_the_dsa800e_not_the_dsa832() -> None:
    for identity in (
        "RIGOL TECHNOLOGIES,DSA832E,DSA832E000001,00.01.02",
        "RIGOL TECHNOLOGIES,DSA832E-TG,DSA832E000001,00.01.02",
    ):
        match = classify_idn(identity)
        assert match is not None, identity
        assert (match.kind, match.model) == ("speca", "rigol-dsa800e")
    plain = classify_idn("RIGOL TECHNOLOGIES,DSA832,DSA8A000001,00.01.02")
    assert plain is not None
    assert plain.model == "rigol-dsa832"


def test_dp2031_resolves_to_the_dp2000_profile_and_spd3303x_c_stays_generic() -> None:
    dp = classify_idn("RIGOL TECHNOLOGIES,DP2031,DP2A000000001,00.01.01")
    assert dp is not None
    assert (dp.kind, dp.model) == ("psu", "rigol-dp2000")
    spd = classify_idn("Siglent Technologies,SPD3303X-C,SPD3XXXX0000001,1.01.01.02.05R1")
    assert spd is not None
    assert (spd.kind, spd.model) == ("psu", "generic")

@pytest.mark.parametrize(
    ("idn", "model"),
    [
        ("Rigol Technologies,DSG815,DSG8A1,00.01", "rigol-dsg800"),
        ("Rigol Technologies,DSG830,DSG8A2,00.01", "rigol-dsg800"),
        ("Rigol Technologies,DSG5122,DSG5A1,00.01", "rigol-dsg5000"),
        ("Rigol Technologies,DSG5208,DSG5A2,00.01", "rigol-dsg5000"),
        ("Rigol Technologies,DSG3060,DSG3A1,00.01", "rigol-dsg3060"),
        ("Rigol Technologies,DSG3060B,DSG3B1,00.01", "rigol-dsg3060b"),
        ("Rigol Technologies,DSG3136B,DSG3B2,00.01", "rigol-dsg3136b"),
        ("Siglent Technologies,SSG3021X,SSG3X1,1.01", "siglent-ssg3000x"),
        ("Siglent Technologies,SSG3032X,SSG3X2,1.01", "siglent-ssg3000x"),
        ("Siglent Technologies,SSG5060X-V,SSG5X1,1.01", "siglent-ssg5000x"),
        ("Siglent Technologies,SSG6082A,SSG6A1,1.01", "siglent-ssg6000a"),
    ],
)
def test_rigol_and_siglent_vsg_families_classify(idn: str, model: str) -> None:
    match = classify_idn(idn)
    assert match is not None
    assert (match.kind, match.model) == ("vsg", model)


def test_vsg_family_needles_ignore_serial_numbers() -> None:
    assert classify_idn("Acme,Unknown1,SSG5000001,1.0") is None
