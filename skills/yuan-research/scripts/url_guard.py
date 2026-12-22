"""HTTP status probes with per-hop public-address pinning and bounded reads."""
from __future__ import annotations

import concurrent.futures
import http.client
import io
import ipaddress
import math
import re
import socket
import ssl
import threading
import time
import urllib.parse

from preflight import finding

MAX_REDIRECTS = 4
MAX_TIMEOUT = 7.0
MAX_RESPONSE_BYTES = 64 * 1024  # Headers plus any buffered data. No body needed.
_REDIRECTS = {301, 302, 303, 307, 308}
_DNS_SLOTS = threading.BoundedSemaphore(8)


class Blocked(ValueError):
    pass


def _public(address: str) -> None:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            raise Blocked("BLOCKED_PRIVATE_IP")
    if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified
            or ip.is_loopback or ip.is_link_local or ip.is_private or getattr(ip, "is_site_local", False)):
        raise Blocked("BLOCKED_PRIVATE_IP")


def parse_url(url: str) -> tuple[urllib.parse.SplitResult, str, int]:
    """Syntax and literal checks only. Safe to call in offline mode."""
    if (not isinstance(url, str) or not url or len(url) > 8192
            or re.search(r"[\s\x00-\x1f\x7f\\]", url)):
        raise Blocked("INVALID_SCHEME_OR_HOST")
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower().removesuffix(".")
        port = parsed.port
    except (ValueError, UnicodeError):
        raise Blocked("INVALID_SCHEME_OR_HOST") from None
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
            or port == 0 or parsed.netloc.endswith(":") or "%" in host):
        raise Blocked("INVALID_SCHEME_OR_HOST")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".localdomain")):
        raise Blocked("BLOCKED_LOCAL_HOST")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        # Reject ambiguous legacy integer, octal, hex and shortened IPv4 spellings.
        if re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*", host):
            raise Blocked("BLOCKED_PRIVATE_IP")
        if (len(host) > 253 or "." not in host or "[" in parsed.netloc
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in host.split("."))):
            raise Blocked("INVALID_SCHEME_OR_HOST")
    else:
        _public(str(literal))
        if literal.version == 6 and parsed.netloc.lower() not in (f"[{host}]", f"[{host}]:{port}"):
            raise Blocked("INVALID_SCHEME_OR_HOST")
    if finding(url):
        raise Blocked("DLP_URL")
    return parsed, host, port or (443 if parsed.scheme == "https" else 80)


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def _resolve(host: str, port: int, deadline: float) -> str:
    try:
        return str(ipaddress.ip_address(host))  # literal already checked by parse_url
    except ValueError:
        pass
    # getaddrinfo has no portable timeout. Bound concurrent outstanding system lookups.
    result = concurrent.futures.Future()

    def lookup():
        try:
            result.set_result(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP))
        except Exception as exc:
            result.set_exception(exc)
        finally:
            _DNS_SLOTS.release()

    if not _DNS_SLOTS.acquire(timeout=_remaining(deadline)):
        raise TimeoutError
    threading.Thread(target=lookup, daemon=True).start()
    try:
        infos = result.result(timeout=_remaining(deadline))
    except concurrent.futures.TimeoutError:
        raise TimeoutError from None
    except OSError:
        raise Blocked("DNS_FAIL") from None
    if not infos:
        raise Blocked("DNS_FAIL")
    addresses = [info[4][0] for info in infos]
    for address in addresses:
        _public(address)
    return str(ipaddress.ip_address(addresses[0]))


def is_public_http_url(url: str) -> tuple[bool, str]:
    try:
        _, host, port = parse_url(url)
        _resolve(host, port, time.monotonic() + MAX_TIMEOUT)
        return True, "OK"
    except Blocked as exc:
        return False, str(exc)
    except (ValueError, OSError):
        return False, "DNS_FAIL"


class _BoundedReader(io.RawIOBase):
    """Socket adapter for HTTPResponse, enforcing a deadline even on slow headers."""
    def __init__(self, sock, deadline):
        self.sock = sock
        self.deadline = deadline
        self.remaining = MAX_RESPONSE_BYTES

    def makefile(self, mode):
        return io.BufferedReader(self)

    def readable(self):
        return True

    def readinto(self, buf):
        if not self.remaining:
            raise Blocked("RESPONSE_LIMIT")
        self.sock.settimeout(_remaining(self.deadline))
        n = self.sock.recv_into(buf, min(len(buf), self.remaining))
        self.remaining -= n
        return n


def _probe(parsed, host: str, port: int, address: str, deadline: float) -> tuple[int, str | None]:
    # HTTPConnection constructs the original Host header. Supply the validated socket
    # directly so neither a proxy nor a second DNS resolution can change the peer.
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    conn = http.client.HTTPConnection(host, port, timeout=_remaining(deadline))
    conn.default_port = 443 if parsed.scheme == "https" else 80
    try:
        conn.sock = socket.socket(family, socket.SOCK_STREAM)
        conn.sock.settimeout(_remaining(deadline))
        conn.sock.connect((address, port))
        if parsed.scheme == "https":
            conn.sock.settimeout(_remaining(deadline))
            conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
        target = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
        conn.sock.settimeout(_remaining(deadline))
        conn.request("GET", urllib.parse.quote(target, safe="/?%:@!$&'()*+,;=-._~"),
                     headers={"Connection": "close", "Range": "bytes=0-0", "User-Agent": "Yuan-Research"})
        with http.client.HTTPResponse(_BoundedReader(conn.sock, deadline)) as response:
            response.begin()
            locations = response.headers.get_all("Location", [])
            if len(locations) > 1:
                raise Blocked("INVALID_REDIRECT")
            return response.status, locations[0] if locations else None
    finally:
        conn.close()


def check_single_url(sid: str, url: str, timeout: float = MAX_TIMEOUT) -> tuple[str, str, int | str]:
    current = url
    try:
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise Blocked("INVALID_TIMEOUT")
        deadline = time.monotonic() + min(timeout, MAX_TIMEOUT)
        for hop in range(MAX_REDIRECTS + 1):
            parsed, host, port = parse_url(current)
            address = _resolve(host, port, deadline)
            status, location = _probe(parsed, host, port, address, deadline)
            if status not in _REDIRECTS:
                return sid, url, status
            if hop == MAX_REDIRECTS:
                raise Blocked("REDIRECT_LIMIT")
            if not location or re.search(r"[\s\x00-\x1f\x7f\\]", location):
                raise Blocked("INVALID_REDIRECT")
            current = urllib.parse.urljoin(current, location)
    except Blocked as exc:
        return sid, url, str(exc)
    except (socket.timeout, TimeoutError):
        return sid, url, "TIMEOUT"
    except ssl.SSLError:
        return sid, url, "TLS_FAIL"
    except (OSError, http.client.HTTPException, ValueError, TypeError, OverflowError):
        return sid, url, "REQUEST_FAIL"
