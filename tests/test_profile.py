"""Profile loading: defaults, validation and requirement lookup."""

from __future__ import annotations

import pytest

from ocpp_test_suite.adapters import SetupError
from ocpp_test_suite.profile import FEATURES, Profile, load_profile
from ocpp_test_suite.templating import UnresolvedTemplate, render


def write(tmp_path, text):
    path = tmp_path / "ocpp-test.yaml"
    path.write_text(text)
    return path


def test_defaults_when_no_path():
    p = load_profile(None)
    assert p.station == {"vendor": "OpenOCPPTest", "model": "VirtualCP", "serial": "OTS-0001"}
    assert p.id_tokens == {} and p.hooks == {}
    assert (p.connector_id, p.evse_id) == (1, 1)
    assert p.expected_boot_status == "Accepted"
    assert p.default_timeout == 5.0 and p.hooks_timeout == 30.0 and p.security_profile == 0
    assert p.id_token_type == "ISO14443"


def test_loads_every_key(tmp_path):
    path = write(
        tmp_path,
        """
station: {vendor: V, model: M, serial: S}
id_tokens: {valid: A, invalid: B}
connector_id: 2
evse_id: 3
expected_boot_status: Rejected
default_timeout: 7
hooks: {remote_start: "echo hi"}
hooks_timeout: 4.5
security_profile: 1
id_token_type: KeyCode
""",
    )
    p = load_profile(path)
    assert p.id_token_type == "KeyCode"
    assert p.station == {"vendor": "V", "model": "M", "serial": "S"}
    assert p.id_tokens == {"valid": "A", "invalid": "B"}
    assert (p.connector_id, p.evse_id, p.security_profile) == (2, 3, 1)
    assert p.expected_boot_status == "Rejected"
    assert p.default_timeout == 7.0 and p.hooks_timeout == 4.5
    assert p.hooks == {"remote_start": "echo hi"}


def test_partial_station_is_merged_over_defaults(tmp_path):
    p = load_profile(write(tmp_path, "station: {vendor: Acme}\n"))
    assert p.station == {"vendor": "Acme", "model": "VirtualCP", "serial": "OTS-0001"}


def test_empty_file_gives_defaults(tmp_path):
    assert load_profile(write(tmp_path, "")) == Profile()


def test_profile_unknown_key(tmp_path):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, "bogus_key: 1\nother: 2\n"))
    assert "bogus_key" in info.value.message and "other" in info.value.message


def test_missing_explicit_path_names_it(tmp_path):
    with pytest.raises(SetupError) as info:
        load_profile(tmp_path / "nope.yaml")
    assert "nope.yaml" in info.value.message


@pytest.mark.parametrize(
    "text",
    [
        "- a\n- b\n",
        "key: [unclosed\n",
        "station: nope\n",
        "id_tokens: [a]\n",
        "id_tokens: {valid: 5}\n",
        "hooks: {x: 3}\n",
        "hooks: {x: ''}\n",
        "connector_id: one\n",
        "connector_id: true\n",
        "default_timeout: 0\n",
        "default_timeout: fast\n",
        "hooks_timeout: -1\n",
        "expected_boot_status: ''\n",
        "security_profile: 7\n",
        "security_profile: 4\n",
        "security_profile: -1\n",
    ],
)
def test_invalid_values_are_setup_errors(tmp_path, text):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, text))
    assert "ocpp-test.yaml" in info.value.message


@pytest.mark.parametrize("key", ["default_timeout", "hooks_timeout"])
@pytest.mark.parametrize("value", [".nan", ".inf", "-.inf"])
def test_non_finite_numbers_are_rejected_naming_the_key(tmp_path, key, value):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, f"{key}: {value}\n"))
    assert key in info.value.message


def test_unreadable_path_is_setup_error(tmp_path):
    with pytest.raises(SetupError):
        load_profile(tmp_path)  # a directory


def test_has_hooks_and_tokens():
    p = Profile(id_tokens={"valid": "A"}, hooks={"remote_start": "x", "empty": ""})
    assert p.has("hooks.remote_start")
    assert not p.has("hooks.remote_stop")
    assert not p.has("hooks.empty")
    assert p.has("id_token.valid") and p.has("id_tokens.valid")
    assert not p.has("id_token.invalid")
    assert p.has("station.vendor") and p.has("connector_id")
    assert not p.has("nothing")


def test_context_exposes_station_tokens_and_ids():
    p = Profile(id_tokens={"valid": "A"})
    ctx = p.context()
    assert ctx["station"]["vendor"] == "OpenOCPPTest"
    assert ctx["id_token"] == {"valid": "A"} == ctx["profile"]["id_tokens"]
    assert ctx["profile"]["connector_id"] == 1 and ctx["evse_id"] == 1
    assert "hooks" not in ctx["profile"]


@pytest.mark.parametrize(
    "token_type",
    [
        "Central",
        "eMAID",
        "ISO14443",
        "ISO15693",
        "KeyCode",
        "Local",
        "MacAddress",
        "NoAuthorization",
    ],
)
def test_id_token_type_accepts_every_2_0_1_token_type(tmp_path, token_type):
    assert (
        load_profile(write(tmp_path, f"id_token_type: {token_type}\n")).id_token_type == token_type
    )


@pytest.mark.parametrize("value", ["iso14443", "RFID", "''", "5", "[ISO14443]"])
def test_id_token_type_outside_the_enum_is_a_setup_error_naming_the_key(tmp_path, value):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, f"id_token_type: {value}\n"))
    assert "id_token_type" in info.value.message and "ISO14443" in info.value.message


