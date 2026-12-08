"""The shared rule that says whether a URL points at this machine or a private network."""

from __future__ import annotations

import pytest

from ocpp_test_suite._hosts import is_local_host, is_local_url

LOCAL_URLS = [
    "ws://localhost:9000/ocpp",
    "wss://LOCALHOST/ocpp",
    "wss://localhost./ocpp",
    "ws://127.0.0.1:9000/ocpp",
    "ws://127.5.5.5/ocpp",
    "ws://10.1.2.3/ocpp",
    "ws://192.168.1.20:8080/ocpp",
    "ws://172.16.0.1/ocpp",
    "ws://172.31.255.254/ocpp",
    "ws://[::1]:9000/ocpp",
    "ws://169.254.1.1/ocpp",
    "ws://0.0.0.0:9000/ocpp",
    "ws://csms/ocpp",
    "ws://csms.local/ocpp",
    "ws://app.localhost/ocpp",
    "ws://csms.corp.internal/ocpp",
]

PUBLIC_URLS = [
    "wss://csms.example.test/ocpp",
    "ws://93.184.216.34:9000/ocpp",
    "ws://172.15.0.1/ocpp",
    "ws://172.32.0.1/ocpp",
    "wss://[2001:4860:4860::8888]/ocpp",
]

UNPARSABLE_URLS = ["", "not a url", "ws://[::1/ocpp"]


@pytest.mark.parametrize("url", LOCAL_URLS)
def test_local_urls_are_local(url):
    assert is_local_url(url) is True


@pytest.mark.parametrize("url", PUBLIC_URLS)
def test_public_urls_are_not_local(url):
    assert is_local_url(url) is False


@pytest.mark.parametrize("url", UNPARSABLE_URLS)
def test_unparsable_urls_are_not_called_local(url):
    assert is_local_url(url) is False


def test_is_local_host_ignores_a_trailing_dot():
    assert is_local_host("localhost.") is True
    assert is_local_host("93.184.216.34") is False
