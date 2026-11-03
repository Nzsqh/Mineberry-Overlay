"""Tests for the community trust database and its HTTP API (bot/trust_api.py)."""
import asyncio
import sys
from pathlib import Path

import pytest

aiohttp = pytest.importorskip("aiohttp")
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bot"))
import trust_api as ta  # noqa: E402

DAY = 86400


@pytest.fixture
def store(tmp_path):
    return ta.TrustStore(tmp_path / "trust.db")


def test_levels_count_distinct_reporters(store):
    for _ in range(5):
        assert store.add_report("Cheater1", 1, "combat") in ("added", "updated")
    assert store.trust("cheater1")["level"] == 1          # one person spamming = still yellow
    store.add_report("Cheater1", 2, "combat")
    store.add_report("Cheater1", 3, "movement")
    t = store.trust("Cheater1")
    assert t["level"] == 2 and t["reporters"] == 3 and t["main"] == "combat"
    store.add_report("Cheater1", 4, "combat")
    store.add_report("Cheater1", 5, "combat")
    assert store.trust("Cheater1")["level"] == 3


def test_cooldown_updates_instead_of_adding(store):
    now = 1_000_000
    assert store.add_report("PP", 1, "combat", now=now) == "added"
    assert store.add_report("PP", 1, "movement", now=now + 3600) == "updated"
    assert len(store.reports_for("PP")) == 1 and store.reports_for("PP")[0]["reason"] == "movement"
    assert store.add_report("PP", 1, "combat", now=now + 2 * DAY) == "added"


def test_validation(store):
    assert store.add_report("bad name!", 1, "combat") == "invalid_name"
    assert store.add_report("Good_Name", 1, "flying") == "invalid_reason"


def test_daily_limit(tmp_path):
    s = ta.TrustStore(tmp_path / "t.db", max_reports_per_day=3)
    assert [s.add_report(f"P{i}", 7, "other") for i in range(4)] == ["added"] * 3 + ["daily_limit"]


def test_expiry(store):
    now = 10_000_000
    store.add_report("Old", 1, "combat", now=now - 40 * DAY)
    assert store.trust("Old", now=now)["level"] == 0


def test_block_purges_and_prevents(store):
    store.add_report("Victim", 66, "combat")
    assert store.block(66, by_id=1) == 1
    assert store.trust("Victim")["reporters"] == 0
    assert store.add_report("Victim", 66, "combat") == "blocked"
    store.unblock(66)
    assert store.add_report("Victim", 66, "combat") == "added"


def test_remove_and_clear(store):
    store.add_report("Xy", 1, "combat")
    store.add_report("Xy", 2, "combat")
    assert store.remove_report("xY", 1) == 1
    assert store.clear_player("XY") == 1


def test_http_api(store):
    store.add_report("Sweaty_God", 1, "combat")
    store.add_report("Sweaty_God", 2, "combat")
    store.add_report("Sweaty_God", 3, "movement")

    async def run():
        async with TestClient(TestServer(ta.create_app(store))) as client:
            info = await (await client.get("/")).json()
            assert info["service"] and info["players"] == 1
            one = await (await client.get("/api/trust/sweaty_god")).json()
            assert one["level"] == 2 and one["reasons"] == {"combat": 2, "movement": 1}
            many = await (await client.get("/api/trust?names=Sweaty_God,Nobody")).json()
            assert [p["level"] for p in many["players"]] == [2, 0]
            assert (await client.get("/api/trust/bad-name!")).status == 400
            assert (await client.get("/api/trust?names=")).status == 400

    asyncio.run(run())
