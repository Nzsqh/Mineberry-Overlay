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


# -- shared stats and wanted players ------------------------------------------------------
STATS = {"kills": 100, "deaths": 50, "finals": 40, "final_deaths": 20, "games": 30, "wins": 10, "beds": 15, "time_sec": 3600}
A, B, C = "client-aaaaaaaa", "client-bbbbbbbb", "client-cccccccc"


def test_submit_confirm_and_update(store):
    assert store.submit_stats("Pl_1", STATS, {"wins": 3}, A, now=100) == "new"
    assert store.submit_stats("Pl_1", STATS, {}, A, now=101) == "confirmed"       # same client: still 1
    assert store.submit_stats("Pl_1", STATS, {}, B, now=102) == "confirmed"
    sh = store.shared_stats("pl_1")
    assert sh["confirmations"] == 2 and sh["stats"]["kills"] == 100 and sh["ranks"] == {"wins": 3}
    newer = {**STATS, "kills": 120, "games": 31}
    assert store.submit_stats("Pl_1", newer, {}, C, now=200) == "updated"
    sh = store.shared_stats("Pl_1")
    assert sh["confirmations"] == 1 and sh["stats"]["kills"] == 120 and sh["updated"] == 200


def test_stats_can_only_go_up(store):
    store.submit_stats("Pl_2", STATS, {}, A)
    lower = {**STATS, "wins": 1}
    assert store.submit_stats("Pl_2", lower, {}, B) == "older"
    assert store.shared_stats("Pl_2")["stats"]["wins"] == 10


def test_invalid_stats_are_refused(store):
    assert store.submit_stats("Pl_3", {**STATS, "kills": -1}, {}, A) == "invalid"
    assert store.submit_stats("Pl_3", {**STATS, "kills": "100"}, {}, A) == "invalid"
    assert store.submit_stats("Pl_3", {k: v for k, v in STATS.items() if k != "wins"}, {}, A) == "invalid"
    assert store.submit_stats("Pl_3", {**STATS, "wins": 99}, {}, A) == "invalid"     # wins > games
    assert store.submit_stats("bad name", STATS, {}, A) == "invalid"
    assert store.submit_stats("Pl_3", STATS, {}, "x") == "invalid"                   # bad client id


def test_wanted_list(store):
    now = 1_000_000
    store.add_seen(["Fresh_1", "Old_1", "Popular", "bad name!"], A, now=now)
    store.add_seen(["Popular"], B, now=now)
    store.submit_stats("Fresh_1", STATS, {}, A, now=now)
    store.submit_stats("Old_1", STATS, {}, A, now=now - 30 * DAY)
    assert store.wanted(now=now) == ["Popular", "Old_1"]


def test_http_sharing(store):
    async def run():
        async with TestClient(TestServer(ta.create_app(store, max_posts_per_hour=5))) as client:
            r = await client.post("/api/stats", json={"client": A, "players": [{"name": "Web_1", "stats": STATS}]})
            assert (await r.json())["results"] == {"Web_1": "new"}
            r = await client.post("/api/seen", json={"client": A, "names": ["Seen_1", "Web_1"]})
            assert (await r.json())["added"] == 2
            p = await (await client.get("/api/trust/Web_1")).json()
            assert p["shared"]["stats"]["finals"] == 40 and p["level"] == 0
            assert (await (await client.get("/api/wanted")).json())["names"] == ["Seen_1"]
            assert (await client.post("/api/stats", json={"players": []})).status == 400        # no client
            assert (await client.post("/api/stats", data="nope")).status == 400
            for _ in range(5):
                await client.post("/api/seen", json={"client": A, "names": []})
            assert (await client.post("/api/seen", json={"client": A, "names": []})).status == 429  # rate limit

    asyncio.run(run())