def test_id_token_type_is_available_to_scenarios():
    assert Profile().context()["profile"]["id_token_type"] == "ISO14443"
    assert Profile(id_token_type="Local").context()["profile"]["id_token_type"] == "Local"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("connector_id: 1.5\n", "an integer"),
        ("security_profile: 2.0\n", "an integer"),
        ("default_timeout: soon\n", "a number"),
    ],
)
def test_a_wrong_number_kind_is_named(tmp_path, text, kind):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, text))
    assert f"must be {kind} >=" in info.value.message


def test_integer_keys_stay_integers_and_timeouts_become_floats(tmp_path):
    profile = load_profile(
        write(tmp_path, "connector_id: 2\ndefault_timeout: 5\nhooks_timeout: 2.5\n")
    )
    assert profile.connector_id == 2 and isinstance(profile.connector_id, int)
    assert profile.default_timeout == 5.0 and isinstance(profile.default_timeout, float)
    assert profile.hooks_timeout == 2.5


@pytest.mark.parametrize(
    ("text", "key", "allowed"),
    [
        ("station: {vendor: V, modle: M}\n", "modle", "vendor, model, serial"),
        ("station: {serial_number: S}\n", "serial_number", "vendor, model, serial"),
    ],
)
def test_unknown_nested_keys_are_setup_errors_naming_them(tmp_path, text, key, allowed):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, text))
    message = info.value.message
    assert key in message and allowed in message and "ocpp-test.yaml" in message


def test_every_known_station_key_is_accepted(tmp_path):
    p = load_profile(write(tmp_path, "station: {vendor: V, model: M, serial: S}\n"))
    assert p.station == {"vendor": "V", "model": "M", "serial": "S"}


def test_id_tokens_accept_any_name_for_custom_scenarios(tmp_path):
    p = load_profile(write(tmp_path, "id_tokens: {valid: A, blocked: C, vip_card: D}\n"))
    assert p.id_tokens == {"valid": "A", "blocked": "C", "vip_card": "D"}
    assert p.has("id_token.blocked")
    assert p.context()["id_token"]["vip_card"] == "D"


@pytest.mark.parametrize("text", ["id_tokens: {blocked: ''}\n", "id_tokens: {blocked: 5}\n"])
def test_id_token_values_must_still_be_non_empty_strings(tmp_path, text):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, text))
    assert "id_tokens" in info.value.message


@pytest.mark.parametrize("level", [0, 1, 2, 3])
def test_every_security_profile_the_docs_list_is_accepted(tmp_path, level):
    assert load_profile(write(tmp_path, f"security_profile: {level}\n")).security_profile == level


def test_second_evse_id_is_unset_by_default():
    p = load_profile(None)
    assert p.second_evse_id is None
    assert not p.has("second_evse_id")


def test_an_unset_second_evse_id_placeholder_is_unresolved():
    ctx = Profile().context()
    assert "second_evse_id" not in ctx["profile"]
    with pytest.raises(UnresolvedTemplate, match="profile.second_evse_id"):
        render("{{profile.second_evse_id}}", ctx)


def test_second_evse_id_loads_and_can_be_required(tmp_path):
    p = load_profile(write(tmp_path, "second_evse_id: 2\n"))
    assert p.second_evse_id == 2
    assert p.has("second_evse_id")
    assert p.context()["profile"]["second_evse_id"] == 2


def test_second_evse_id_may_be_1_when_evse_id_is_another_one(tmp_path):
    p = load_profile(write(tmp_path, "evse_id: 2\nsecond_evse_id: 1\n"))
    assert (p.evse_id, p.second_evse_id) == (2, 1)


@pytest.mark.parametrize("value", ["0", "-1", '"2"', "true", "null", "2.5"])
def test_second_evse_id_must_be_a_positive_integer(tmp_path, value):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, f"second_evse_id: {value}\n"))
    assert "'second_evse_id' must be an integer >= 1" in info.value.message


@pytest.mark.parametrize("text", ["second_evse_id: 1\n", "evse_id: 3\nsecond_evse_id: 3\n"])
def test_second_evse_id_must_differ_from_evse_id(tmp_path, text):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, text))
    assert "'second_evse_id' and 'evse_id' must differ" in info.value.message


def test_features_are_off_by_default():
    p = load_profile(None)
    assert p.features == ()
    assert not p.has("features")
    assert not p.has("features.ev_schedules")


def test_the_feature_names():
    assert FEATURES == (
        "external_limits",
        "ev_schedules",
        "contract_tokens",
        "total_cost",
        "payment_terminal",
        "der_control",
        "battery_swap",
    )


def test_only_the_named_features_are_set(tmp_path):
    p = load_profile(write(tmp_path, "features: [ev_schedules]\n"))
    assert p.features == ("ev_schedules",)
    assert p.has("features")
    assert [name for name in FEATURES if p.has(f"features.{name}")] == ["ev_schedules"]
    assert not p.has("features.ev_schedules.more")


def test_an_empty_feature_list_sets_nothing(tmp_path):
    p = load_profile(write(tmp_path, "features: []\n"))
    assert p.features == ()
    assert not p.has("features")


def test_a_feature_given_twice_is_harmless(tmp_path):
    p = load_profile(write(tmp_path, "features: [total_cost, total_cost]\n"))
    assert p.features == ("total_cost",)


@pytest.mark.parametrize(
    "value",
    ["[ev_schedule]", "ev_schedules", "[1]", "[[ev_schedules]]", "{ev_schedules: true}", "null"],
)
def test_bad_features_are_a_setup_error_that_lists_the_allowed_names(tmp_path, value):
    with pytest.raises(SetupError) as info:
        load_profile(write(tmp_path, f"features: {value}\n"))
    assert "'features' must be a list" in info.value.message
    assert ", ".join(FEATURES) in info.value.message
