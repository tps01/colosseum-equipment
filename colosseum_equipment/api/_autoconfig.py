"""Autoconfig entry point for ``col.equipment.autoconfig``."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any

from colosseum.config.loader import (
    ConfigError,
    ConfigStore,
    apply_raw_config,
    default_test_name,
)
from colosseum.context import apply_no_artifacts, get_context, init_context
from colosseum.logging import get_logger
from colosseum.logging.setup import setup_logging

from colosseum_equipment.autoconfig.discovery import discover_equipment_config
from colosseum_equipment.autoconfig.idn_registry import KIND_SECTIONS
from colosseum_equipment.autoconfig.toml_write import TomlWriteError, write_config_toml

_logger = get_logger("colosseum.equipment")

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from colosseum.context import RuntimeContext


def _raw_with_discovered_equipment(
    ctx: RuntimeContext,
    discovered: dict[str, Any],
) -> dict[str, Any]:
    """Replace scanned ``equipment`` kinds; keep other loaded sections and kinds."""
    if ctx.config is None:
        return discovered
    merged = deepcopy(ctx.config.raw())
    equipment = {
        kind: rows for kind, rows in merged.get("equipment", {}).items() if kind not in KIND_SECTIONS
    }
    equipment.update(deepcopy(discovered["equipment"]))
    merged["equipment"] = equipment
    return merged


def autoconfig(
    *,
    timeout: float | None = None,
    visa_library: str | None = None,
    blacklist: str | Sequence[str] | None = None,
    export_path: str | Path | None = None,
    no_artifacts: bool = False,
    qm: bool = False,
    gnss: bool = False,
    gpib_scan: bool = False,
    subnets: str | list[str] | None = None,
    exhaustive: bool = False,
) -> ConfigStore:
    """Scan VISA ``?*INSTR``, serial COM ports, and HTTP relays; build equipment config.

    Serial ASRL/COM ports try bare ``IDN?``, then Genesys ``ADR 6`` + ``IDN?`` if
    needed, then ``*IDN?`` across common bauds. VISA ASRL sessions enable CR
    termination. Hard ASRL open errors abort further baud tries on that port.
    Fluke handheld ``QM`` and GNSS vendor probes are off by default; pass
    ``qm=True`` / ``gnss=True`` to enable them after IDN fails. Pass
    ``gpib_scan=True`` to probe ``GPIB0`` primary addresses ``0``–``30`` when
    ``list_resources`` returned no GPIB names but a linux-gpib board appears
    present. ControlByWeb WebRelay and X-410 modules are probed over HTTP on
    local ARP-cache neighbors, and on ``subnets`` hosts when those are supplied.
    FTDI adapters are not discovered.

    When a config is already loaded, discovery replaces the equipment kinds it
    scans (for example ``psu``, ``dmm``, ``relay``). Loaded ``equipment``
    sections for other kinds (for example ``serial`` and ``jtag``) and other
    top-level tables (for example messaging, ``io``, ``colosseum.metadata``)
    stay as loaded. ``export_path`` still writes the discovered equipment TOML
    alone.

    :param timeout: Probe timeout in seconds. Defaults to 0.5 seconds for VISA
        and 1 second for direct serial and USBTMC probes. TCP port checks in
        the subnet search use at most 0.2 seconds.
    :type timeout: float | None, optional
    :param visa_library: Optional PyVISA ``ResourceManager`` library path (for example ``@ivi``).
    :type visa_library: str | None, optional
    :param blacklist: Interface name(s) or local IPv4 address(es) whose subnets are excluded
        from TCPIP autoconfig (GPIB/USB/ASRL are unaffected).
    :type blacklist: str | Sequence[str] | None, optional
    :param export_path: When set, write the generated config to this TOML file path.
    :type export_path: str | Path | None, optional
    :param no_artifacts: When ``True``, skip ``outputs/``, ``debug.log``, and on-disk SQLite.
    :type no_artifacts: bool, optional
    :param qm: When ``True``, probe Fluke handheld ``QM`` after serial IDN fails.
    :type qm: bool, optional
    :param gnss: When ``True``, run GNSS vendor probes after IDN (and QM if enabled) miss.
    :type gnss: bool, optional
    :param gpib_scan: When ``True``, sweep ``GPIB0::<pad>::INSTR`` for pads ``0``–``30``
        if enumeration listed no GPIB resources but board ``0`` looks present.
    :type gpib_scan: bool, optional
    :param subnets: IPv4 CIDR string or list of strings to search for standard
        VXI-11 and HiSLIP endpoints after VISA enumeration. The search defaults
        to addresses in the local ARP cache.
    :type subnets: str | list[str] | None, optional
    :param exhaustive: Check every usable address in the supplied subnets instead
        of using the ARP cache. Applies to the VISA TCPIP search and the HTTP
        relay search on those subnets. Local ARP HTTP relay probing still runs.
    :type exhaustive: bool, optional

    :returns: Normalized configuration store for discovered equipment.
    :rtype: ConfigStore

    :raises ConfigError: When PyVISA is unavailable, no resources are found, or none classify.
    :raises RuntimeError: When ``no_artifacts`` is set after runtime bootstrap.
    """
    _logger.info("Scanning VISA and serial ports for equipment")
    try:
        ctx = get_context()
    except RuntimeError:
        ctx = init_context(
            test_case_name=default_test_name(),
            config_path="(autoconfig)",
            no_artifacts=no_artifacts,
        )
    else:
        apply_no_artifacts(ctx, no_artifacts=no_artifacts)

    if ctx.logger is None:
        ctx.logger = setup_logging(ctx, console=True, file=False)

    result = discover_equipment_config(
        timeout=timeout,
        visa_library=visa_library,
        blacklist=blacklist,
        logger=ctx.logger,
        qm=qm,
        gnss=gnss,
        gpib_scan=gpib_scan,
        subnets=subnets,
        exhaustive=exhaustive,
    )
    raw = _raw_with_discovered_equipment(ctx, result.raw)
    store = apply_raw_config(ctx, raw, source_label="(autoconfig)")
    if export_path is not None:
        try:
            exported = write_config_toml(result.raw, export_path)
        except TomlWriteError as exc:
            raise ConfigError(str(exc)) from exc
        if ctx.logger is not None:
            ctx.logger.info("Autoconfig exported config to %s", exported)
        if ctx.db.is_initialized():
            ctx.db.insert_run_metadata("config_export_path", str(exported))
    return store
