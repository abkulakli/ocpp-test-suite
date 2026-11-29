"""Unit tests for the adapter contract module (types, errors and load_adapter)."""

from importlib.metadata import EntryPoint

import pytest

from ocpp_test_suite import adapters
from ocpp_test_suite.adapters import (
    ALL_CAPABILITIES,
    ENTRY_POINT_GROUP,
    AdapterSetupError,
    CapabilityMissing,
    Frame,
    QuotaExceeded,
    SetupError,
    StationSpec,
    load_adapter,
)


def _patch_entry_points(monkeypatch, *eps: EntryPoint) -> None:
    def fake_entry_points(group):
        assert group == ENTRY_POINT_GROUP
        return list(eps)

    monkeypatch.setattr(adapters, "entry_points", fake_entry_points)


def test_load_adapter_known_entry_point_name(monkeypatch):
    ep = EntryPoint("fake", "fake_adapter:FakeAdapter", ENTRY_POINT_GROUP)
    _patch_entry_points(monkeypatch, ep)
    adapter = load_adapter("fake")
    assert adapter.name == "fake"
    assert isinstance(adapter, adapters.Adapter)


def test_load_adapter_unknown_name_lists_installed(monkeypatch):
    _patch_entry_points(
        monkeypatch,
        EntryPoint("zeta", "does_not_exist:Zeta", ENTRY_POINT_GROUP),
        EntryPoint("alpha", "does_not_exist:Alpha", ENTRY_POINT_GROUP),
    )
    with pytest.raises(AdapterSetupError) as info:
        load_adapter("nope")
    message = str(info.value)
    assert "nope" in message
    assert "alpha, zeta" in message  # sorted, and no module was imported to list them


def test_load_adapter_unknown_name_with_nothing_installed(monkeypatch):
    _patch_entry_points(monkeypatch)
    with pytest.raises(AdapterSetupError, match="Installed adapters: none"):
        load_adapter("nope")


def test_load_adapter_import_failure_becomes_setup_error(monkeypatch):
    _patch_entry_points(
        monkeypatch, EntryPoint("ghost", "no_such_module_xyz:Ghost", ENTRY_POINT_GROUP)
    )
    with pytest.raises(AdapterSetupError, match="'ghost' could not be loaded"):
        load_adapter("ghost")


def test_load_adapter_does_not_import_other_adapters(monkeypatch):
    # "broken" points at a missing module; loading "fake" must not touch it.
    _patch_entry_points(
        monkeypatch,
        EntryPoint("broken", "no_such_module_xyz:Broken", ENTRY_POINT_GROUP),
        EntryPoint("fake", "fake_adapter:FakeAdapter", ENTRY_POINT_GROUP),
    )
    assert load_adapter("fake").name == "fake"


def test_error_hierarchy():
    assert issubclass(AdapterSetupError, SetupError)
    assert issubclass(QuotaExceeded, SetupError)
    assert not issubclass(CapabilityMissing, SetupError)


def test_quota_exceeded_carries_plans_url():
    err = QuotaExceeded("Daily quota used up", plans_url="https://plans.example.test")
    assert err.plans_url == "https://plans.example.test"
    assert err.message == "Daily quota used up"
    assert str(err) == "Daily quota used up"


def test_capability_missing_names_the_capability():
    err = CapabilityMissing("send_raw")
    assert err.capability == "send_raw"
    assert "send_raw" in str(err)


def test_frame_defaults_and_immutability():
    frame = Frame(seq=1, at=1.0, direction="to_csms", text="[2]")
    assert frame.event is None
    assert frame.detail is None
    with pytest.raises(AttributeError):
        frame.seq = 2  # type: ignore[misc]


def test_station_spec_fields():
    spec = StationSpec("wss://x.test/ocpp", "CP1", "1.6", None, 0, {"vendor": "V"})
    assert spec.password is None
    assert spec.station == {"vendor": "V"}


def test_all_capabilities():
    assert ALL_CAPABILITIES == {"send", "send_raw", "set_reply", "disconnect", "frames"}
