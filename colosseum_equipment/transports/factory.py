from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from colosseum.exceptions import ProceduralFault
from colosseum.logging import get_logger

from colosseum_equipment.exceptions import EquipmentConnectionError
from colosseum_equipment.transports.http import HttpTransport
from colosseum_equipment.transports.sim import SimTransport

if TYPE_CHECKING:
    from colosseum_equipment.transports.base import Transport

_logger = get_logger("colosseum.equipment")
_COM_PORT = re.compile(r"COM(\d+):?", re.IGNORECASE)


def _open_failed(message: str) -> ProceduralFault:
    return ProceduralFault(message)


def _kind_address(kind: str) -> str | None:
    from colosseum_equipment.instruments.registry import kind_address_mode

    return kind_address_mode(kind)


def resolve_connection(kind: str, config: dict[str, Any]) -> tuple[str, str]:
    """Return ``(driver, address)`` for a config row.

    An explicit ``driver`` wins. Serial kinds (or ``kind`` address mode
    ``serial``) use the serial/ASRL path. An ``http`` kind (or an
    ``http(s)://`` resource) uses HTTP. For ``either`` kinds, a set ``port``
    selects serial (including when ``resource`` is also set — serial wins the
    tie-break and ``resource`` is ignored with a warning). A lone ``resource``
    on an ``either`` kind stays VISA. Visa-address kinds still default to VISA;
    a lone ``port`` does not flip them to serial. ``driver=serial`` still opens
    through pyVISA. ``resource`` and ``port`` both remain valid address fields;
    open uses the resolved address.
    """
    resource = str(config.get("resource") or "").strip()
    port = str(config.get("port") or "").strip()
    explicit = config.get("driver")
    kind_address = _kind_address(kind)
    if explicit not in (None, ""):
        driver = str(explicit).lower()
    elif kind == "serial" or kind_address == "serial":
        driver = "serial"
    elif kind_address == "http" or resource.startswith(("http://", "https://")):
        driver = "http"
    elif kind_address == "either" and port:
        driver = "serial"
        if resource:
            _logger.warning(
                "equipment.%s has port and resource with no driver; using serial port and ignoring resource",
                kind,
            )
    else:
        driver = "visa"
        if port and resource:
            _logger.warning(
                "equipment.%s has port and resource with no driver; using VISA resource and ignoring port",
                kind,
            )
    address = port or resource if driver == "serial" else resource or port
    return driver, address


def _line_baud(
    kind: str,
    config: dict[str, Any],
    *,
    line_mode: bool,
    resource: str,
    profile_baud: int | None = None,
) -> int | None:
    asrl = resource.upper().startswith("ASRL")
    if not line_mode and not (asrl and ("baudrate" in config or profile_baud)):
        return None
    if "baudrate" in config:
        return int(config["baudrate"])
    return profile_baud or (9600 if kind == "gnss" else 115200)


_LINE_ENDINGS = {"lf": "\n", "crlf": "\r\n"}
# Documented RS-232 profile per model slug: (default baudrate or None, line ending or None).
_SERIAL_PROFILES: dict[str, tuple[int | None, str | None]] = {
    "rigol-dp711": (9600, "\n"),
    "rigol-dp712": (9600, "\n"),
    "keysight-esg": (9600, "\n"),
    "keysight-e4407b": (9600, "\n"),
    "rohde-smiq04b": (9600, None),
    **dict.fromkeys(
        (
            "rigol-dp811",
            "rigol-dp813",
            "rigol-dp821",
            "rigol-dp821a",
            "rigol-dp822",
            "rigol-dp831",
            "rigol-dp832",
            "rigol-dp832a",
            "bk-9115",
        ),
        (None, "\r\n"),
    ),
}
# Their guides do not establish RS-232 framing, so the config must state it.
_SERIAL_EXPLICIT = frozenset(
    {
        "rigol-dp2000",
        "rigol-dsg3030",
        "rigol-dsg3060",
        "rigol-dsg3060b",
        "rigol-dsg3136b",
        "rigol-dsg800",
        "rigol-dsg5000",
        "siglent-ssg3000x",
        "siglent-ssg5000x",
        "siglent-ssg6000a",
    },
)


def _serial_profile(kind: str, config: dict[str, Any], resource: str) -> tuple[int | None, str | None]:
    """Return ``(default baudrate, line ending)`` for this row; an explicit config value wins."""
    ending: str | None = None
    explicit = config.get("line_ending")
    if explicit not in (None, ""):
        ending = _LINE_ENDINGS.get(str(explicit).lower())
        if ending is None:
            raise _open_failed(f"equipment.{kind} `line_ending` must be `lf` or `crlf`")
    baud: int | None = None
    model = str(config.get("model", "")).lower()
    address = resource.upper()
    if kind in {"psu", "vsg", "speca"} and address.startswith("ASRL"):
        if model in _SERIAL_EXPLICIT and ("baudrate" not in config or ending is None):
            raise _open_failed(f"{model} RS-232 requires explicit `baudrate` and `line_ending`")
        baud, default_ending = _SERIAL_PROFILES.get(model, (None, None))
        ending = ending or default_ending
    elif kind == "psu" and model == "keithley-2260b" and address.endswith("::SOCKET"):
        ending = ending or "\n"
    return baud, ending


