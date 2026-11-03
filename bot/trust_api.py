"""
Community trust database for MineBerry Overlay.

- `TrustStore`: SQLite storage of cheat reports, with anti-abuse rules.
- `create_app`: a small read-only HTTP API the overlay reads trust levels from.

This file has no Discord dependency, so it can be tested on its own.
"""
import hashlib
import json
import re
import sqlite3
import time
from collections import defaultdict, deque

from aiohttp import web

API_VERSION = 2
NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,16}$")
REASONS = ("movement", "combat", "other")
STAT_KEYS = ("kills", "deaths", "finals", "final_deaths", "games", "wins", "beds", "time_sec")
CLIENT_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")

DEFAULTS = {
    "thresholds": [1, 3, 5],      # distinct reporters needed for yellow / orange / red
    "expire_days": 30,            # older reports no longer count
    "cooldown_hours": 24,         # a reporter can only report the same player again after this
    "max_reports_per_day": 15,    # per reporter
    "wanted_days": 3,             # players seen in the last N days...
    "stale_days": 7,              # ...whose shared stats are missing or older than this are "wanted"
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
            CREATE TABLE IF NOT EXISTS stats (
                name TEXT PRIMARY KEY COLLATE NOCASE,
                display TEXT,
                kills INT, deaths INT, finals INT, final_deaths INT,
                games INT, wins INT, beds INT, time_sec INT,
                ranks TEXT,
                digest TEXT,
                updated REAL
            );
            CREATE TABLE IF NOT EXISTS stat_confirmations (
                name TEXT COLLATE NOCASE, digest TEXT, client TEXT,
                PRIMARY KEY (name, digest, client)
            );
            CREATE TABLE IF NOT EXISTS seen (
                name TEXT COLLATE NOCASE, client TEXT, ts REAL,
                PRIMARY KEY (name, client)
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

    # -- shared /stat results ----------------------------------------------------
    @staticmethod
    def clean_stats(stats):
        """-> dict of the 8 counters, or None if anything looks wrong."""
        if not isinstance(stats, dict):
            return None
        out = {}
        for k in STAT_KEYS:
            v = stats.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 100_000_000:
                return None
            out[k] = v
        if out["wins"] > out["games"]:
            return None
        return out

    def submit_stats(self, name, stats, ranks, client, now=None):
        """Returns "new", "confirmed", "updated", "older" or "invalid".
        Stats only ever go up, so a submission lower than what is stored is refused:
        a fake can't lower someone's stats, and two players sending the same numbers confirm them."""
        now = now or time.time()
        stats = self.clean_stats(stats)
        if not valid_name(name) or not stats or not CLIENT_RE.match(client or ""):
            return "invalid"
        ranks = {k: int(v) for k, v in (ranks or {}).items()
                 if k in STAT_KEYS and isinstance(v, int) and 0 < v < 10_000_000}
        digest = hashlib.sha1(json.dumps([stats[k] for k in STAT_KEYS]).encode()).hexdigest()
        row = self.con.execute("SELECT * FROM stats WHERE name = ?", (name,)).fetchone()
        if row and row["digest"] == digest:
            self.con.execute("INSERT OR IGNORE INTO stat_confirmations (name, digest, client) VALUES (?, ?, ?)",
                             (name, digest, client))
            self.con.commit()
            return "confirmed"
        if row and any(stats[k] < (row[k] or 0) for k in STAT_KEYS):
            return "older"
        self.con.execute(
            f"""INSERT INTO stats (name, display, {", ".join(STAT_KEYS)}, ranks, digest, updated)
                VALUES (?, ?, {", ".join("?" * len(STAT_KEYS))}, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET display = excluded.display,
                {", ".join(f"{k} = excluded.{k}" for k in STAT_KEYS)},
                ranks = excluded.ranks, digest = excluded.digest, updated = excluded.updated""",
            [name, name, *[stats[k] for k in STAT_KEYS], json.dumps(ranks), digest, now])
        self.con.execute("DELETE FROM stat_confirmations WHERE name = ?", (name,))
        self.con.execute("INSERT INTO stat_confirmations (name, digest, client) VALUES (?, ?, ?)", (name, digest, client))
        self.con.commit()
        return "updated" if row else "new"

    def shared_stats(self, name):
        row = self.con.execute("SELECT * FROM stats WHERE name = ?", (name,)).fetchone()
        if not row:
            return None
        n = self.con.execute("SELECT COUNT(*) FROM stat_confirmations WHERE name = ? AND digest = ?",
                             (name, row["digest"])).fetchone()[0]
        return {"display": row["display"], "stats": {k: row[k] for k in STAT_KEYS},
                "ranks": json.loads(row["ranks"] or "{}"), "updated": row["updated"], "confirmations": n}

    def clear_stats(self, name):
        n = self.con.execute("DELETE FROM stats WHERE name = ?", (name,)).rowcount
        self.con.execute("DELETE FROM stat_confirmations WHERE name = ?", (name,))
        self.con.commit()
        return n

    # -- players seen in games -------------------------------------------------------
    def add_seen(self, names, client, now=None):
        now = now or time.time()
        if not CLIENT_RE.match(client or ""):
            return 0
        names = [n for n in names if valid_name(n)][:50]
        self.con.executemany("INSERT OR REPLACE INTO seen (name, client, ts) VALUES (?, ?, ?)",
                             [(n, client, now) for n in names])
        self.con.commit()
        return len(names)

    def wanted(self, limit=20, now=None):
        """Players seen recently whose shared stats are missing or old: someone in the lobby can /stat them."""
        now = now or time.time()
        rows = self.con.execute(
            """SELECT seen.name AS name, COUNT(DISTINCT seen.client) AS seers, MAX(seen.ts) AS last
               FROM seen LEFT JOIN stats ON stats.name = seen.name
               WHERE seen.ts >= ? AND (stats.updated IS NULL OR stats.updated < ?)
               GROUP BY seen.name COLLATE NOCASE ORDER BY seers DESC, last DESC LIMIT ?""",
            (now - self.s["wanted_days"] * 86400, now - self.s["stale_days"] * 86400, limit)).fetchall()
        return [r["name"] for r in rows]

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
        r = dict(self.con.execute(
            "SELECT COUNT(*) AS reports, COUNT(DISTINCT player) AS players, COUNT(DISTINCT reporter_id) AS reporters "
            "FROM reports").fetchone())
        r["shared_stats"] = self.con.execute("SELECT COUNT(*) FROM stats").fetchone()[0]
        return r


# -- HTTP API ------------------------------------------------------------------------
def create_app(store, max_posts_per_hour=120):
    """API:
       GET  /                      -> service info
       GET  /api/trust/{name}      -> one player (trust level + shared stats)
       GET  /api/trust?names=a,b   -> several players (max 32)
       GET  /api/wanted            -> players seen recently with no fresh stats
       POST /api/stats             -> {"client", "players": [{"name", "stats", "ranks"}]}  (max 20)
       POST /api/seen              -> {"client", "names": [...]}                          (max 50)
    Reports are never accepted here: only through the Discord bot.
    """
    routes = web.RouteTableDef()
    posts = defaultdict(deque)   # ip -> timestamps of recent POSTs

    def rate_limited(request):
        ip = request.headers.get("X-Forwarded-For", request.remote or "?").split(",")[0].strip()
        q, now = posts[ip], time.time()
        while q and q[0] < now - 3600:
            q.popleft()
        if len(q) >= max_posts_per_hour:
            return True
        q.append(now)
        return False

    def player(name):
        return {**store.trust(name), "shared": store.shared_stats(name)}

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
        return web.json_response(player(name), headers=headers())

    @routes.get("/api/trust")
    async def many(request):
        names = [n for n in request.query.get("names", "").split(",") if n][:32]
        if not names or not all(valid_name(n) for n in names):
            return web.json_response({"error": "give up to 32 valid names: ?names=a,b,c"}, status=400)
        return web.json_response({"players": [player(n) for n in names]}, headers=headers())

    @routes.get("/api/wanted")
    async def wanted(request):
        try:
            limit = max(1, min(50, int(request.query.get("limit", 20))))
        except ValueError:
            limit = 20
        return web.json_response({"names": store.wanted(limit)}, headers=headers())

    async def read_json(request):
        if rate_limited(request):
            raise web.HTTPTooManyRequests(text="slow down")
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="invalid JSON")
        if not isinstance(data, dict) or not CLIENT_RE.match(str(data.get("client", ""))):
            raise web.HTTPBadRequest(text="missing client id")
        return data

    @routes.post("/api/stats")
    async def post_stats(request):
        data = await read_json(request)
        players = data.get("players")
        if not isinstance(players, list) or not 0 < len(players) <= 20:
            raise web.HTTPBadRequest(text="players: 1 to 20 entries")
        results = {}
        for p in players:
            if isinstance(p, dict):
                results[str(p.get("name"))] = store.submit_stats(str(p.get("name")), p.get("stats"),
                                                                 p.get("ranks"), data["client"])
        return web.json_response({"results": results})

    @routes.post("/api/seen")
    async def post_seen(request):
        data = await read_json(request)
        names = data.get("names")
        if not isinstance(names, list):
            raise web.HTTPBadRequest(text="names must be a list")
        return web.json_response({"added": store.add_seen([str(n) for n in names], data["client"])})

    app = web.Application()
    app.add_routes(routes)
    return app
