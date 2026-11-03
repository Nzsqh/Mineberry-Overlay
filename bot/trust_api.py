"""
Community trust database for MineBerry Overlay.

- `TrustStore`: SQLite storage of cheat reports, with anti-abuse rules.
- `create_app`: a small read-only HTTP API the overlay reads trust levels from.

This file has no Discord dependency, so it can be tested on its own.
"""
import re
import sqlite3
import time

from aiohttp import web

API_VERSION = 1
NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,16}$")
REASONS = ("movement", "combat", "other")

DEFAULTS = {
    "thresholds": [1, 3, 5],      # distinct reporters needed for yellow / orange / red
    "expire_days": 30,            # older reports no longer count
    "cooldown_hours": 24,         # a reporter can only report the same player again after this
    "max_reports_per_day": 15,    # per reporter
}


def valid_name(name):
    return bool(NAME_RE.match(name or ""))


class TrustStore:
    def __init__(self, path, **settings):
        self.s = {**DEFAULTS, **{k: v for k, v in settings.items() if v is not None}}
        self.con = sqlite3.connect(str(path), check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                player TEXT COLLATE NOCASE NOT NULL,
                reporter_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                comment TEXT,
                proof_url TEXT,
                ts REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS reports_player ON reports(player, ts);
            CREATE INDEX IF NOT EXISTS reports_reporter ON reports(reporter_id, ts);
            CREATE TABLE IF NOT EXISTS blocked (
                reporter_id INTEGER PRIMARY KEY,
                by_id INTEGER,
                ts REAL
            );
            """
        )
        self.con.commit()

    # -- writing ---------------------------------------------------------------
    def add_report(self, player, reporter_id, reason, comment=None, proof_url=None, now=None):
        """Returns "added", "updated", or an error code:
        "invalid_name", "invalid_reason", "blocked", "daily_limit"."""
        now = now or time.time()
        if not valid_name(player):
            return "invalid_name"
        if reason not in REASONS:
            return "invalid_reason"
        if self.is_blocked(reporter_id):
            return "blocked"
        recent = self.con.execute(
            "SELECT id FROM reports WHERE player = ? AND reporter_id = ? AND ts >= ? ORDER BY ts DESC LIMIT 1",
            (player, reporter_id, now - self.s["cooldown_hours"] * 3600)).fetchone()
        if recent:   # same reporter, same player, within the cooldown: update instead of piling up
            self.con.execute(
                "UPDATE reports SET reason = ?, comment = COALESCE(?, comment), proof_url = COALESCE(?, proof_url), "
                "ts = ? WHERE id = ?", (reason, comment, proof_url, now, recent["id"]))
            self.con.commit()
            return "updated"
        today = self.con.execute("SELECT COUNT(*) FROM reports WHERE reporter_id = ? AND ts >= ?",
                                 (reporter_id, now - 86400)).fetchone()[0]
        if today >= self.s["max_reports_per_day"]:
            return "daily_limit"
        self.con.execute(
            "INSERT INTO reports (player, reporter_id, reason, comment, proof_url, ts) VALUES (?, ?, ?, ?, ?, ?)",
            (player, reporter_id, reason, comment, proof_url, now))
        self.con.commit()
        return "added"

    def remove_report(self, player, reporter_id):
        cur = self.con.execute("DELETE FROM reports WHERE player = ? AND reporter_id = ?", (player, reporter_id))
        self.con.commit()
        return cur.rowcount

    def clear_player(self, player):
        cur = self.con.execute("DELETE FROM reports WHERE player = ?", (player,))
        self.con.commit()
        return cur.rowcount

    def block(self, reporter_id, by_id=None, purge=True):
        """Blocks a reporter. With purge, their existing reports are removed too."""
        self.con.execute("INSERT OR REPLACE INTO blocked (reporter_id, by_id, ts) VALUES (?, ?, ?)",
                         (reporter_id, by_id, time.time()))
        removed = 0
        if purge:
            removed = self.con.execute("DELETE FROM reports WHERE reporter_id = ?", (reporter_id,)).rowcount
        self.con.commit()
        return removed

    def unblock(self, reporter_id):
        self.con.execute("DELETE FROM blocked WHERE reporter_id = ?", (reporter_id,))
        self.con.commit()

    def is_blocked(self, reporter_id):
        return self.con.execute("SELECT 1 FROM blocked WHERE reporter_id = ?", (reporter_id,)).fetchone() is not None

    # -- reading ---------------------------------------------------------------
    def level_for(self, reporters):
        return sum(reporters >= t for t in self.s["thresholds"])

    def trust(self, player, now=None):
        now = now or time.time()
        since = now - self.s["expire_days"] * 86400
        rows = self.con.execute(
            "SELECT reason, COUNT(DISTINCT reporter_id) AS n FROM reports WHERE player = ? AND ts >= ? GROUP BY reason",
            (player, since)).fetchall()
        reasons = {r["reason"]: r["n"] for r in rows}
        info = self.con.execute(
            "SELECT COUNT(DISTINCT reporter_id) AS n, MAX(ts) AS last FROM reports WHERE player = ? AND ts >= ?",
            (player, since)).fetchone()
        reporters = info["n"] or 0
        return {
            "name": player,
            "level": self.level_for(reporters),
            "reporters": reporters,
            "reasons": reasons,
            "main": max(reasons, key=reasons.get) if reasons else None,
            "last_report": info["last"],
        }

    def reports_for(self, player, limit=20):
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM reports WHERE player = ? ORDER BY ts DESC LIMIT ?", (player, limit)).fetchall()]

    def stats(self):
        r = self.con.execute(
            "SELECT COUNT(*) AS reports, COUNT(DISTINCT player) AS players, COUNT(DISTINCT reporter_id) AS reporters "
            "FROM reports").fetchone()
        return dict(r)


# -- HTTP API ------------------------------------------------------------------------
def create_app(store):
    """Read-only API:
       GET /                      -> service info
       GET /api/trust/{name}      -> one player
       GET /api/trust?names=a,b   -> several players (max 32)
    """
    routes = web.RouteTableDef()

    def headers():
        return {"Cache-Control": "public, max-age=30", "Access-Control-Allow-Origin": "*"}

    @routes.get("/")
    async def index(_):
        return web.json_response({"service": "MineBerry Overlay trust API", "api": API_VERSION,
                                  "thresholds": store.s["thresholds"], "expire_days": store.s["expire_days"],
                                  **store.stats()}, headers=headers())

    @routes.get("/api/trust/{name}")
    async def one(request):
        name = request.match_info["name"]
        if not valid_name(name):
            return web.json_response({"error": "invalid name"}, status=400)
        return web.json_response(store.trust(name), headers=headers())

    @routes.get("/api/trust")
    async def many(request):
        names = [n for n in request.query.get("names", "").split(",") if n][:32]
        if not names or not all(valid_name(n) for n in names):
            return web.json_response({"error": "give up to 32 valid names: ?names=a,b,c"}, status=400)
        return web.json_response({"players": [store.trust(n) for n in names]}, headers=headers())

    app = web.Application()
    app.add_routes(routes)
    return app
