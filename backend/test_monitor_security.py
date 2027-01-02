import socket
import ssl
import http.client
from io import BytesIO
from threading import BoundedSemaphore, Event
from unittest.mock import Mock

import pytest

import monitor_security as monitor
from test_main import client  # noqa: F401


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "169.254.169.254", "192.0.2.1", "224.0.0.1",
                                  "::1", "::ffff:127.0.0.1", "64:ff9b::a00:1", "fc00::1", "fe80::1"])
def test_rejects_non_public_dns_results_without_connecting(monkeypatch, host):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    records = [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (host, 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: records)
    monkeypatch.setattr(socket, "socket", Mock(side_effect=AssertionError("Unexpected network call")))
    with pytest.raises(monitor.BlockedDestination):
        monitor.resolve_public("health.example.org", 443)


@pytest.mark.parametrize("url", ["file:///tmp/item", "https://unapproved.example.org", "https://health.example.org:81/",
                                 "https://placeholder@health.example.org/", "https://health.example.org/#private"])
def test_enforces_exact_destination_allowlist(monkeypatch, url):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    with pytest.raises(monitor.BlockedDestination):
        monitor.validate_destination(url)


def test_dials_only_validated_address_and_does_not_follow_redirect(monkeypatch):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    address = ("8.8.8.8", 443)
    resolution = Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address)])
    monkeypatch.setattr(socket, "getaddrinfo", resolution)
    dialed = Mock()
    monkeypatch.setattr(socket, "socket", Mock(return_value=dialed))
    http_requests = []

    class Connection:
        def __init__(self, host, port, *, context, timeout):
            assert host == "health.example.org" and port == 443
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname

        def connect(self):
            self.sock = self._create_connection(("ignored", 443))

        def request(self, method, path, **_options):
            http_requests.append((method, path))

        def getresponse(self):
            class Redirect:
                status = 302

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    return False

            return Redirect()

        def close(self):
            self.sock.close()

    monkeypatch.setattr(monitor.http.client, "HTTPSConnection", Connection)
    assert monitor.check_destination("https://health.example.org/status") == 302
    assert http_requests == [("GET", "/status")]
    resolution.assert_called_once()
    dialed.connect.assert_called_once_with(address)


def test_check_endpoint_rechecks_dns_and_keeps_history_when_destination_changes(client, monkeypatch):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443))
    private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.1.2.3", 443))
    resolver = Mock(side_effect=[[public], [public, private]])
    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    registered = client.post("/api/monitors", json={
        "name": "Existing", "url": "https://health.example.org/health",
    })
    assert registered.status_code == 201
    monitor_id = registered.json()["monitor"]["id"]
    checked = client.post(f"/api/monitors/{monitor_id}/check")
    assert checked.status_code == 400
    assert client.get(f"/api/monitors/{monitor_id}/history").json()["history"] == []
    assert resolver.call_count == 2


def test_registration_rejects_an_approved_host_with_private_dns(monkeypatch):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.1.2.3", 443)),
    ])
    with pytest.raises(monitor.BlockedDestination):
        monitor.verify_destination("https://health.example.org")


def test_timeout_keeps_worker_slot_reserved_until_outbound_work_ends(monkeypatch):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    monkeypatch.setattr(monitor, "CHECK_SECONDS", 0.05)
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(monitor, "_slots", slots)
    release = Event()
    monkeypatch.setattr(monitor, "_request", lambda *_args: release.wait(2))
    try:
        assert monitor.check_destination("https://health.example.org") is None
        with pytest.raises(monitor.MonitorBusy):
            monitor.check_destination("https://health.example.org")
    finally:
        release.set()
    assert slots.acquire(timeout=2)
    slots.release()


def test_rejects_oversized_response_headers_without_consuming_body():
    wire = Mock()
    wire.makefile.return_value = BytesIO(b"HTTP/1.1 200 OK\r\nX-Large: " + b"a" * monitor.MAX_HEADER_BYTES + b"\r\n\r\n")
    with monitor._BoundedResponse(wire) as response, pytest.raises(http.client.HTTPException):
        response.begin()


def test_timeout_shuts_down_the_checked_socket(monkeypatch):
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "health.example.org")
    monkeypatch.setattr(monitor, "CHECK_SECONDS", 0.15)
    finished = Event()
    socket_fixture = Mock()
    socket_fixture.shutdown.side_effect = lambda _mode: finished.set()

    def pending(_url, _deadline, active):
        active.attach(socket_fixture)
        finished.wait(2)

    monkeypatch.setattr(monitor, "_request", pending)
    assert monitor.check_destination("https://health.example.org") is None
    assert finished.wait(1)
    socket_fixture.shutdown.assert_called_once_with(socket.SHUT_RDWR)
