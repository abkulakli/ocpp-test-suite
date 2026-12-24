"""Fixtures shared by several test modules."""

import asyncio

import pytest
from fake_tunnel import fake_tunnel  # noqa: F401


@pytest.fixture
def cap_long_sleeps(monkeypatch):
    """Cut a wait of 30 s or more (a reservation running out) short: the fake CSMS needs none.

    Shorter waits are left alone, because some tests depend on them.
    """
    real_sleep = asyncio.sleep

    async def capped_sleep(delay, *args, **kwargs):
        return await real_sleep(0.05 if delay >= 30 else delay, *args, **kwargs)

    monkeypatch.setattr(asyncio, "sleep", capped_sleep)