def _open_visa(
    kind: str,
    equipment_id: int,
    config: dict[str, Any],
    *,
    raw_address: str,
    line_mode: bool,
    timeout: float,
    missing_field: str,
) -> Transport:
    from colosseum_equipment.transports.usbtmc import UsbtmcTransport, usbtmc_device_path
    from colosseum_equipment.transports.visa import VISATransport, normalize_visa_resource

    if not raw_address:
        raise _open_failed(f"equipment.{kind} id {equipment_id} missing `{missing_field}`")
    usbtmc_path = usbtmc_device_path(raw_address)
    if usbtmc_path is not None:
        return UsbtmcTransport(usbtmc_path, timeout=timeout)
    resource = normalize_visa_resource(raw_address)
    serial_line = line_mode or _COM_PORT.fullmatch(raw_address) is not None
    binary_load = kind == "eload" and str(config.get("model", "")).lower() == "bk-8500"
    if binary_load and not resource.upper().startswith("ASRL"):
        raise _open_failed("original B&K 8500 requires a COM/ASRL serial resource")
    serial_config = {"baudrate": 9600, **config} if binary_load else config
    visa_backend = config.get("visa_backend")
    sim_definition = config.get("sim_definition")
    visa_library = config.get("visa_library")
    profile_baud, line_ending = _serial_profile(kind, config, resource)
    extra: dict[str, Any] = {}
    if binary_load:
        extra["binary_mode"] = True
    if line_ending:
        extra["line_ending"] = line_ending
    return VISATransport(
        resource,
        timeout=timeout,
        visa_backend=str(visa_backend) if visa_backend is not None else None,
        sim_definition=str(sim_definition) if sim_definition is not None else None,
        visa_library=str(visa_library) if visa_library is not None else None,
        baudrate=_line_baud(
            kind, serial_config, line_mode=serial_line, resource=resource, profile_baud=profile_baud,
        ),
        line_mode=serial_line,
        **extra,
    )


def _native_transport(kind: str, driver: str, config: dict[str, Any]) -> Transport | None:
    from colosseum_equipment.transports.digilent import DRIVER, MODEL, DigilentConnection
    from colosseum_equipment.transports.tektronix_rsa import USB_RSA_MODELS, RsaApiTransport

    model = str(config.get("model", "")).lower()
    if driver == DRIVER or model == MODEL:
        if driver != DRIVER or kind not in {"oscope", "asg"}:
            raise _open_failed(f"Analog Discovery 3 equipment requires {DRIVER} and an oscope or asg row")
        return DigilentConnection(kind, config)

    usb_rsa = str(config.get("model", "")).lower() in USB_RSA_MODELS
    if usb_rsa and driver != "rsa-api":
        raise _open_failed("USB RSA models require driver=rsa-api and the installed Tektronix RSA API runtime")
    if driver == "rsa-api":
        if kind != "rtsa" or not usb_rsa:
            raise _open_failed("driver=rsa-api requires an explicit supported USB RSA rtsa model")
        return RsaApiTransport(config)
    if str(config.get("model", "")).lower() == "minicircuits-rcm-ztm":
        from colosseum_equipment.transports.minicircuits import open_rcm_transport

        if kind != "attn":
            raise _open_failed("RCM/ZTM transport requires an attn configuration row")
        return open_rcm_transport(driver, config)
    return None


def open_transport(kind: str, equipment_id: int, config: dict[str, Any]) -> Transport:
    driver, address = resolve_connection(kind, config)
    timeout = float(config.get("timeout", 5.0))
    _logger.debug(
        "open_transport kind=%s id=%s driver=%s timeout=%ss",
        kind, equipment_id, driver, timeout,
    )
    try:
        native = _native_transport(kind, driver, config)
        if native is not None:
            return native
        if driver == "sim":
            return SimTransport(kind, equipment_id, config)
        if driver == "visa":
            return _open_visa(
                kind,
                equipment_id,
                config,
                raw_address=address,
                line_mode=False,
                timeout=timeout,
                missing_field="resource",
            )
        if driver == "serial":
            return _open_visa(
                kind,
                equipment_id,
                config,
                raw_address=address,
                line_mode=True,
                timeout=timeout,
                missing_field="port",
            )
        if driver == "http":
            if not address:
                raise _open_failed(
                    f"equipment.{kind} id {equipment_id} missing `resource`",
                )
            return HttpTransport(
                address,
                timeout=timeout,
                username=str(config.get("username") or ""),
                password=str(config.get("password") or ""),
            )
        raise _open_failed(
            f"Unsupported driver `{driver}` for equipment.{kind} id {equipment_id}",
        )
    except ProceduralFault:
        raise
    except EquipmentConnectionError as exc:
        raise _open_failed(str(exc)) from exc
    except Exception as exc:
        raise _open_failed(
            f"Failed to open equipment.{kind} id {equipment_id}: {exc}",
        ) from exc
