"""Restricted outbound health checks with a pinned, public destination."""

import http.client
import ipaddress
import os
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit

CHECK_SECONDS = 5
CHECK_WORKERS = 4
MAX_HEADER_BYTES = 32 * 1024
_workers = ThreadPoolExecutor(max_workers=CHECK_WORKERS, thread_name_prefix="monitor")
_slots = BoundedSemaphore(CHECK_WORKERS)


class BlockedDestination(ValueError):
    pass


class MonitorBusy(RuntimeError):
    pass


TLS_CONTEXT = ssl.create_default_context()
TRANSITION_NETWORKS = tuple(map(ipaddress.ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")))


def _host(value):
    canonical = value.rstrip(".").encode("idna").decode("ascii").lower()
    labels = canonical.split(".")
    if (len(canonical) > 253 or len(labels) < 2 or labels[-1].isdigit() or
            any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)):
        raise BlockedDestination("Monitor destination must be a valid DNS hostname.")
    return canonical


def validate_destination(url):
    try:
        parts = urlsplit(url)
        host = _host(parts.hostname or "")
        allowed = {_host(item.strip()) for item in os.getenv("MONITOR_ALLOWED_HOSTS", "").split(",") if item.strip()}
        base_port = {"http": 80, "https": 443}.get(parts.scheme)
        if (not base_port or not host or host not in allowed or
                parts.username is not None or parts.password is not None or
                parts.fragment or "\\" in url or any(ord(char) <= 32 or ord(char) == 127 for char in url) or
                (parts.port is not None and parts.port != base_port)):
            raise BlockedDestination("Monitor destination is not approved.")
        return parts, host, base_port
    except (UnicodeError, ValueError) as error:
        raise BlockedDestination("Monitor destination is not approved.") from error


def resolve_public(host, port):
    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except OSError:
        raise BlockedDestination("Monitor destination could not be verified.") from None
    if not records:
        raise BlockedDestination("Monitor destination could not be verified.")
    for family, _, _, _, address in records:
        ip = ipaddress.ip_address(address[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if (family not in {socket.AF_INET, socket.AF_INET6} or not ip.is_global or
                ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or
                any(ip in network for network in TRANSITION_NETWORKS)):
            raise BlockedDestination("Monitor destination is not public.")
    return records[0]


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


class _ActiveSocket:
    def __init__(self):
        self.lock = Lock()
        self.socket = None
        self.cancelled = False

    def attach(self, sock):
        with self.lock:
            if self.cancelled:
                raise TimeoutError
            self.socket = sock

    def cancel(self):
        with self.lock:
            self.cancelled = True
            if self.socket is not None:
                try:
                    self.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class _HeaderReader:
    def __init__(self, source):
        self.source = source
        self.remaining = MAX_HEADER_BYTES

    def readline(self, size):
        line = self.source.readline(min(size, self.remaining + 1))
        self.remaining -= len(line)
        if self.remaining < 0:
            raise http.client.HTTPException("Monitor response headers exceeded the size limit.")
        return line

    def close(self):
        self.source.close()


class _BoundedResponse(http.client.HTTPResponse):
    def begin(self):
        source = self.fp
        reader = _HeaderReader(source)
        self.fp = reader
        try:
            super().begin()
        finally:
            if self.fp is reader:
                self.fp = source


def _request(url, deadline, active):
    parts, host, port = validate_destination(url)
    family, socktype, proto, _, destination = resolve_public(host, port)

    def connect_pinned(_address, *_args):
        connection = socket.socket(family, socktype, proto)
        try:
            # Resolve once and keep the validated address through the connect.
            active.attach(connection)
            connection.settimeout(_remaining(deadline))
            connection.connect(destination)
        except BaseException:
            connection.close()
            raise
        return connection

    if parts.scheme == "https":
        connection = http.client.HTTPSConnection(host, port, timeout=_remaining(deadline), context=TLS_CONTEXT)
    else:
        connection = http.client.HTTPConnection(host, port, timeout=_remaining(deadline))
    # Retain http.client's Host header, SNI, and certificate verification.
    connection._create_connection = connect_pinned
    connection.response_class = _BoundedResponse
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query

    try:
        connection.connect()
        active.attach(connection.sock)
        connection.sock.settimeout(_remaining(deadline))
        connection.request("GET", path, headers={"User-Agent": "DeployMate-Monitor/1.0"})
        connection.sock.settimeout(_remaining(deadline))
        with connection.getresponse() as response:
            return response.status
    finally:
        connection.close()


def _resolve_for_registration(url, deadline):
    _, host, port = validate_destination(url)
    resolve_public(host, port)
    _remaining(deadline)


def _run_bounded(operation, url, on_timeout=None):
    validate_destination(url)
    slots = _slots
    if not slots.acquire(blocking=False):
        raise MonitorBusy("Monitor check capacity is busy.")
    try:
        future = _workers.submit(operation, url, time.monotonic() + CHECK_SECONDS)
    except RuntimeError:
        slots.release()
        raise MonitorBusy("Monitor check capacity is busy.") from None
    future.add_done_callback(lambda _: slots.release())
    try:
        return future.result(timeout=CHECK_SECONDS)
    except TimeoutError:
        if on_timeout:
            on_timeout()
        raise


def verify_destination(url):
    try:
        _run_bounded(_resolve_for_registration, url)
    except TimeoutError:
        raise BlockedDestination("Monitor destination could not be verified.") from None


def check_destination(url):
    active = _ActiveSocket()
    try:
        return _run_bounded(lambda target, deadline: _request(target, deadline, active), url, active.cancel)
    except BlockedDestination:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        return None
