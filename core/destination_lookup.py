"""Explicit, bounded OS name lookup; no connection, persistence or raw evidence."""
from __future__ import annotations

from enum import Enum
import ipaddress
from queue import Empty, Queue
import re
import socket
from threading import Event, Lock, Thread
from time import monotonic


class LookupResult(Enum):
    IPV4 = "ipv4"
    IPV6 = "ipv6"
    BOTH = "both"
    NONPUBLIC = "nonpublic"
    NO_ADDRESS = "no_address"
    TIMEOUT = "timeout"
    BUSY = "busy"
    CANCELLED = "cancelled"
    UNAVAILABLE = "unavailable"


_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_RESERVED_SUFFIXES = ("localhost", "local", "home.arpa", "onion", "internal",
                      "invalid", "test", "example", "alt")
_SLOT = Lock()
_LOOKUP_SECONDS = 2.0


def normalize_hostname(value: str) -> str | None:
    """Accept ASCII DNS host labels (including A-labels), not URLs or IP literals."""
    if not isinstance(value, str) or not value.isascii():
        return None
    # Do not silently trim pasted whitespace or any part of a malformed value.
    host = value.lower().removesuffix(".")
    if not 1 <= len(host) <= 253:
        return None
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        return None
    if labels[-1].isdigit() or not any(c.isalpha() for c in labels[-1]):
        return None
    if all(re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", label) for label in labels):
        return None
    # This excludes common non-public suffixes; syntax alone cannot certify a
    # publicly delegated name. The OS may have private overrides.
    if any(host == suffix or host.endswith("." + suffix) for suffix in _RESERVED_SUFFIXES):
        return None
    return host


def _classify(rows) -> LookupResult:
    if not isinstance(rows, list):
        return LookupResult.UNAVAILABLE
    families = set()
    nonpublic = False
    for family, _stype, _proto, _canon, addr in rows:
        if family not in (socket.AF_INET, socket.AF_INET6):
            return LookupResult.UNAVAILABLE
        if not isinstance(addr, tuple) or len(addr) != (2 if family == socket.AF_INET else 4):
            return LookupResult.UNAVAILABLE
        ip = ipaddress.ip_address(addr[0])
        if ip.version != (4 if family == socket.AF_INET else 6):
            return LookupResult.UNAVAILABLE
        families.add(family)
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or getattr(ip, "ipv4_mapped", None) is not None
                or getattr(ip, "scope_id", None) is not None
                or (family == socket.AF_INET6 and addr[3] != 0)):
            nonpublic = True
    if nonpublic:
        return LookupResult.NONPUBLIC
    if len(families) == 2:
        return LookupResult.BOTH
    if socket.AF_INET in families:
        return LookupResult.IPV4
    if socket.AF_INET6 in families:
        return LookupResult.IPV6
    return LookupResult.NO_ADDRESS


def lookup_hostname(hostname: str, cancel: Event, *, resolver=None) -> LookupResult:
    """Run a single absolute OS lookup; bound UI waiting, not OS call lifetime.

    A timed-out OS thread keeps the one process-wide slot until it really returns.
    The queue carries only enum outcomes, even if the caller already left.
    """
    try:
        host = normalize_hostname(hostname)
        if host is None:
            return LookupResult.UNAVAILABLE
        if cancel.is_set():
            return LookupResult.CANCELLED
        if not _SLOT.acquire(blocking=False):
            return LookupResult.BUSY
        try:
            output = Queue(maxsize=1)
            resolve = resolver if resolver is not None else socket.getaddrinfo
            deadline = monotonic() + _LOOKUP_SECONDS

            def worker() -> None:
                try:
                    if cancel.is_set():
                        result = LookupResult.CANCELLED
                    else:
                        # Root dot prevents implicit DNS suffix search. This is the
                        # OS resolver, not a direct query to a chosen DNS server.
                        result = _classify(resolve(host + ".", None, socket.AF_UNSPEC,
                                                   socket.SOCK_STREAM))
                except socket.gaierror as exc:
                    no_address_codes = {socket.EAI_NONAME}
                    if hasattr(socket, "EAI_NODATA"):
                        no_address_codes.add(socket.EAI_NODATA)
                    result = (LookupResult.NO_ADDRESS if exc.errno in no_address_codes
                              else LookupResult.UNAVAILABLE)
                except Exception:
                    result = LookupResult.UNAVAILABLE
                finally:
                    _SLOT.release()
                output.put_nowait(result)

            Thread(target=worker, daemon=True, name="lanpulse-name-lookup").start()
        except Exception:
            _SLOT.release()
            return LookupResult.UNAVAILABLE

        while not cancel.is_set():
            left = deadline - monotonic()
            if left <= 0:
                return LookupResult.TIMEOUT
            try:
                result = output.get(timeout=min(left, 0.05))
            except Empty:
                continue
            if cancel.is_set():
                return LookupResult.CANCELLED
            return result if isinstance(result, LookupResult) else LookupResult.UNAVAILABLE
        return LookupResult.CANCELLED
    except Exception:
        # TaskRunner logs unhandled exception details, so never propagate input,
        # addresses or resolver errors into it.
        return LookupResult.UNAVAILABLE
