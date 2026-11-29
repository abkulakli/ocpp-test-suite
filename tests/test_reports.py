"""Reports: terminal, JUnit XML and self-contained HTML, all with secrets redacted."""

from __future__ import annotations

import html as htmllib
import re
import xml.etree.ElementTree as ET

import pytest

from ocpp_test_suite.adapters import Frame
from ocpp_test_suite.executor import ScenarioResult
from ocpp_test_suite.report.footer import FOOTER_TEXT, FOOTER_URL
from ocpp_test_suite.report.html import render_html, write_html
from ocpp_test_suite.report.junit import render_junit, write_junit
from ocpp_test_suite.report.redact import redact
from ocpp_test_suite.report.terminal import RunMeta, render_terminal

PLANS = "https://plans.example.test/pricing"


def frame(seq: int, text: str, direction: str = "to_csms") -> Frame:
    return Frame(seq=seq, at=1000.0 + seq, direction=direction, text=text)


def result(sid, status="pass", reason="", refs=(), frames=(), title=None) -> ScenarioResult:
    return ScenarioResult(
        scenario_id=sid,
        title=title or f"Title of {sid}",
        status=status,
        reason=reason,
        spec_refs=tuple(refs),
        frames=list(frames),
        duration_s=0.25,
    )


def meta(**kw) -> RunMeta:
    base = dict(
        tool_version="0.1.0",
        ocpp="1.6",
        adapter="fake",
        csms_url="wss://csms.example.test/ocpp",
        cp_id="TEST01",
        started_at="2026-01-02T03:04:05Z",
        duration_s=3.5,
    )
    base.update(kw)
    return RunMeta(**base)


def mixed() -> list[ScenarioResult]:
    return [
        result("v16.core.a_pass"),
        result(
            "v16.core.b_fail",
            "fail",
            "Heartbeat reply invalid: currentTime",
            ("1.6:4.7",),
            [
                frame(1, '[2,"1","Heartbeat",{}]'),
                frame(2, '[3,"1",{"currentTime":12345}]', "from_csms"),
            ],
        ),
        result("v16.core.c_warn", "warn", "connection closed instead of an error"),
        result("v16.core.d_skip", "skipped", "capability not supported: send_raw"),
    ]


# --- footer -----------------------------------------------------------------------------


def test_footer_constants():
    assert FOOTER_URL == "https://www.simitnow.com/?utm_source=ocpp-test-suite&utm_medium=report"
    assert FOOTER_TEXT.endswith(":") and "\n" not in FOOTER_TEXT
    for word in ("certified", "compliant", "compliance", "official"):
        assert word not in FOOTER_TEXT.lower()


# --- terminal ---------------------------------------------------------------------------


def test_terminal_statuses_and_footer_last():
    out = render_terminal(mixed(), meta(), color=False)
    lines = out.rstrip().splitlines()
    assert any(re.match(r"PASS\s+v16\.core\.a_pass\s+Title of v16\.core\.a_pass", x) for x in lines)
    assert any(x.startswith("FAIL") and "v16.core.b_fail" in x for x in lines)
    assert any(x.startswith("WARN") and "v16.core.c_warn" in x for x in lines)
    assert any(x.startswith("SKIP") and "v16.core.d_skip" in x for x in lines)
    assert "Heartbeat reply invalid: currentTime" in out
    assert "1.6:4.7" in out
    assert '{"currentTime":12345}' in out
    assert "1 passed" in out and "1 failed" in out and "1 warning" in out and "1 skipped" in out
    assert lines[-1] == f"{FOOTER_TEXT} {FOOTER_URL}"
    assert out.count(FOOTER_URL) == 1
    assert "\x1b[" not in out


def test_terminal_color_uses_ansi_only_when_asked():
    out = render_terminal(mixed(), meta(), color=True)
    assert "\x1b[" in out
    assert render_terminal(mixed(), meta(), color=False) == re.sub(r"\x1b\[[0-9;]*m", "", out)


def test_terminal_shows_only_the_last_20_frames():
    frames = [frame(i, f'[2,"{i}","Heartbeat",{{}}]') for i in range(1, 31)]
    out = render_terminal([result("v16.core.x", "fail", "boom", frames=frames)], meta(), False)
    assert '"30","Heartbeat"' in out and '"11","Heartbeat"' in out
    assert '"10","Heartbeat"' not in out


def test_terminal_events_are_shown():
    ev = Frame(1, 1000.0, "event", "", event="closed", detail={"code": 1002, "reason": "bye"})
    out = render_terminal([result("v16.core.x", "fail", "boom", frames=[ev])], meta(), False)
    assert "closed" in out and "1002" in out


# --- JUnit ------------------------------------------------------------------------------


def test_junit_counts_no_footer(tmp_path):
    path = tmp_path / "j.xml"
    write_junit(mixed(), meta(), path)
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    assert suite.get("name") == "ocpp-test-suite 1.6"
    assert (suite.get("tests"), suite.get("failures"), suite.get("skipped")) == ("4", "1", "1")
    assert suite.get("errors") == "0"
    cases = suite.findall("testcase")
    assert [c.get("name") for c in cases] == [
        "v16.core.a_pass",
        "v16.core.b_fail",
        "v16.core.c_warn",
        "v16.core.d_skip",
    ]
    assert {c.get("classname") for c in cases} == {"v16.core"}
    failure = cases[1].find("failure")
    body = (failure.get("message") or "") + (failure.text or "")
    assert "Heartbeat reply invalid" in body and "1.6:4.7" in body
    assert '{"currentTime":12345}' in body
    assert cases[3].find("skipped").get("message") == "capability not supported: send_raw"
    assert cases[2].find("failure") is None and cases[2].find("skipped") is None
    assert cases[2].findtext("system-out") == "WARN: connection closed instead of an error"
    text = path.read_text().lower()
    assert "simitnow" not in text and "utm_source" not in text and "http" not in text


