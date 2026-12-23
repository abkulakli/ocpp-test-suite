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


def result(
    sid, status="pass", reason="", refs=(), frames=(), title=None, needs=()
) -> ScenarioResult:
    return ScenarioResult(
        scenario_id=sid,
        title=title or f"Title of {sid}",
        status=status,
        reason=reason,
        spec_refs=tuple(refs),
        frames=list(frames),
        duration_s=0.25,
        needs=tuple(needs),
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


def test_junit_never_names_the_default_adapter_in_reasons_or_setup_error():
    rs = [
        result(
            "v16.core.q",
            "skipped",
            "SimItNow quota exceeded, see https://www.simitnow.com/plans?x=1",
        ),
        result("v16.core.f", "fail", "simITnow said no", frames=[frame(1, "{}")]),
    ]
    m = meta(
        setup_error="SimItNow rejected the key at https://api.simitnow.com/v1/x",
        plans_url="https://www.simitnow.com/pricing",
        adapter="simitnow",
    )
    xml = render_junit(rs, m)
    assert "simitnow" not in xml.lower()
    assert "rejected the key" in xml and "the simulator" in xml and "quota exceeded" in xml


def test_junit_keeps_a_custom_adapter_name_in_reasons_and_ids():
    rs = [result("v16.core.fake_thing", "skipped", "not supported by fake: send_raw")]
    xml = render_junit(rs, meta(adapter="fake"))
    root = ET.fromstring(xml)
    case = root.find("testcase")
    assert case.get("name") == "v16.core.fake_thing"
    assert case.find("skipped").get("message") == "not supported by fake: send_raw"


def test_junit_frames_never_name_the_default_adapter():
    """Event frames carry simulator-authored text; the Frames block is scrubbed too."""
    ev = Frame(
        1,
        1000.0,
        "event",
        "",
        event="closed",
        detail={"code": 1006, "reason": "SimItNow could not reach https://www.simitnow.com/x"},
    )
    text_frame = frame(2, '[2,"1","Heartbeat",{"note":"simitnow"}]')
    xml = render_junit(
        [result("v16.core.f", "fail", "no reply", frames=[ev, text_frame])],
        meta(adapter="simitnow"),
    )
    assert "simitnow" not in xml.lower()
    assert "could not reach" in xml and "the simulator" in xml


def test_junit_scrub_removes_the_name_even_when_an_illegal_character_splits_it():
    for reason in ("simit\x00now said no", "Simit\x0bNow said no"):
        xml = render_junit(
            [result("v16.core.f", "fail", reason, frames=[frame(1, "simit\x01now")])],
            meta(adapter="simitnow"),
        )
        assert "simitnow" not in xml.lower()
        assert "said no" in xml


def test_junit_scrub_never_touches_ids_or_class_names():
    xml = render_junit([result("v16.simitnow.x", "pass")], meta(adapter="simitnow"))
    case = ET.fromstring(xml).find("testcase")
    assert case.get("name") == "v16.simitnow.x" and case.get("classname") == "v16.simitnow"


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


def test_secrets_redacted_everywhere(tmp_path):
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
    m = meta(
        csms_url="wss://alice:urlpw2@csms.example.test/ocpp",
        secrets=("pw-Secret-1", "sk-env-KEY-999"),
    )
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


def test_environment_variables_are_not_scanned_for_secrets(monkeypatch):
    monkeypatch.setenv("X_SECRET", "1")
    monkeypatch.setenv("SOME_API_KEY", "sk-from-env")
    out = render_terminal([result("v16.core.a1", "fail", "took 1 s, sk-from-env")], meta(), False)
    assert "took 1 s" in out and "v16.core.a1" in out
    assert "sk-from-env" in out  # only RunMeta.secrets are redacted


def test_redact_leaves_urls_without_userinfo_alone():
    url = "https://a.example/?email=x@y.example&next=https://b.example/#frag@z"
    assert redact(url, []) == url
    assert (
        redact("https://a.example?email=x@y.example", []) == "https://a.example?email=x@y.example"
    )
    assert redact("https://a.example#x@y", []) == "https://a.example#x@y"
    assert redact("see https://u:p@h/p?q=a@b", []) == "see https://***@h/p?q=a@b"


def test_plans_link_without_a_setup_error_shows_once_as_text():
    m = meta(plans_url=PLANS)
    page = htmllib.unescape(render_html([result("v16.core.a")], m))
    assert page.count(PLANS) == 1
    assert f'href="{PLANS}"' not in page
    assert render_terminal([result("v16.core.a")], m, False).count(PLANS) == 1


def test_scenario_id_and_meta_strings_are_redacted():
    m = meta(cp_id="cp-sekret-9", secrets=("sekret",))
    r = result("v16.core.sekret_id", "pass")
    for out in (
        render_terminal([r], m, False),
        render_junit([r], m),
        render_html([r], m),
    ):
        assert "sekret" not in out


# --- notes, plurals, trimmed frames and the plans link in every format ------------------------


def test_terminal_notes_list_only_warnings_and_skips_that_have_a_reason():
    quiet = [result("v16.core.a"), result("v16.core.b", "warn"), result("v16.core.c", "skipped")]
    assert "Notes:" not in render_terminal(quiet, meta(), False)
    noisy = [result("v16.core.a", "pass", "fine"), result("v16.core.b", "fail", "broken")]
    assert "Notes:" not in render_terminal(noisy, meta(), False)
    out = render_terminal(mixed(), meta(), False)
    assert "Notes:" in out
    assert "  WARN  v16.core.c_warn: connection closed instead of an error" in out
    assert "  SKIP  v16.core.d_skip: capability not supported: send_raw" in out
    assert "  PASS " not in out and "  FAIL  v16.core.b_fail:" not in out


@pytest.mark.parametrize(("warns", "word"), [(0, "warnings"), (1, "warning"), (2, "warnings")])
def test_terminal_summary_pluralizes_warnings(warns, word):
    rs = [result(f"v16.core.w{i}", "warn", "w") for i in range(warns)]
    assert f", {warns} {word}, " in render_terminal(rs, meta(), False)


def test_terminal_says_how_many_earlier_frames_are_not_shown():
    many = [frame(i, f'[2,"{i}","Heartbeat",{{}}]') for i in range(1, 31)]
    out = render_terminal([result("v16.core.x", "fail", "boom", frames=many)], meta(), False)
    assert "Last 20 frames (10 earlier not shown):" in out
    few = [frame(i, f'[2,"{i}","Heartbeat",{{}}]') for i in range(1, 4)]
    out = render_terminal([result("v16.core.x", "fail", "boom", frames=few)], meta(), False)
    assert "Last 3 frames:" in out and "not shown" not in out


def test_junit_plans_link_appears_once_and_only_when_it_adds_something():
    def out_of(**kw):
        return render_junit([result("v16.core.a")], meta(**kw))

    assert f"Plans: {PLANS}" in out_of(setup_error="Quota exceeded.", plans_url=PLANS)
    assert "Plans:" not in out_of(setup_error=f"Quota exceeded, see {PLANS}", plans_url=PLANS)
    assert "Plans:" not in out_of(setup_error="Quota exceeded.")
    only_link = out_of(plans_url=PLANS)
    assert only_link.count(f"Plans: {PLANS}") == 1 and "Setup error" not in only_link


# --- the profile keys skipped scenarios need ---------------------------------------------


def skip(sid, *needs) -> ScenarioResult:
    return result(sid, "skipped", "needs something", needs=needs)


def test_terminal_lists_the_missing_profile_keys_once_and_sorted_after_the_totals():
    rs = [
        skip("v16.core.a", "id_token.expired", "hooks.reserve_now"),
        skip("v16.core.b", "hooks.reserve_now"),
        skip("v16.core.c", "hooks.reserve_now"),
        result("v16.core.d"),
    ]
    lines = render_terminal(rs, meta(), False).rstrip().splitlines()
    assert lines[-2] == "Skipped scenarios need: hooks.reserve_now, id_token.expired"
    assert lines[-3].startswith("1 passed")
    assert lines[-1] == f"{FOOTER_TEXT} {FOOTER_URL}"


@pytest.mark.parametrize(
    "results",
    [
        [result("v16.core.a")],
        [result("v16.core.a", "skipped", "not supported by fake: send_raw")],
        [result("v16.core.a", "skipped", "simulator quota exceeded: no more")],
    ],
    ids=["nothing skipped", "capability only", "quota"],
)
def test_terminal_has_no_needs_line_without_a_missing_profile_key(results):
    assert "Skipped scenarios need" not in render_terminal(results, meta(), False)


def test_missing_keys_change_neither_junit_nor_html():
    plain = [result("v16.core.a", "skipped", "needs something")]
    keyed = [skip("v16.core.a", "hooks.reserve_now")]
    assert render_junit(keyed, meta()) == render_junit(plain, meta())
    assert render_html(keyed, meta()) == render_html(plain, meta())


def test_the_needs_line_is_redacted():
    out = render_terminal([skip("v16.core.a", "hooks.sekret")], meta(secrets=("sekret",)), False)
    assert "Skipped scenarios need: hooks.***" in out and "sekret" not in out
