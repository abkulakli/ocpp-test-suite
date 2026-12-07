"""The tunnel option: which URLs it accepts, how it rewrites them, and how it runs the program."""

from __future__ import annotations

import pytest

from ocpp_test_suite.adapters import SetupError
from ocpp_test_suite.tunnel import local_target, public_url

ADDRESS = "https://quiet-demo-1234.trycloudflare.com"


# --- the local target -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("csms_url", "target"),
    [
        ("ws://localhost:9000/ocpp", "http://localhost:9000"),
        ("ws://[::1]:9000/ocpp", "http://[::1]:9000"),
        ("ws://192.168.1.5/ocpp", "http://192.168.1.5"),
        ("ws://localhost:9000", "http://localhost:9000"),
        ("ws://localhost:9000/steve/websocket?x=1", "http://localhost:9000"),
    ],
)
def test_local_target_for_common_shapes(csms_url, target):
    assert local_target(csms_url) == target


def test_public_target_is_refused():
    with pytest.raises(SetupError, match="no tunnel needed") as info:
        local_target("ws://csms.example.test/ocpp")
    assert "csms.example.test" in info.value.message


def test_tls_target_is_refused():
    with pytest.raises(SetupError) as info:
        local_target("wss://localhost:9443/ocpp")
    assert "ws://" in info.value.message


def test_user_info_is_refused_without_echoing_it():
    with pytest.raises(SetupError) as info:
        local_target("ws://alice:s3cretpw@localhost:9000/ocpp")
    message = info.value.message
    assert "--password" in message
    assert "alice" not in message
    assert "s3cretpw" not in message


@pytest.mark.parametrize(
    "csms_url", ["http://localhost:9000", "localhost:9000", "", "ws://localhost:abc/ocpp"]
)
def test_unparsable_or_wrong_scheme_is_refused(csms_url):
    with pytest.raises(SetupError):
        local_target(csms_url)


@pytest.mark.parametrize("csms_url", ["", "http://localhost:9000", "localhost:9000"])
def test_refusals_are_one_line(csms_url):
    with pytest.raises(SetupError) as info:
        local_target(csms_url)
    assert "\n" not in info.value.message


# --- the public URL -------------------------------------------------------------------------


def test_public_url_keeps_path_and_query():
    assert (
        public_url(ADDRESS, "ws://localhost:9000/steve/websocket?x=1")
        == "wss://quiet-demo-1234.trycloudflare.com/steve/websocket?x=1"
    )


def test_public_url_without_a_path():
    assert public_url(ADDRESS, "ws://localhost:9000") == "wss://quiet-demo-1234.trycloudflare.com"


def test_public_url_ignores_a_trailing_slash_on_the_address():
    assert public_url(ADDRESS + "/", "ws://localhost:9000/ocpp") == (
        "wss://quiet-demo-1234.trycloudflare.com/ocpp"
    )
