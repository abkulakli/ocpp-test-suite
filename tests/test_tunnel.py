"""The tunnel option: which URLs it accepts, how it rewrites them, and how it runs the program."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

import pytest
from fake_tunnel import process_alive

from ocpp_test_suite.adapters import SetupError
from ocpp_test_suite.tunnel import local_target, open_tunnel, public_url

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


def test_public_tls_target_is_told_no_tunnel_is_needed():
    with pytest.raises(SetupError, match="no tunnel needed"):
        local_target("wss://csms.example.test/ocpp")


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


# --- running and stopping the program -------------------------------------------------------

CSMS = "ws://localhost:9000/ocpp"


def test_open_tunnel_yields_public_url_and_stops_the_program(fake_tunnel):
    fake_tunnel.install("normal")
    with open_tunnel(CSMS) as tunnel:
        assert tunnel.url == "wss://quiet-demo-1234.trycloudflare.com/ocpp"
        assert process_alive(fake_tunnel.pid)
        assert tunnel.exited_early() is False
    assert not process_alive(fake_tunnel.pid)


def test_program_is_stopped_when_the_body_raises(fake_tunnel):
    fake_tunnel.install("normal")
    with pytest.raises(RuntimeError, match="boom"), open_tunnel(CSMS):
        raise RuntimeError("boom")
    assert not process_alive(fake_tunnel.pid)


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGHUP])
def test_program_is_stopped_when_the_process_is_told_to_end(fake_tunnel, signum):
    fake_tunnel.install("normal")
    code = (
        "import time\n"
        "from ocpp_test_suite.tunnel import open_tunnel\n"
        f"with open_tunnel({CSMS!r}):\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(60)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, env=os.environ.copy(), text=True
    )
    try:
        assert proc.stdout.readline().strip() == "ready"
        pid = fake_tunnel.pid
        assert process_alive(pid)
        proc.send_signal(signum)
        proc.wait(timeout=5)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert not process_alive(pid)


def test_the_default_wait_is_read_when_the_tunnel_opens(fake_tunnel, monkeypatch):
    from ocpp_test_suite import tunnel as tunnel_module

    fake_tunnel.install("silent")
    monkeypatch.setattr(tunnel_module, "START_TIMEOUT", 0.3)
    started = time.monotonic()
    with pytest.raises(SetupError, match="0.3 seconds"), open_tunnel(CSMS):
        pass
    assert time.monotonic() - started < 5


def test_the_services_own_api_host_is_not_taken_for_the_tunnel_address(fake_tunnel):
    fake_tunnel.install("api_error")
    with pytest.raises(SetupError, match="no address") as info, open_tunnel(CSMS, timeout=0.5):
        pass
    assert "api.trycloudflare.com" in info.value.message  # shown as output, not used as the URL
    assert not process_alive(fake_tunnel.pid)


def test_the_real_address_is_found_after_an_error_line_that_names_the_api_host(fake_tunnel):
    fake_tunnel.install("api_error_then_address")
    with open_tunnel(CSMS, timeout=5) as tunnel:
        assert tunnel.url == "wss://quiet-demo-1234.trycloudflare.com/ocpp"


def test_missing_program_names_it_and_the_guide(monkeypatch):
    with pytest.raises(SetupError) as info, open_tunnel(CSMS, program="no-such-tunnel-xyz"):
        pass
    assert "no-such-tunnel-xyz" in info.value.message
    assert "docs/tunnel.md" in info.value.message


def test_no_address_in_time_reports_the_wait_and_stops_the_program(fake_tunnel):
    fake_tunnel.install("silent")
    with pytest.raises(SetupError) as info, open_tunnel(CSMS, timeout=0.5):
        pass
    assert "no address" in info.value.message
    assert "0.5" in info.value.message
    assert not process_alive(fake_tunnel.pid)


def test_program_that_exits_at_once_reports_its_output(fake_tunnel):
    fake_tunnel.install("exits")
    with pytest.raises(SetupError) as info, open_tunnel(CSMS):
        pass
    assert "bind failed" in info.value.message
    assert "\n" not in info.value.message


def test_late_address_is_accepted_within_the_limit(fake_tunnel):
    fake_tunnel.install("late")
    with open_tunnel(CSMS, timeout=10) as tunnel:
        assert tunnel.url.startswith("wss://quiet-demo-1234.trycloudflare.com")


def test_exited_early_is_true_after_the_program_dies_mid_run(fake_tunnel):
    fake_tunnel.install("normal")
    with open_tunnel(CSMS) as tunnel:
        os.kill(fake_tunnel.pid, signal.SIGKILL)
        deadline = time.monotonic() + 5
        while not tunnel.exited_early() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert tunnel.exited_early() is True


def test_invalid_target_fails_before_the_program_is_started(fake_tunnel):
    fake_tunnel.install("normal")
    with (
        pytest.raises(SetupError, match="no tunnel needed"),
        open_tunnel("ws://csms.example.test/ocpp"),
    ):
        pass
    assert not fake_tunnel.started
