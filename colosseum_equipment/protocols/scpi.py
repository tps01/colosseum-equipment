from __future__ import annotations

import re
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING

from colosseum.logging import get_logger

from colosseum_equipment.exceptions import (
    EquipmentCapabilityError,
    EquipmentResponseError,
    EquipmentTimeoutError,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from colosseum_equipment.transports.base import Transport

_logger = get_logger("colosseum.equipment")


def parse_float(text: str) -> float:
    match = re.search(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", text)
    if not match:
        raise EquipmentResponseError(f"No numeric value in response: {text!r}")
    return float(match.group(0))


def format_definite_length_block(payload: bytes) -> bytes:
    length = len(payload)
    digits = str(length)
    return f"#{len(digits)}{length}".encode("ascii") + payload


def parse_definite_length_block(data: bytes) -> bytes:
    if not data.startswith(b"#"):
        return data
    if len(data) < 2 or data[1:2] not in b"123456789":
        raise EquipmentResponseError("malformed or indefinite SCPI block header")
    digit_count = int(chr(data[1]))
    digits = data[2 : 2 + digit_count]
    if len(digits) != digit_count or not digits.isdigit():
        raise EquipmentResponseError("truncated or invalid SCPI block length")
    length = int(digits)
    start = 2 + digit_count
    if len(data) < start + length:
        raise EquipmentResponseError(
            f"truncated SCPI block: expected {length} payload bytes, got {len(data) - start}",
        )
    if data[start + length :].strip(b"\r\n"):
        raise EquipmentResponseError("unexpected trailing data after SCPI block")
    return data[start : start + length]


def _raise_empty_binary_block(buffer: bytearray) -> None:
    if len(buffer) >= 2 and buffer[0:1] == b"#" and buffer[1:2] in b"123456789":
        digit_count = int(chr(buffer[1]))
        header_len = 2 + digit_count
        if len(buffer) >= header_len:
            digits = bytes(buffer[2:header_len])
            if digits.isdigit():
                payload_len = int(digits)
                got = max(0, len(buffer) - header_len)
                raise EquipmentResponseError(
                    f"truncated SCPI block: expected {payload_len} payload bytes, got {got}",
                )
        raise EquipmentResponseError("truncated or invalid SCPI block length")
    raise EquipmentResponseError("malformed or indefinite SCPI block header")


def _extend_binary_block(buffer: bytearray, read_raw: object) -> None:
    chunk = read_raw()  # type: ignore[operator]
    if not chunk:
        _raise_empty_binary_block(buffer)
    buffer.extend(chunk)


def _binary_block_header_step(buffer: bytearray) -> str:
    """Return ``done`` or ``need_more`` for the definite-length header FSM."""
    if not buffer.startswith(b"#") or (len(buffer) >= 2 and buffer[1:2] not in b"123456789"):
        return "done"
    if len(buffer) < 2:
        return "need_more"
    digit_count = int(chr(buffer[1]))
    header_len = 2 + digit_count
    if len(buffer) < header_len:
        return "need_more"
    digits = bytes(buffer[2:header_len])
    if not digits.isdigit():
        return "done"
    total = header_len + int(digits)
    if len(buffer) >= total:
        return "done"
    return "need_more"


def validate_register_mask(mask: object) -> int:
    if isinstance(mask, bool) or not isinstance(mask, int) or not 0 <= mask <= 255:
        raise ValueError("mask must be an integer from 0 through 255")
    return int(mask)


class SCPIHelper:
    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def write(self, command: str) -> None:
        _logger.debug("SCPI write: %s", command)
        self._transport.write(command)

    def query(self, command: str) -> str:
        _logger.debug("SCPI query: %s", command)
        response = self._transport.query(command).strip()
        _logger.debug("SCPI response: %s", response[:200] + ("..." if len(response) > 200 else ""))
        return response

    def query_float(self, command: str) -> float:
        return parse_float(self._setting_value(command))

    def align_all(self, command: str, *, success_code: int) -> None:
        """Run one blocking alignment query with enough time for its status reply."""
        previous = getattr(self._transport, "_timeout", None)
        setter = getattr(self._transport, "set_timeout_s", None)
        if callable(setter) and previous is not None and previous < 600.0:
            try:
                setter(600.0)
                response = self.query(command)
            finally:
                setter(previous)
        else:
            response = self.query(command)
        try:
            status = float(response)
        except ValueError as exc:
            raise EquipmentResponseError(f"{command} returned an invalid alignment status: {response!r}") from exc
        if status != success_code:
            raise EquipmentResponseError(f"{command} alignment failed with status {response!r}")

    def _setting_value(self, query: str) -> str:
        value = self.query(query)
        # Some scopes echo the SCPI header when HEADER is enabled. Preserve
        # the setting value, not the echoed header, when restoring it later.
        header, separator, argument = value.partition(" ")
        requested = query.rstrip("?").lstrip(":").upper().split(":")
        echoed = header.lstrip(":").upper().split(":")
        if separator and len(requested) == len(echoed):
            for reply, part in zip(echoed, requested, strict=True):
                reply_name, part_name = reply.rstrip("0123456789"), part.rstrip("0123456789")
                if reply[len(reply_name):] != part[len(part_name):] or not (
                    reply_name.startswith(part_name) or part_name.startswith(reply_name)
                ):
                    return value
            return argument.strip()
        return value

    @contextmanager
    def temporary_settings(self, *settings: tuple[str, str]) -> Iterator[None]:
        """Temporarily select transfer settings, restoring even partially failed writes.

        Snapshot every value before changing anything. Only use for reversible
        transfer/selection settings, never acquisition or measurement configuration.
        """
        previous = []
        for command, _value in settings:
            try:
                value = self._setting_value(f"{command}?")
            except Exception as exc:
                raise EquipmentCapabilityError(
                    f"cannot snapshot {command}; prepare transfer settings explicitly",
                ) from exc
            if not value:
                raise EquipmentCapabilityError(f"empty {command}? response; cannot restore transfer setting")
            previous.append((command, value))
        attempted = 0
        try:
            for command, value in settings:
                attempted += 1
                self.write(f"{command} {value}")
            yield
        finally:
            failure = None
            for command, value in reversed(previous[:attempted]):
                try:
                    self.write(f"{command} {value}")
                except Exception as exc:
                    _logger.exception("Failed to restore instrument setting %s", command)
                    failure = exc
            if failure is not None:
                raise EquipmentResponseError("failed to restore instrument transfer settings") from failure

    def require_setting(self, command: str, expected: str) -> None:
        """Validate an operating setting without silently correcting it."""
        actual = self._setting_value(command).strip().strip('"').upper()
        if actual != expected.upper():
            raise EquipmentCapabilityError(
                f"{command} returned {actual!r}; configure {expected!r} explicitly before reading",
            )

    def write_binary_block(self, command_prefix: str, payload: bytes) -> None:
        block = format_definite_length_block(payload)
        write_raw = getattr(self._transport, "write_raw", None)
        if not callable(write_raw):
            raise EquipmentResponseError("Transport does not support binary block writes")
        # Raw writes bypass the transport's text terminator. End the SCPI
        # message explicitly so the next query cannot join the binary payload.
        write_raw(f"{command_prefix} ".encode("ascii") + block + b"\n")

    def read_binary_block(self, command: str) -> bytes:
        """Read a definite-length IEEE 488.2 binary block after ``command``.

        Continues calling the transport ``read_raw`` until the header length is
        satisfied so large IQ transfers are not truncated by a single read size.
        An empty ``read_raw`` is treated as EOF/no progress.
        """
        read_raw = getattr(self._transport, "read_raw", None)
        if not callable(read_raw):
            raise EquipmentResponseError("Transport does not support binary block reads")
        self.write(command)
        buffer = bytearray()
        _extend_binary_block(buffer, read_raw)
        while True:
            step = _binary_block_header_step(buffer)
            if step == "done":
                return parse_definite_length_block(bytes(buffer))
            if step == "need_more":
                _extend_binary_block(buffer, read_raw)
                continue
            raise AssertionError(f"unexpected binary-block step {step!r}")

    def status_byte(self) -> int:
        """Read the IEEE 488.2 status byte (``*STB?``)."""
        return int(float(self.query("*STB?")))

    def esr(self) -> int:
        """Read and clear the event status register (``*ESR?``)."""
        return int(float(self.query("*ESR?")))

    def clear_status(self) -> None:
        """Clear status registers (``*CLS``)."""
        self.write("*CLS")

    def identify(self) -> str:
        return self.query("*IDN?")

    def reset(self) -> None:
        self.write("*RST")

    def self_test(self) -> int:
        return self._query_integer("*TST?")

    def set_ese(self, *, mask: int) -> None:
        self.write(f"*ESE {validate_register_mask(mask)}")

    def get_ese(self) -> int:
        return self._query_integer("*ESE?", byte=True)

    def set_sre(self, *, mask: int) -> None:
        self.write(f"*SRE {validate_register_mask(mask)}")

    def get_sre(self) -> int:
        return self._query_integer("*SRE?", byte=True)

    def opc(self) -> None:
        self.write("*OPC")

    def wait_opc(self) -> None:
        if (result := self._query_integer("*OPC?")) != 1:
            raise EquipmentResponseError(f"*OPC? returned {result}; expected 1")

    def wait_opc_within(self, timeout_s: float, *, label: str) -> None:
        """Block on one strict ``*OPC?`` for up to ``timeout_s``; a timed-out query is never retried.

        The transport timeout is restored afterwards. After a timeout the transport is flushed, so a
        late reply cannot be read as the answer to a later query.
        """
        transport = self._transport
        setter = getattr(transport, "set_timeout_s", None)
        previous = getattr(transport, "_timeout", None)
        try:
            if callable(setter):
                setter(float(timeout_s))
            self.wait_opc()
        except EquipmentResponseError:
            raise
        except Exception as exc:
            flush = getattr(transport, "flush", None)
            if callable(flush):
                with suppress(Exception):
                    flush()
            raise EquipmentTimeoutError(f"{label} did not complete within {timeout_s}s") from exc
        finally:
            if callable(setter) and previous is not None:
                with suppress(Exception):
                    setter(float(previous))

    def checked_write(self, command: str, *, label: str) -> None:
        """Write an option-dependent setting, then surface a queued instrument error."""
        self.drain_error_queue()
        self.write(command)
        errors = [entry for entry in self.drain_error_queue() if not is_no_error(entry)]
        if errors:
            raise EquipmentCapabilityError(f"{label} rejected {command}: {errors[0]}")

    def wait_to_continue(self) -> None:
        self.write("*WAI")

    def _query_integer(self, command: str, *, byte: bool = False) -> int:
        response = self._setting_value(command)
        if not re.fullmatch(r"[+-]?[0-9]+", response):
            raise EquipmentResponseError(f"{command} returned an invalid integer: {response!r}")
        try:
            value = int(response)
        except ValueError as exc:
            raise EquipmentResponseError(f"{command} returned an invalid integer: {response!r}") from exc
        if byte and not 0 <= value <= 255:
            raise EquipmentResponseError(f"{command} returned a mask outside 0 through 255: {value}")
        return value

    def drain_error_queue(self, *, max_errors: int = 50) -> list[str]:
        """Drain SCPI system error queue until empty or ``max_errors``.

        Uses ``SYST:ERR?``; stops when code is 0 / "No error".
        """
        errors: list[str] = []
        for _ in range(max(1, max_errors)):
            raw = self.query("SYST:ERR?")
            errors.append(raw)
            code_part = raw.split(",", 1)[0].strip()
            try:
                code = int(float(code_part))
            except ValueError:
                code = -1
            if code == 0:
                break
        return errors


def is_no_error(entry: str) -> bool:
    """True for a ``0,"No error"`` style ``SYST:ERR?`` reply."""
    try:
        return int(float(entry.split(",", 1)[0])) == 0
    except ValueError:
        return False


def wait_opc(scpi: SCPIHelper) -> None:
    scpi.query("*OPC?")
