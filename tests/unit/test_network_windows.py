"""Unit tests for Windows IPv4 adapter unicast walking."""

from __future__ import annotations

import ctypes
import socket

from colosseum_equipment.network.bindings import IPv4NetworkBinding
from colosseum_equipment.network.windows import (
    _IP_ADAPTER_ADDRESSES,
    _IP_ADAPTER_UNICAST_ADDRESS,
    _walk_unicast_bindings,
)

_SOCKADDR_IN_LEN = 16


def _sockaddr_in(address: str) -> ctypes.Array[ctypes.c_ubyte]:
    raw = socket.AF_INET.to_bytes(2, "little") + b"\x00\x00" + socket.inet_aton(address) + b"\x00" * 8
    return (ctypes.c_ubyte * _SOCKADDR_IN_LEN).from_buffer_copy(raw)


def _unicast(prefix: int, sockaddr: ctypes.Array[ctypes.c_ubyte]) -> _IP_ADAPTER_UNICAST_ADDRESS:
    entry = _IP_ADAPTER_UNICAST_ADDRESS()
    entry.Address.lpSockaddr = ctypes.addressof(sockaddr)
    entry.Address.iSockaddrLength = _SOCKADDR_IN_LEN
    entry.OnLinkPrefixLength = prefix
    return entry


def test_walk_unicast_bindings_reads_linked_ipv4_sockaddrs() -> None:
    first_addr = _sockaddr_in("192.168.10.20")
    second_addr = _sockaddr_in("10.1.2.3")
    first = _unicast(24, first_addr)
    second = _unicast(8, second_addr)
    first.Next = ctypes.pointer(second)

    adapter = _IP_ADAPTER_ADDRESSES()
    adapter.FirstUnicastAddress = ctypes.addressof(first)

    assert _walk_unicast_bindings(adapter, interface="Ethernet") == [
        IPv4NetworkBinding(
            interface="Ethernet",
            address="192.168.10.20",
            network="192.168.10.0",
            prefix=24,
        ),
        IPv4NetworkBinding(
            interface="Ethernet",
            address="10.1.2.3",
            network="10.0.0.0",
            prefix=8,
        ),
    ]
