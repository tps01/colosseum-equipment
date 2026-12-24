"""Windows IPv4 interface binding collection."""

from __future__ import annotations

import ctypes
import ipaddress
import socket
from ctypes import wintypes
from typing import Any

from .bindings import IPv4NetworkBinding

# GetAdaptersAddresses reports IPv4 SOCKET_ADDRESS.iSockaddrLength as sizeof(SOCKADDR_IN).
_SOCKADDR_IN_LEN = 16


def _iphlpapi() -> Any:  # noqa: ANN401
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        raise OSError("Windows API unavailable")
    return windll.iphlpapi


class _IP_ADAPTER_ADDRESSES(ctypes.Structure):
    pass


_IP_ADAPTER_ADDRESSES._fields_ = [
    ("Length", wintypes.ULONG),
    ("IfIndex", wintypes.DWORD),
    ("Next", ctypes.POINTER(_IP_ADAPTER_ADDRESSES)),
    ("AdapterName", ctypes.c_char_p),
    ("FirstUnicastAddress", ctypes.c_void_p),
    ("FirstAnycastAddress", ctypes.c_void_p),
    ("FirstMulticastAddress", ctypes.c_void_p),
    ("FirstDnsServerAddress", ctypes.c_void_p),
    ("DnsSuffix", wintypes.LPWSTR),
    ("Description", wintypes.LPWSTR),
    ("FriendlyName", wintypes.LPWSTR),
    ("PhysicalAddress", wintypes.BYTE * 8),
    ("PhysicalAddressLength", wintypes.DWORD),
    ("Flags", wintypes.DWORD),
    ("Mtu", wintypes.DWORD),
    ("IfType", wintypes.DWORD),
    ("OperStatus", wintypes.DWORD),
    ("Ipv6IfIndex", wintypes.DWORD),
    ("ZoneIndices", wintypes.DWORD * 16),
    ("FirstPrefix", ctypes.c_void_p),
]


class _SOCKET_ADDRESS(ctypes.Structure):
    _fields_ = [
        ("lpSockaddr", ctypes.c_void_p),
        ("iSockaddrLength", ctypes.c_int),
    ]


class _IP_ADAPTER_UNICAST_ADDRESS(ctypes.Structure):
    pass


_IP_ADAPTER_UNICAST_ADDRESS._fields_ = [
    ("Length", wintypes.ULONG),
    ("Flags", wintypes.DWORD),
    ("Next", ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)),
    ("Address", _SOCKET_ADDRESS),
    ("PrefixOrigin", ctypes.c_int),
    ("SuffixOrigin", ctypes.c_int),
    ("DadState", ctypes.c_int),
    ("ValidLifetime", wintypes.ULONG),
    ("PreferredLifetime", wintypes.ULONG),
    ("LeaseLifetime", wintypes.ULONG),
    ("OnLinkPrefixLength", ctypes.c_ubyte),
]


def _adapter_interface_name(adapter: _IP_ADAPTER_ADDRESSES) -> str:
    name = adapter.FriendlyName or adapter.Description or adapter.AdapterName or ""
    if isinstance(name, bytes):
        return name.decode("utf-8", errors="replace")
    return str(name)


def _unicast_ipv4_binding(
    addr_struct: _IP_ADAPTER_UNICAST_ADDRESS,
    *,
    interface: str,
) -> IPv4NetworkBinding | None:
    sa = addr_struct.Address
    if sa.iSockaddrLength < _SOCKADDR_IN_LEN or not sa.lpSockaddr:
        return None
    sockaddr = (ctypes.c_ubyte * sa.iSockaddrLength).from_address(sa.lpSockaddr)
    family_value = int.from_bytes(sockaddr[0:2], "little")
    if family_value != socket.AF_INET:
        return None
    address = socket.inet_ntoa(bytes(sockaddr[4:8]))
    prefix = int(addr_struct.OnLinkPrefixLength) or 24
    try:
        iface = ipaddress.IPv4Interface(f"{address}/{prefix}")
    except ValueError:
        return None
    return IPv4NetworkBinding(
        interface=interface,
        address=str(iface.ip),
        network=str(iface.network.network_address),
        prefix=iface.network.prefixlen,
    )


def _walk_unicast_bindings(
    adapter: _IP_ADAPTER_ADDRESSES,
    *,
    interface: str,
) -> list[IPv4NetworkBinding]:
    bindings: list[IPv4NetworkBinding] = []
    first = adapter.FirstUnicastAddress
    unicast_ptr = ctypes.cast(first, ctypes.POINTER(_IP_ADAPTER_UNICAST_ADDRESS)) if first else None
    while unicast_ptr:
        addr_struct = unicast_ptr.contents
        binding = _unicast_ipv4_binding(addr_struct, interface=interface)
        if binding is not None:
            bindings.append(binding)
        unicast_ptr = addr_struct.Next
    return bindings


def _fetch_adapter_addresses_buffer() -> ctypes.Array[ctypes.c_char] | None:
    size = wintypes.ULONG(15000)
    buffer = ctypes.create_string_buffer(size.value)
    flags = 0
    family = socket.AF_INET
    result = _iphlpapi().GetAdaptersAddresses(
        family,
        flags,
        None,
        ctypes.byref(_IP_ADAPTER_ADDRESSES.from_buffer(buffer)),
        ctypes.byref(size),
    )
    if result == 111:
        buffer = ctypes.create_string_buffer(size.value)
        result = _iphlpapi().GetAdaptersAddresses(
            family,
            flags,
            None,
            ctypes.byref(_IP_ADAPTER_ADDRESSES.from_buffer(buffer)),
            ctypes.byref(size),
        )
    if result != 0:
        return None
    return buffer


def list_ipv4_network_bindings() -> list[IPv4NetworkBinding]:
    bindings: list[IPv4NetworkBinding] = []
    try:
        buffer = _fetch_adapter_addresses_buffer()
        if buffer is None:
            return bindings
        adapter = _IP_ADAPTER_ADDRESSES.from_buffer(buffer)
        while True:
            interface = _adapter_interface_name(adapter)
            bindings.extend(_walk_unicast_bindings(adapter, interface=interface))
            next_adapter = adapter.Next
            if not next_adapter:
                break
            adapter = next_adapter.contents
    except (AttributeError, OSError, ValueError):
        return bindings
    return bindings