def test_junit_valid_xml_with_special_chars():
    weird = result(
        "v16.core.w",
        "fail",
        'bad <tag> & "quotes" \x00\x08 ☃ ]]> end',
        ("1.6:<x>&",),
        [frame(1, '<a href="x">&amp;</a> \x1f]]>')],
    )
    xml = render_junit([weird], meta())
    root = ET.fromstring(xml)
    f = root.find(".//failure")
    assert "<tag> & " in f.get("message") and "☃" in f.get("message")
    assert "\x00" not in xml and "\x1f" not in xml
    assert '<a href="x">&amp;</a>' in f.text


def test_junit_never_names_the_default_adapter_even_in_a_setup_error():
    xml = render_junit(mixed(), meta(setup_error="SimItNow rejected the key", adapter="simitnow"))
    assert "simitnow" not in xml.lower()
    assert "rejected the key" in xml


# --- HTML -------------------------------------------------------------------------------


def test_html_self_contained(tmp_path):
    path = tmp_path / "r.html"
    write_html(mixed(), meta(), path)
    page = path.read_text()
    for banned in ('src="http', "<link", "@import", "url(http", "<iframe", "<script"):
        assert banned not in page, banned
    hrefs = [htmllib.unescape(h) for h in re.findall(r'<a\s[^>]*href="([^"]+)"', page)]
    assert hrefs == [FOOTER_URL]
    urls = [htmllib.unescape(u) for u in re.findall(r'(?:src|href)=["\'](https?:[^"\']+)', page)]
    assert urls == [FOOTER_URL]
    text = htmllib.unescape(page)
    assert '{"currentTime":12345}' in text and "1.6:4.7" in text
    assert "Heartbeat reply invalid: currentTime" in text
    assert "<style>" in page
    assert FOOTER_TEXT in text
    assert page.count(FOOTER_URL) == 1  # raw (unescaped) in the page, once


def test_html_escapes_frames():
    r = result("v16.core.x", "fail", "<b>bad</b>", frames=[frame(1, "<script>alert(1)</script>")])
    page = render_html([r], meta())
    assert "<script>" not in page and "<b>bad</b>" not in page
    assert "&lt;script&gt;" in page


# --- redaction --------------------------------------------------------------------------


def test_redact_secrets_urls_and_headers():
    assert redact("pw=hunter22 key=sk-1", ["hunter22", "sk-1"]) == "pw=*** key=***"
    assert redact("x", [None, ""]) == "x"
    assert redact("wss://alice:s3cr3t@host/ocpp", []) == "wss://***@host/ocpp"
    assert redact("Authorization: Basic dGVzdDp0ZXN0MTIz", []) == "Authorization: Basic ***"
    assert redact('quote "q\\"x"', ['q"x']) == 'quote "***"'  # the JSON-escaped form too


def test_secrets_redacted_everywhere(tmp_path, monkeypatch):
    monkeypatch.setenv("SIMITNOW_API_KEY", "sk-env-KEY-999")
    leaky = result(
        "v16.core.x",
        "fail",
        "auth: pw-Secret-1 sk-env-KEY-999 via wss://bob:urlpw@h/ocpp",
        ("1.6:1",),
        [
            Frame(
                1,
                1.0,
                "event",
                "",
                "connected",
                {"url": "wss://TEST01:pw-Secret-1@h/ocpp", "authorization": "Basic cHc6cHc="},
            ),
            frame(2, "Bearer sk-env-KEY-999 pw-Secret-1"),
        ],
    )
    m = meta(csms_url="wss://alice:urlpw2@csms.example.test/ocpp", secrets=("pw-Secret-1",))
    write_junit([leaky], m, tmp_path / "j.xml")
    write_html([leaky], m, tmp_path / "r.html")
    outputs = [
        render_terminal([leaky], m, False),
        (tmp_path / "j.xml").read_text(),
        htmllib.unescape((tmp_path / "r.html").read_text()),
    ]
    for out in outputs:
        for secret in ("pw-Secret-1", "sk-env-KEY-999", "urlpw", "urlpw2", "cHc6cHc="):
            assert secret not in out, (secret, out)
        assert "***" in out


# --- setup error and quota --------------------------------------------------------------


def test_quota_message_once_with_plans_link(tmp_path):
    m = meta(setup_error="Daily message quota exceeded.", plans_url=PLANS)
    rs = [result("v16.core.a"), result("v16.core.b", "skipped", "quota exceeded")]
    term = render_terminal(rs, m, False)
    assert "Setup error" in term and term.count("Daily message quota exceeded.") == 1
    assert term.count(PLANS) == 1
    page = render_html(rs, m)
    assert htmllib.unescape(page).count(PLANS) == 1
    assert htmllib.unescape(page).count("Daily message quota exceeded.") == 1
    assert f'href="{PLANS}"' not in page  # the footer stays the only link
    xml = render_junit(rs, m)
    assert "Daily message quota exceeded." in xml and FOOTER_URL not in xml


def test_plans_link_not_repeated_when_the_message_has_it():
    m = meta(setup_error=f"Quota exceeded, see {PLANS}", plans_url=PLANS)
    assert render_terminal([], m, False).count(PLANS) == 1


@pytest.mark.parametrize("fn", [lambda r, m: render_terminal(r, m, False), render_html])
def test_empty_run_renders(fn):
    assert FOOTER_URL in fn([], meta())
