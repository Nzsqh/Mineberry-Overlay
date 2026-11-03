#!/usr/bin/env python3
"""
MineBerry BedWars Overlay
-------------------------
Reads Minecraft's latest.log, picks up /stat results, stores them in a
local database (stats.db) and shows them in a small transparent window
that stays on top of the game.

Run:      python mineberry_overlay.py
Options:  --log PATH       use a specific log file
          --lang en|fr|ru  interface language
          --replay         re-read the whole log from the start (for testing)
"""
import argparse
import json
import os
import re
import sqlite3
import string
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QLocale, QPoint, QPointF, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QInputDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QMenu,
    QPlainTextEdit, QPushButton, QSizeGrip, QSlider, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

__version__ = "0.6.0"
GITHUB_REPO = "Nzsqh/Mineberry-Overlay"
IS_WINDOWS = sys.platform.startswith("win")

if IS_WINDOWS:
    import ctypes
    import ctypes.wintypes
    import winsound

# --------------------------------------------------------------------------
# Paths and configuration
# --------------------------------------------------------------------------
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
DB_PATH = APP_DIR / "stats.db"
CAPTURE_PATH = APP_DIR / "chat_capture.txt"
SCREENSHOT_DIR = APP_DIR / "screenshots"

NAME = r"[A-Za-z0-9_]{2,16}"
RANK_PREFIX = r"(?:\[[^\]]{1,20}\]\s*)?"   # e.g. "[VIP] Name"
# Start of a kill line: optional symbols / team tag, then the victim (never the word "Bed")
# Start of a game message: optional symbols, then MineBerry's "BedWars ➥ " prefix
# (the arrow is often written "?" in the log), then an optional rank like "[Player]"
MSG_START = r"^[^A-Za-z0-9_\[]*(?:(?:BedWars|SkyWars)\s*[^\sA-Za-z0-9_\[]*\s+)?" + RANK_PREFIX
# Start of a kill line: the victim (never the word "Bed")
KILL_START = MSG_START + r"(?!(?i:bed)\b)(?P<victim>" + NAME + r")\s+"

DEFAULT_CONFIG = {
    "log_path": "",            # empty = auto-detect
    "username": "",            # empty = read from "Setting user:" in the log
    "language": "",            # "en", "fr" or "ru" (empty = system language)
    "theme": "dark",           # dark, midnight, berry, oled, glass
    "opacity": 0.92,
    "window": {"x": 40, "y": 40, "w": 740, "h": 390},
    "hidden_columns": ["kdr"],  # e.g. ["kdr", "met"]
    "stale_days": 7,           # after this, a player's stats need refreshing
    "capture_chat": True,      # writes every chat line to chat_capture.txt
    "alert_fkdr": 3.0,         # alert when a player at or above this FKDR joins (0 = off)
    "alert_sound": True,
    "auto_hide": False,        # hide the overlay when Minecraft isn't the active window (Windows)
    "game_window_keywords": ["Minecraft", "Lunar Client", "Badlion", "Feather", "LabyMod"],
    "game_click_through": True,  # clicks go through the overlay while Minecraft is the active window (Windows)
    "hotkeys": {"toggle": "Insert", "click_through": "Home", "screenshot": "End"},  # Windows only
    "auto_screenshot": True,   # capture your screen when an orange/red suspect kills you
    "report_expire_days": 30,  # reports older than this no longer count
    "community_api": "",       # community trust server, e.g. "http://1.2.3.4:25571" (empty = off)
    "community_refresh": 300,  # seconds before a player's community data is fetched again (5 min)
    "community_share": True,   # send your /stat results and the players you meet to the community server
    "help_wanted": True,       # add players the community is looking for to your /stat queue
    "client_id": "",           # random id of this overlay for the community server (created on first launch)
    "check_updates": True,
    "team_color_ignore": ["7", "f", "r"],  # colour codes that are not team colours
    # FKDR colour thresholds: [threshold, colour]
    "fkdr_colors": [
        [0.0, "#9aa0a6"], [0.5, "#e8eaed"], [1.0, "#fdd663"],
        [2.0, "#f6a04d"], [4.0, "#f28b82"], [8.0, "#c58af9"],
    ],
    # ---- Server messages (TO CALIBRATE against a real latest.log) ----
    # Each entry is a list of regexes tried in order (EN / FR / RU variants).
    "patterns": {
        "stat_header": [r"(?i)Statisti(?:cs|ques|ка)\s+BedWars\W*(?P<player>" + NAME + r")\b"],
        # "BedWars ➥ [Player] Name has joined 11/16" (MineBerry), "Name has joined (3/8)!"…
        "join": [
            MSG_START + r"(?P<player>" + NAME + r")\s+(?:has joined|joined|a rejoint|присоединил(?:ся|ась))\b"
            r"(?:\D{0,12}?(?P<count>\d+)\s*/\s*(?P<max>\d+))?",
        ],
        "quit": [
            MSG_START + r"(?P<player>" + NAME + r")\s+(?:has quit|has left|left|a quitté|вышел|вышла|покинул)\b",
        ],
        "game_start": [r"(?i)only the strongest team will win", r"(?i)^the game has started",
                       r"(?i)la partie a commencé", r"(?i)игра началась"],
        # a comma-separated list of usernames (e.g. the result of /list or /who)
        "player_list": [r"^\s*(?:" + NAME + r",\s+)+" + NAME + r"\s*$"],
        "kill": [
            # "<victim> was <anything> by <killer>": killed, shot, knocked into the void, thrown off…
            KILL_START + r"(?:was|got|has been)\s+[^:]{0,60}?\bby\s+\W*" + RANK_PREFIX + r"(?P<killer>" + NAME + r")\b",
            KILL_START + r"a été\s+[^:]{0,60}?\bpar\s+\W*" + RANK_PREFIX + r"(?P<killer>" + NAME + r")\b",
            KILL_START + r"(?:был|была)\s+[^:]{0,60}?\s(?P<killer>" + NAME + r")\W*$",
            # deaths without a killer
            KILL_START + r"(?:died|fell|est mort|est tombée?|умер|умерла|упал|упала)\b",
        ],
        "final_marker": [r"(?i)FINAL KILL", r"(?i)ФИНАЛЬНОЕ УБИЙСТВО"],
        "bed": [r"(?i)BED DESTRUCTION.*?\bby\s+(?P<player>" + NAME + r")", r"(?i)bed .*?(?:destroyed|broken) by\s+(?P<player>" + NAME + r")"],
        "game_end": [r"(?i)^\s*(?:winner|victory|game over|vous avez gagné|victoire|победа)",
                     r"(?i)game will reset in", r"(?i)\bteam won!"],
        "win": [r"(?i)^\s*(?:victory|you won|vous avez gagné|victoire|победа|вы победили)"],
    },
}

CHAT_RE = re.compile(r"\[CHAT\]\s?(.*)$")
LOG_PREFIX_RE = re.compile(r"^\s*\[\d{1,2}:\d{2}:\d{2}")   # "[21:00:01] [Client thread/INFO]: ..."
COLOR_RE = re.compile(r"§.")
SETUSER_RE = re.compile(r"Setting user:\s*(" + NAME + r")")

STAT_LINE_RE = re.compile(
    r"(?P<label>Final Kills|Final Deaths|Kills|Deaths|Games|Wins|Broken Beds|Time Played)\s*:\s*"
    r"(?P<value>[^(]+?)\s*(?:\(#(?P<rank>[\d,.\s]+)\))?\s*$",
    re.I,
)
LABEL_TO_KEY = {
    "kills": "kills", "deaths": "deaths", "final kills": "finals",
    "final deaths": "final_deaths", "games": "games", "wins": "wins",
    "broken beds": "beds", "time played": "time_sec",
}
STAT_KEYS = ["kills", "deaths", "finals", "final_deaths", "games", "wins", "beds", "time_sec"]

# Player tags: key -> (glyph, colour). Tags in ALERT_TAGS trigger an alert.
TAGS = {
    "friend": ("★", "#81c995"),
    "danger": ("⚠", "#f6a04d"),
    "cheater": ("☠", "#f28b82"),
    "teamer": ("⚑", "#fdd663"),
}
ALERT_TAGS = {"danger", "cheater", "teamer"}

# Cheat reports: reason -> glyph. Trust level 0 green, 1 yellow, 2 orange, 3 red.
REPORT_REASONS = {"movement": "🏃", "combat": "⚔", "other": "❔"}
TRUST_COLORS = ["#81c995", "#fdd663", "#f6a04d", "#f28b82"]
TRUST_THRESHOLDS = (1, 2, 3)   # reports (in different games) needed for yellow / orange / red
SUSPECT_LEVEL = 2              # orange and above: alert + automatic screenshot


def trust_level(count):
    return sum(count >= t for t in TRUST_THRESHOLDS)

# Minecraft colour codes, used for team colours
MC_COLORS = {
    "0": "#000000", "1": "#0000AA", "2": "#00AA00", "3": "#00AAAA", "4": "#AA0000",
    "5": "#AA00AA", "6": "#FFAA00", "7": "#AAAAAA", "8": "#555555", "9": "#5555FF",
    "a": "#55FF55", "b": "#55FFFF", "c": "#FF5555", "d": "#FF55FF", "e": "#FFFF55", "f": "#FFFFFF",
}


def deep_merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def read_user_config():
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as e:  # broken config: keep defaults
        print("Could not read config.json:", e)
        return {}


def load_config():
    return deep_merge(DEFAULT_CONFIG, read_user_config())


# Only these keys are written automatically: "patterns" only end up in
# config.json if you add them yourself (to override the defaults).
SAVED_KEYS = ("log_path", "username", "language", "theme", "opacity", "window", "hidden_columns",
              "stale_days", "capture_chat", "alert_fkdr", "alert_sound", "auto_hide", "hotkeys",
              "check_updates", "auto_screenshot", "report_expire_days", "community_api",
              "community_share", "help_wanted", "client_id", "game_click_through")


def save_config(cfg):
    data = read_user_config()
    data.update({k: cfg[k] for k in SAVED_KEYS if k in cfg})
    try:
        CONFIG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("Could not save config.json:", e)


# --------------------------------------------------------------------------
# Log reading
# --------------------------------------------------------------------------
# Folders where launchers keep their Minecraft instances. Each is searched (a few levels deep)
# for "logs/latest.log", so every version and most launchers are found automatically.
LAUNCHERS = [
    # (label, folder relative to APPDATA or HOME, base)
    ("Minecraft / Forge / LabyMod / TLauncher", ".minecraft", "appdata"),
    ("TLauncher", ".tlauncher", "appdata"),
    ("Lunar Client", ".lunarclient", "home"),
    ("Feather", ".feather", "appdata"),
    ("Badlion", ".minecraft/logs/blclient", "appdata"),
    ("Prism Launcher", "PrismLauncher/instances", "appdata"),
    ("MultiMC", "MultiMC/instances", "appdata"),
    ("CurseForge", "curseforge/minecraft/Instances", "home"),
    ("Modrinth", "ModrinthApp/profiles", "appdata"),
    ("Modrinth", "com.modrinth.theseus/profiles", "appdata"),
    ("ATLauncher", "ATLauncher/instances", "appdata"),
    ("GDLauncher", "gdlauncher_next/instances", "appdata"),
    ("Minecraft (macOS)", "Library/Application Support/minecraft", "home"),
    ("Minecraft (Linux)", ".minecraft", "home"),
]
# Big folders that never hold logs: skipped to keep the search fast
SKIP_DIRS = {"assets", "libraries", "versions", "mods", "resourcepacks", "shaderpacks", "saves", "screenshots",
             "jre", "runtime", "natives", "cache", "crash-reports", "config", "texturepacks", "jars", "licenses"}


def launcher_label(path):
    low = str(path).replace("\\", "/").lower()
    for key, label in (("lunarclient", "Lunar Client"), ("blclient", "Badlion"), (".feather", "Feather"),
                       ("tlauncher", "TLauncher"), ("prismlauncher", "Prism Launcher"), ("multimc", "MultiMC"),
                       ("curseforge", "CurseForge"), ("modrinth", "Modrinth"), ("atlauncher", "ATLauncher"),
                       ("gdlauncher", "GDLauncher"), ("labymod", "LabyMod")):
        if key in low:
            return label
    return "Minecraft"


def candidate_logs(home=None, appdata=None, max_depth=6):
    """Every `latest.log` inside a `logs` folder of a known launcher."""
    home = Path(home or Path.home())
    appdata = Path(appdata or os.environ.get("APPDATA", home))
    found = set()
    for _, rel, base in LAUNCHERS:
        root = (appdata if base == "appdata" else home) / rel
        if not root.is_dir():
            continue
        root_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).parts) - root_depth
            dirnames[:] = [] if depth >= max_depth else [d for d in dirnames if d.lower() not in SKIP_DIRS]
            if "latest.log" in filenames and Path(dirpath).name.lower() in ("logs", "minecraft"):
                path = Path(dirpath) / "latest.log"
                if is_game_log(path):
                    found.add(path)
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


GAME_LOG_MARKERS = ("Setting user:", "[CHAT]", "LWJGL", "Minecraft")


def is_game_log(path):
    """Tells a game log from a launcher's own log (which has no chat)."""
    try:
        with open(path, "rb") as f:
            head = f.read(300_000).decode("utf-8", "replace")
    except OSError:
        return False
    return "Setting user:" in head or "[CHAT]" in head or ("LWJGL" in head and "Minecraft" in head)


def find_log(**kw):
    found = candidate_logs(**kw)
    return found[0] if found else None   # most recently written


class LogTailer:
    """Follows a file like `tail -f`, handling game restarts."""

    def __init__(self, path, replay=False):
        self.path = Path(path) if path else None
        self.replay = replay
        self.pos = None
        self.buf = b""

    def set_path(self, path):
        self.path = Path(path)
        self.pos = None
        self.buf = b""

    def poll(self):
        if not self.path:
            return []
        try:
            size = self.path.stat().st_size
        except OSError:
            return []
        if self.pos is None:
            self.pos = 0 if self.replay else size
        if size < self.pos:          # new latest.log (game restarted)
            self.pos, self.buf = 0, b""
        if size == self.pos:
            return []
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
                self.pos = f.tell()
        except OSError:
            return []
        parts = (self.buf + data).split(b"\n")
        self.buf = parts.pop()
        out = []
        for raw in parts:
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                line = raw.decode("cp1252", "replace")
            out.append(line.rstrip("\r"))
        return out


# --------------------------------------------------------------------------
# Local database
# --------------------------------------------------------------------------
class StatsDB:
    EXTRA_COLUMNS = {
        "tag": "TEXT", "note": "TEXT", "first_seen": "REAL",
        "my_kills": "INT DEFAULT 0", "my_finals": "INT DEFAULT 0",
        "their_kills": "INT DEFAULT 0", "their_finals": "INT DEFAULT 0",
    }

    def __init__(self, path):
        self.con = sqlite3.connect(str(path))
        self.con.row_factory = sqlite3.Row
        self.con.execute(
            """CREATE TABLE IF NOT EXISTS players (
                name TEXT PRIMARY KEY COLLATE NOCASE,
                display TEXT,
                kills INT, deaths INT, finals INT, final_deaths INT,
                games INT, wins INT, beds INT, time_sec INT,
                ranks TEXT,
                updated REAL,
                seen_count INT DEFAULT 0,
                last_seen REAL
            )"""
        )
        existing = {r[1] for r in self.con.execute("PRAGMA table_info(players)")}
        for col, decl in self.EXTRA_COLUMNS.items():   # migrate databases from v0.1
            if col not in existing:
                self.con.execute(f"ALTER TABLE players ADD COLUMN {col} {decl}")
        self.con.execute(
            f"""CREATE TABLE IF NOT EXISTS history (
                name TEXT COLLATE NOCASE, ts REAL, {", ".join(k + " INT" for k in STAT_KEYS)}
            )"""
        )
        self.con.execute("CREATE INDEX IF NOT EXISTS history_name ON history(name, ts)")
        self.con.execute(
            """CREATE TABLE IF NOT EXISTS reports (
                name TEXT COLLATE NOCASE, reason TEXT, game_id TEXT, ts REAL,
                source TEXT DEFAULT 'local'
            )"""
        )
        self.con.execute("CREATE INDEX IF NOT EXISTS reports_name ON reports(name, ts)")
        self.con.commit()

    def get(self, name):
        r = self.con.execute("SELECT * FROM players WHERE name = ?", (name,)).fetchone()
        return dict(r) if r else None

    def ensure(self, name):
        self.con.execute("INSERT OR IGNORE INTO players (name, display) VALUES (?, ?)", (name, name))

    def save_stats(self, name, stats, ranks, ts=None):
        ts = ts or time.time()
        vals = [stats.get(k) for k in STAT_KEYS]
        self.con.execute(
            f"""INSERT INTO players (name, display, {", ".join(STAT_KEYS)}, ranks, updated)
                VALUES (?, ?, {", ".join("?" * len(STAT_KEYS))}, ?, ?)
                ON CONFLICT(name) DO UPDATE SET display = excluded.display,
                {", ".join(f"{k} = excluded.{k}" for k in STAT_KEYS)},
                ranks = excluded.ranks, updated = excluded.updated""",
            [name, name, *vals, json.dumps(ranks), ts],
        )
        last = self.con.execute(
            f"SELECT {', '.join(STAT_KEYS)} FROM history WHERE name = ? ORDER BY ts DESC LIMIT 1", (name,)
        ).fetchone()
        if last is None or [last[k] for k in STAT_KEYS] != vals:   # only keep real changes
            self.con.execute(
                f"INSERT INTO history (name, ts, {', '.join(STAT_KEYS)}) VALUES (?, ?, {', '.join('?' * len(STAT_KEYS))})",
                [name, ts, *vals],
            )
        self.con.commit()

    def mark_seen(self, name):
        now = time.time()
        self.con.execute(
            """INSERT INTO players (name, display, seen_count, last_seen, first_seen) VALUES (?, ?, 1, ?, ?)
               ON CONFLICT(name) DO UPDATE SET seen_count = COALESCE(seen_count, 0) + 1,
               last_seen = excluded.last_seen, first_seen = COALESCE(first_seen, excluded.first_seen)""",
            (name, name, now, now),
        )
        self.con.commit()

    def add_encounter(self, name, my_kills=0, my_finals=0, their_kills=0, their_finals=0):
        self.ensure(name)
        self.con.execute(
            """UPDATE players SET my_kills = COALESCE(my_kills, 0) + ?, my_finals = COALESCE(my_finals, 0) + ?,
               their_kills = COALESCE(their_kills, 0) + ?, their_finals = COALESCE(their_finals, 0) + ?
               WHERE name = ?""",
            (my_kills, my_finals, their_kills, their_finals, name),
        )
        self.con.commit()

    def set_tag(self, name, tag):
        self.ensure(name)
        self.con.execute("UPDATE players SET tag = ? WHERE name = ?", (tag or None, name))
        self.con.commit()

    def set_note(self, name, note):
        self.ensure(name)
        self.con.execute("UPDATE players SET note = ? WHERE name = ?", ((note or "").strip() or None, name))
        self.con.commit()

    # -- cheat reports -----------------------------------------------------------
    def add_report(self, name, reason, game_id):
        """One report per player per game: reporting again in the same game only changes the reason."""
        self.ensure(name)
        self.con.execute("DELETE FROM reports WHERE name = ? AND game_id = ? AND source = 'local'", (name, game_id))
        self.con.execute("INSERT INTO reports (name, reason, game_id, ts) VALUES (?, ?, ?, ?)",
                         (name, reason, game_id, time.time()))
        self.con.commit()

    def clear_reports(self, name):
        self.con.execute("DELETE FROM reports WHERE name = ? AND source = 'local'", (name,))
        self.con.commit()

    def trust(self, name, expire_days=30):
        """-> (level 0-3, main reason or None, {reason: count}, number of reports)"""
        since = time.time() - expire_days * 86400
        rows = self.con.execute(
            "SELECT reason, COUNT(DISTINCT game_id) AS n FROM reports WHERE name = ? AND ts >= ? GROUP BY reason",
            (name, since)).fetchall()
        reasons = {r["reason"]: r["n"] for r in rows}
        total = self.con.execute(
            "SELECT COUNT(DISTINCT game_id) FROM reports WHERE name = ? AND ts >= ?", (name, since)).fetchone()[0]
        main = max(reasons, key=reasons.get) if reasons else None
        return trust_level(total), main, reasons, total

    def to_lookup(self, stale_days, me=None, limit=50):
        limit_ts = time.time() - stale_days * 86400
        rows = self.con.execute(
            """SELECT display FROM players
               WHERE last_seen IS NOT NULL AND (updated IS NULL OR updated < ?)
               ORDER BY last_seen DESC LIMIT ?""",
            (limit_ts, limit + 1),
        ).fetchall()
        out = [r["display"] for r in rows if not me or r["display"].lower() != me.lower()][:limit]
        if me:   # your own /stat feeds the progression chart: ask for it twice a day
            mine = self.get(me)
            if not mine or not mine.get("updated") or mine["updated"] < time.time() - 12 * 3600:
                out.insert(0, me)
        return out

    def history(self, name):
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM history WHERE name = ? ORDER BY ts", (name,)).fetchall()]

    def count(self):
        return self.con.execute("SELECT COUNT(*) FROM players WHERE updated IS NOT NULL").fetchone()[0]

    def merge(self, path):
        """Imports another stats.db: keeps whichever stats are the most recent.
        Your own tags, notes and encounters are never overwritten."""
        self.con.commit()
        self.con.execute("ATTACH DATABASE ? AS other", (str(path),))
        try:
            cols = {r[1] for r in self.con.execute("PRAGMA other.table_info(players)")}
            if not {"name", "updated", *STAT_KEYS} <= cols:
                raise ValueError("not an overlay database")
            rows = [dict(r) for r in self.con.execute(
                f"SELECT name, display, {', '.join(STAT_KEYS)}, ranks, updated FROM other.players "
                "WHERE updated IS NOT NULL").fetchall()]
        finally:
            self.con.execute("DETACH DATABASE other")
        n = 0
        for r in rows:
            mine = self.get(r["name"])
            if mine and mine.get("updated") and mine["updated"] >= r["updated"]:
                continue
            try:
                ranks = json.loads(r["ranks"] or "{}")
            except ValueError:
                ranks = {}
            self.save_stats(r["display"] or r["name"], {k: r[k] for k in STAT_KEYS}, ranks, ts=r["updated"])
            n += 1
        return n


# --------------------------------------------------------------------------
# Chat parsing
# --------------------------------------------------------------------------
def to_int(text):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0


def parse_duration(text):
    total = 0
    for n, unit in re.findall(r"(\d+)\s*(d|j|h|min|m|sec|s)\b", text.lower()):
        n = int(n)
        total += n * {"d": 86400, "j": 86400, "h": 3600, "min": 60, "m": 60}.get(unit, 1)
    return total


def ratio(a, b):
    if a is None or b is None:
        return None
    return a / b if b else float(a)


def player_ratios(st):
    if not st or st.get("updated") is None:
        return None, None, None
    return (ratio(st.get("finals"), st.get("final_deaths")),
            ratio(st.get("wins"), (st.get("games") or 0) - (st.get("wins") or 0)),
            ratio(st.get("kills"), st.get("deaths")))


class Tracker:
    """Consumes log lines and keeps the current game, session and database up to date."""

    def __init__(self, cfg, db):
        self.cfg = cfg
        self.db = db
        self.username = cfg.get("username") or ""
        self.compile_patterns()
        self.pending_stat = None        # (name, {stats}, {ranks}, t)
        self.game = {}                  # name -> per-game dict
        self.game_started = False
        self.game_ended = False
        self.last_event = 0.0
        self.alerts = []                # (name, reason) waiting to be shown
        self.captures = []              # (killer, reason) -> automatic screenshots
        self.community = {}             # name (lower) -> data from the community trust server
        self.saved = []                 # names whose /stat was just saved (for a notification)
        self.seen_outbox = set()        # players met in games, to send to the community server
        self.listed = []                # sizes of player lists read (for a notification)
        self.session_base = None        # your first /stat of the session
        self.session_last = None        # your latest /stat
        self.wanted = []                # players the community is looking for
        self.in_chat = False            # the previous log line was a chat message
        self.lines_read = 0
        self.chat_read = 0
        self.game_id = f"g{time.time():.0f}"
        self.session = {"kills": 0, "finals": 0, "deaths": 0, "final_deaths": 0,
                        "beds": 0, "games": 0, "wins": 0, "start": time.time()}
        self.capture = None
        if cfg.get("capture_chat"):
            try:
                self.capture = open(CAPTURE_PATH, "a", encoding="utf-8")
            except OSError:
                self.capture = None

    def compile_patterns(self):
        self.p = {}
        for key, lst in self.cfg["patterns"].items():
            comp = []
            for pat in (lst if isinstance(lst, list) else [lst]):
                try:
                    comp.append(re.compile(pat))
                except re.error as e:
                    print(f"Invalid regex in patterns.{key}: {e}")
            self.p[key] = comp

    def match(self, key, text):
        for rx in self.p.get(key, []):
            m = rx.search(text)
            if m:
                return m
        return None

    # -- game ----------------------------------------------------------------
    def reset_game(self):
        self.game = {}
        self.game_id = f"g{time.time():.0f}"
        self.game_started = False
        self.game_ended = False

    def add_player(self, name, raw=None):
        key = name.lower()
        if key not in self.game:
            self.game[key] = {"name": name, "kills": 0, "finals": 0, "beds": 0, "team": None,
                              "dead": False, "final_dead": False, "left": False, "alert": None}
            self.db.mark_seen(name)
            if not self.is_me(name):
                self.seen_outbox.add(name)
            self.check_alert(self.game[key])
        p = self.game[key]
        p["left"] = False
        if raw:
            team = self.team_of(raw, name)
            if team:
                p["team"] = team
        return p

    def check_alert(self, p):
        if self.is_me(p["name"]) or self.game_started:
            return
        st = self.db.get(p["name"]) or {}
        fkdr = player_ratios(st)[0]
        threshold = float(self.cfg.get("alert_fkdr") or 0)
        level, reason, _, _ = self.combined_trust(p["name"])
        if level >= SUSPECT_LEVEL:
            p["alert"] = ("trust", (level, reason))
        elif st.get("tag") in ALERT_TAGS:
            p["alert"] = ("tag", st["tag"])
        elif threshold > 0 and fkdr is not None and fkdr >= threshold:
            p["alert"] = ("fkdr", fkdr)
        if p["alert"]:
            self.alerts.append((p["name"], p["alert"]))

    def expire_days(self):
        return float(self.cfg.get("report_expire_days") or 30)

    def combined_trust(self, name):
        """-> (level, reason, local level, community data or None): the worst of your reports and the community's."""
        local, reason, _, _ = self.db.trust(name, self.expire_days())
        com = self.community.get(name.lower())
        c_level = (com or {}).get("level") or 0
        if c_level > local:
            return c_level, com.get("main"), local, com
        return local, reason, local, com

    def recheck_alerts(self):
        """Community data arrives a bit after players join: check the alerts again."""
        for p in self.game.values():
            if not p["alert"]:
                self.check_alert(p)

    def is_suspect(self, name):
        level, reason, _, _ = self.combined_trust(name)
        tag = (self.db.get(name) or {}).get("tag")
        if level >= SUSPECT_LEVEL:
            return reason or "other"
        return "cheater" if tag == "cheater" else None

    def report(self, name, reason):
        self.db.add_report(name, reason, self.game_id)

    def team_of(self, raw, name):
        """Team = last colour code written right before the player's name."""
        i = raw.find(name)
        if i < 0:
            return None
        codes = re.findall(r"§([0-9a-fr])", raw[:i], re.I)
        if not codes:
            return None
        c = codes[-1].lower()
        return None if c in self.cfg.get("team_color_ignore", []) else c

    def is_me(self, name):
        return bool(self.username) and name.lower() == self.username.lower()

    # -- log line --------------------------------------------------------
    def feed(self, line):
        """Returns True if something changed."""
        self.lines_read += 1
        m = SETUSER_RE.search(line)
        if m and not self.cfg.get("username"):
            self.username = m.group(1)
            self.in_chat = False
            return True
        m = CHAT_RE.search(line)
        if m:
            raw = m.group(1)
            self.in_chat = True
        elif self.in_chat and line.strip() and not LOG_PREFIX_RE.match(line):
            # A multi-line chat message (like the /stat result on recent versions)
            # is logged as ONE entry: only its first line carries "[CHAT]".
            raw = line
        else:
            self.in_chat = False
            return False
        self.chat_read += 1
        text = COLOR_RE.sub("", raw).strip()
        if not text:
            return False
        if self.capture:
            try:
                self.capture.write(time.strftime("%H:%M:%S ") + text + "\n")
                self.capture.flush()
            except OSError:
                pass
        return self.handle_chat(text, raw)

    def handle_chat(self, text, raw=None):
        now = time.time()
        raw = raw if raw is not None else text

        # 1) /stat block
        m = self.match("stat_header", text)
        if m:
            self.flush_stat()
            self.pending_stat = (m.group("player"), {}, {}, now)
            return False
        if self.pending_stat:
            sm = STAT_LINE_RE.search(text)
            if sm:
                key = LABEL_TO_KEY[sm.group("label").lower()]
                val = sm.group("value")
                self.pending_stat[1][key] = parse_duration(val) if key == "time_sec" else to_int(val)
                if sm.group("rank"):
                    self.pending_stat[2][key] = to_int(sm.group("rank"))
                if len(self.pending_stat[1]) >= len(STAT_KEYS):
                    return self.flush_stat()
                return False
            changed = self.flush_stat()   # line outside the block: close it
            return self.handle_game(text, raw, now) or changed
        return self.handle_game(text, raw, now)

    def flush_stat(self):
        if not self.pending_stat:
            return False
        name, stats, ranks, _ = self.pending_stat
        self.pending_stat = None
        if len(stats) < 3:      # block too incomplete, ignore it
            return False
        self.db.save_stats(name, stats, ranks)
        self.saved.append(name)
        if self.is_me(name):            # your own /stat: first one = start of session, then the latest
            if self.session_base is None:
                self.session_base = dict(stats)
            self.session_last = dict(stats)
        return True

    def handle_game(self, text, raw, now):
        if self.match("player_list", text):
            names = [n.strip() for n in text.split(",")]
            for name in names:          # every listed player goes to your /stat queue (and the community's)
                self.db.mark_seen(name)
                if not self.is_me(name):
                    self.seen_outbox.add(name)
            self.listed.append(len(names))
            return True

        m = self.match("join", text)
        if m:
            name = m.group("player")
            count = int(m.groupdict().get("count") or 0)
            stale = now - self.last_event > 300
            if self.game_ended or stale or (self.game_started and count) or (count == 1):
                self.reset_game()
            if self.username:
                self.add_player(self.username)
            self.add_player(name, raw)
            self.last_event = now
            return True

        m = self.match("quit", text)
        if m:
            p = self.game.get(m.group("player").lower())
            if p and not self.game_started:
                del self.game[m.group("player").lower()]
            elif p:
                p["left"] = True
            self.last_event = now
            return True

        if self.match("game_start", text):
            self.game_started = True
            self.game_ended = False
            self.session["games"] += 1
            self.last_event = now
            return True

        m = self.match("bed", text)
        if m:
            p = self.add_player(m.group("player"), raw)
            p["beds"] += 1
            if self.is_me(p["name"]):
                self.session["beds"] += 1
            self.last_event = now
            return True

        m = self.match("kill", text)
        if m:
            final = self.match("final_marker", text) is not None
            self.game_started = True
            victim = self.add_player(m.group("victim"), raw)
            killer_name = m.groupdict().get("killer")
            victim["dead"] = True
            if final:
                victim["final_dead"] = True
            if killer_name:
                killer = self.add_player(killer_name, raw)
                killer["kills"] += 1
                if final:
                    killer["finals"] += 1
                if self.is_me(killer_name) and not self.is_me(victim["name"]):
                    self.session["kills"] += 1
                    self.session["finals"] += int(final)
                    self.db.add_encounter(victim["name"], my_kills=1, my_finals=int(final))
                elif self.is_me(victim["name"]):
                    self.db.add_encounter(killer_name, their_kills=1, their_finals=int(final))
                    suspect = self.is_suspect(killer_name)
                    if suspect and self.cfg.get("auto_screenshot", True):
                        self.captures.append((killer_name, suspect))
            if self.is_me(victim["name"]):
                self.session["deaths"] += 1
                self.session["final_deaths"] += int(final)
            self.last_event = now
            return True

        if self.match("win", text):
            self.session["wins"] += 1
        if self.match("game_end", text):
            self.game_ended = True
            self.last_event = now
            return True
        return False

    def session_view(self):
        """Session numbers. Finals, final deaths and wins can't be seen in MineBerry's chat:
        they come from the difference between your first and latest /stat of the session."""
        s = dict(self.session)
        if self.session_base and self.session_last:
            delta = {k: self.session_last.get(k, 0) - self.session_base.get(k, 0) for k in STAT_KEYS}
            for k in ("finals", "final_deaths", "wins"):
                s[k] = max(s[k], delta[k])
            s["games"] = max(s["games"], delta["games"])
            s["from_stat"] = True
        return s

    # -- data for the UI -----------
    def rows(self):
        out = []
        for p in self.game.values():
            st = self.db.get(p["name"]) or {}
            fkdr, wlr, kdr = player_ratios(st)
            level, reason, local_level, com = self.combined_trust(p["name"])
            n_reports = self.db.trust(p["name"], self.expire_days())[3]
            out.append({
                "trust": level, "trust_reason": reason, "reports": n_reports, "community": com,
                **p,
                "known": st.get("updated") is not None,
                "fkdr": fkdr, "wlr": wlr, "kdr": kdr,
                "s_kills": st.get("kills"), "s_finals": st.get("finals"), "s_wins": st.get("wins"), "s_games": st.get("games"),
                "met": st.get("seen_count") or 0,
                "tag": st.get("tag"), "note": st.get("note"),
                "my_kills": st.get("my_kills") or 0, "my_finals": st.get("my_finals") or 0,
                "their_kills": st.get("their_kills") or 0, "their_finals": st.get("their_finals") or 0,
                "me": self.is_me(p["name"]),
            })
        # Group by team when teams are known: most dangerous team first.
        threat = {}
        for r in out:
            if r["team"] and not r["final_dead"]:
                threat[r["team"]] = threat.get(r["team"], 0) + (r["fkdr"] or 0)
        my_team = next((r["team"] for r in out if r["me"]), None)

        def team_rank(r):
            if not r["team"]:
                return (2, 0)
            if r["team"] == my_team:
                return (0, 0)
            return (1, -threat.get(r["team"], 0))

        out.sort(key=lambda r: (team_rank(r), r["team"] or "", r["final_dead"],
                                r["fkdr"] is None, -(r["fkdr"] or 0)))
        return out

    def lookup_queue(self):
        queue = self.db.to_lookup(self.cfg.get("stale_days", 7), me=self.username or None)
        if self.cfg.get("help_wanted", True) and self.wanted:
            limit_ts = time.time() - float(self.cfg.get("stale_days", 7)) * 86400
            have = {n.lower() for n in queue}
            for name in self.wanted:      # the community's wishes come after your own players
                st = self.db.get(name) or {}
                if name.lower() not in have and (st.get("updated") or 0) < limit_ts and not self.is_me(name):
                    queue.append(name)
                    have.add(name.lower())
        return queue


# --------------------------------------------------------------------------
# Languages
# --------------------------------------------------------------------------
LANGUAGES = {"en": "English", "fr": "Français", "ru": "Русский"}
COLUMN_KEYS = ["player", "trust", "fkdr", "wlr", "kdr", "kills", "finals", "wins", "games", "met", "game"]
THEME_KEYS = ["dark", "midnight", "berry", "oled", "glass"]

TEXTS = {
    "en": {
        "columns": {"player": "Player", "trust": "Trust", "fkdr": "FKDR", "wlr": "WLR", "kdr": "KDR", "kills": "Kills", "finals": "Finals",
                    "wins": "Wins", "games": "Games", "met": "Met", "game": "Game"},
        "tip_log": "Choose the latest.log file", "tip_lang": "Language", "tip_settings": "Settings",
        "tip_compact": "Collapse / expand the table", "tip_minimize": "Minimize to the taskbar", "tip_close": "Close",
        "tip_copy": "Copies the next /stat command. Paste it in chat in the lobby (Ctrl+V).",
        "tip_opacity": "Opacity", "tip_update": "A new version is available",
        "empty": "Waiting for a game… Players will show up here.",
        "unknown_user": "unknown username",
        "status": "{user} · {n} players in database",
        "no_log": "latest.log not found — click 📂",
        "you": "you",
        "session": "Session ({mins} min): {kills} kills · {finals} finals · FKDR {fkdr} · {beds} beds · {wins}/{games} wins",
        "queue_one": "{n} player to look up in the lobby",
        "queue_many": "{n} players to look up in the lobby",
        "queue_none": "Every player you met is up to date ✓",
        "copy": "Copy /stat", "copy_name": "Copy /stat {name}", "copied": "Copied ✓ (Ctrl+V in chat)",
        "choose_log": "Choose latest.log", "all_files": "All files",
        "tag_none": "No tag", "tag_friend": "Friend", "tag_danger": "Dangerous",
        "tag_cheater": "Cheater", "tag_teamer": "Teamer",
        "alert_fkdr": "⚠ {name} joined — FKDR {fkdr}", "alert_tag": "{glyph} {name} joined — {tag}",
        "tip_name": "Met {met}× · You → them: {mk} kills, {mf} finals · Them → you: {tk} kills, {tf} finals",
        "m_theme": "Theme", "theme_dark": "Dark", "theme_midnight": "Midnight", "theme_berry": "Berry",
        "theme_oled": "OLED black", "theme_glass": "Glass",
        "m_columns": "Columns", "m_click_through": "Click-through", "m_auto_hide": "Hide when Minecraft isn't focused",
        "m_alert_sound": "Sound alerts", "m_alert_fkdr": "Alert from FKDR", "m_off": "Off",
        "m_import": "Import a friend's database…", "m_progress": "My progression…",
        "m_updates": "Check for updates", "m_github": "GitHub page", "m_hotkeys": "Shortcuts: {toggle} show / hide · {click} click-through",
        "r_open": "Player card…", "r_tag": "Tag",
        "t_click_on": "Click-through on — to click the overlay: hold Ctrl over it, press {key}, or use the tray icon",
        "t_click_off": "Click-through off",
        "t_click_no_key": "Click-through on — to turn it off, use the tray icon (next to the clock)",
        "s_click": "👻 click-through · hold Ctrl over the overlay to use it",
        "tray_toggle": "Show / hide the overlay", "tray_quit": "Quit",
        "t_imported": "{n} players imported", "t_import_fail": "This file isn't an overlay database",
        "t_update": "Version {v} is available — click ⬆", "t_uptodate": "You're up to date (v{v})",
        "t_update_fail": "Couldn't check for updates",
        "c_no_stats": "No stats yet — /stat {name} in the lobby", "c_updated": "Stats from {date}",
        "c_kills": "Kills", "c_deaths": "Deaths", "c_finals": "Final kills", "c_final_deaths": "Final deaths",
        "c_games": "Games", "c_wins": "Wins", "c_beds": "Beds broken", "c_time": "Time played",
        "c_met": "Met {n}× · first seen {first} · last seen {last}", "c_never": "Never met in a game",
        "c_you_on": "You → them: {k} kills, {f} finals", "c_them_on": "Them → you: {k} kills, {f} finals",
        "c_note": "Note", "c_note_ph": "e.g. rushes mid, great bridger, teams with…",
        "c_save": "Save", "c_close": "Close",
        "t_listed": "👥 {n} players added to your /stat queue",
        "m_chatlog": "Open the folder with chat_capture.txt",
        "m_game_click": "Let clicks through while I play (hold Ctrl to use the overlay)",
        "t_in_game": "🎮 In game, your clicks go through the overlay. Hold Ctrl over it to use it.",
        "m_share": "Share my /stat results and the players I meet",
        "m_help_wanted": "Help fill the database (add wanted players to my queue)",
        "m_log": "Game log", "m_log_auto": "Automatic (follows the game you launch)",
        "m_log_now": "being written now", "m_log_age": "last written {age} ago",
        "m_log_none": "No game log found", "m_log_browse": "Choose a file…",
        "t_log_switched": "Now reading the {launcher} log",
        "t_stat_saved": "📊 Stats saved: {names}",
        "tip_log_state": "Reading: {path}\nSince launch: {lines} log lines, {chat} chat lines",
        "m_community": "Community database…", "d_community_title": "Community database",
        "d_community_text": "Address of the community trust server (e.g. http://123.45.67.89:25571).\nLeave empty to turn it off.",
        "t_community_ok": "Connected to the community database ({players} players reported)",
        "t_community_fail": "Can't reach the community database: check the address",
        "t_community_off": "Community database turned off",
        "tip_community": "Community: {level} · {n} player(s) reported · {details}",
        "reason_movement": "Movement (scaffold, fly, speed…)", "reason_combat": "Combat (reach, autoclick, killaura…)",
        "reason_other": "Other", "rs_movement": "Movement", "rs_combat": "Combat", "rs_other": "Other",
        "trust_0": "Green", "trust_1": "Yellow", "trust_2": "Orange", "trust_3": "Red",
        "r_report": "Report cheating", "r_unreport": "Remove my reports",
        "t_reported": "{name} reported for {reason}", "t_unreported": "Reports on {name} removed",
        "t_screenshot": "📸 Screenshot saved: {file}", "t_screenshot_fail": "Couldn't take a screenshot",
        "alert_trust": "🚨 {name} joined — {level} ({reason})",
        "tip_trust": "You: {level} · reported in {n} game(s): {details}", "tip_trust_none": "Never reported",
        "c_trust": "Your reports: {level} · {n} game(s) · {details}", "c_trust_none": "Your reports: none",
        "c_report": "Report:", "c_clear": "Remove my reports",
        "m_auto_screenshot": "Screenshot when a suspect kills me", "m_screens": "Open screenshots folder",
        "m_hotkeys2": "Shortcuts: {toggle} show / hide · {click} click-through · {shot} screenshot",
        "p_title": "My progression",
        "p_need": "Not enough data yet. Do /stat {name} in the lobby after each session: each result is a point on the chart.",
        "p_since": "Since {date}: +{finals} finals · +{wins} wins · +{games} games · FKDR {a} → {b} · WLR {c} → {d}",
    },
    "fr": {
        "columns": {"player": "Joueur", "trust": "Confiance", "fkdr": "FKDR", "wlr": "WLR", "kdr": "KDR", "kills": "Kills", "finals": "Finals",
                    "wins": "Wins", "games": "Games", "met": "Vu", "game": "Partie"},
        "tip_log": "Choisir le fichier latest.log", "tip_lang": "Langue", "tip_settings": "Réglages",
        "tip_compact": "Replier / déplier le tableau", "tip_minimize": "Réduire dans la barre des tâches", "tip_close": "Fermer",
        "tip_copy": "Copie la prochaine commande /stat. Colle-la dans le chat au lobby (Ctrl+V).",
        "tip_opacity": "Opacité", "tip_update": "Une nouvelle version est disponible",
        "empty": "En attente d'une partie… Les joueurs apparaîtront ici.",
        "unknown_user": "pseudo inconnu",
        "status": "{user} · {n} joueurs en base",
        "no_log": "latest.log introuvable — clique sur 📂",
        "you": "toi",
        "session": "Session ({mins} min) : {kills} kills · {finals} finals · FKDR {fkdr} · {beds} lits · {wins}/{games} wins",
        "queue_one": "{n} joueur à chercher au lobby",
        "queue_many": "{n} joueurs à chercher au lobby",
        "queue_none": "Tous les joueurs croisés sont à jour ✓",
        "copy": "Copier /stat", "copy_name": "Copier /stat {name}", "copied": "Copié ✓ (Ctrl+V dans le chat)",
        "choose_log": "Choisir latest.log", "all_files": "Tous les fichiers",
        "tag_none": "Aucun tag", "tag_friend": "Ami", "tag_danger": "Dangereux",
        "tag_cheater": "Cheateur", "tag_teamer": "Teamer",
        "alert_fkdr": "⚠ {name} a rejoint — FKDR {fkdr}", "alert_tag": "{glyph} {name} a rejoint — {tag}",
        "tip_name": "Croisé {met}× · Toi → lui : {mk} kills, {mf} finals · Lui → toi : {tk} kills, {tf} finals",
        "m_theme": "Thème", "theme_dark": "Sombre", "theme_midnight": "Minuit", "theme_berry": "Berry",
        "theme_oled": "Noir OLED", "theme_glass": "Verre",
        "m_columns": "Colonnes", "m_click_through": "Clic à travers", "m_auto_hide": "Masquer quand Minecraft n'est pas au premier plan",
        "m_alert_sound": "Alertes sonores", "m_alert_fkdr": "Alerte à partir d'un FKDR de", "m_off": "Désactivée",
        "m_import": "Importer la base d'un pote…", "m_progress": "Ma progression…",
        "m_updates": "Vérifier les mises à jour", "m_github": "Page GitHub", "m_hotkeys": "Raccourcis : {toggle} afficher / masquer · {click} clic à travers",
        "r_open": "Fiche joueur…", "r_tag": "Tag",
        "t_click_on": "Clic à travers activé — pour cliquer sur l'overlay : maintiens Ctrl dessus, appuie sur {key} ou utilise l'icône près de l'horloge",
        "t_click_off": "Clic à travers désactivé",
        "t_click_no_key": "Clic à travers activé — pour le désactiver, utilise l'icône près de l'horloge",
        "s_click": "👻 clic à travers · maintiens Ctrl sur l'overlay pour l'utiliser",
        "tray_toggle": "Afficher / masquer l'overlay", "tray_quit": "Quitter",
        "t_imported": "{n} joueurs importés", "t_import_fail": "Ce fichier n'est pas une base de l'overlay",
        "t_update": "La version {v} est disponible — clique sur ⬆", "t_uptodate": "Tu es à jour (v{v})",
        "t_update_fail": "Impossible de vérifier les mises à jour",
        "c_no_stats": "Pas encore de stats — /stat {name} au lobby", "c_updated": "Stats du {date}",
        "c_kills": "Kills", "c_deaths": "Morts", "c_finals": "Final kills", "c_final_deaths": "Final morts",
        "c_games": "Parties", "c_wins": "Victoires", "c_beds": "Lits cassés", "c_time": "Temps de jeu",
        "c_met": "Croisé {n}× · première fois le {first} · dernière fois le {last}", "c_never": "Jamais croisé en partie",
        "c_you_on": "Toi → lui : {k} kills, {f} finals", "c_them_on": "Lui → toi : {k} kills, {f} finals",
        "c_note": "Note", "c_note_ph": "ex : rush mid, bon bridger, team avec…",
        "c_save": "Enregistrer", "c_close": "Fermer",
        "t_listed": "👥 {n} joueurs ajoutés à ta file /stat",
        "m_chatlog": "Ouvrir le dossier de chat_capture.txt",
        "m_game_click": "Laisser passer les clics pendant que je joue (Ctrl pour utiliser l'overlay)",
        "t_in_game": "🎮 En jeu, tes clics passent à travers l'overlay. Maintiens Ctrl dessus pour l'utiliser.",
        "m_share": "Partager mes /stat et les joueurs que je croise",
        "m_help_wanted": "Aider à remplir la base (ajouter les joueurs recherchés à ma file)",
        "m_log": "Log du jeu", "m_log_auto": "Automatique (suit le jeu que tu lances)",
        "m_log_now": "en cours d'écriture", "m_log_age": "modifié il y a {age}",
        "m_log_none": "Aucun log de jeu trouvé", "m_log_browse": "Choisir un fichier…",
        "t_log_switched": "Lecture du log de {launcher}",
        "t_stat_saved": "📊 Stats enregistrées : {names}",
        "tip_log_state": "Fichier lu : {path}\nDepuis le lancement : {lines} lignes de log, {chat} lignes de chat",
        "m_community": "Base communautaire…", "d_community_title": "Base communautaire",
        "d_community_text": "Adresse du serveur communautaire (ex : http://123.45.67.89:25571).\nLaisse vide pour le désactiver.",
        "t_community_ok": "Connecté à la base communautaire ({players} joueurs signalés)",
        "t_community_fail": "Base communautaire injoignable : vérifie l'adresse",
        "t_community_off": "Base communautaire désactivée",
        "tip_community": "Communauté : {level} · signalé par {n} joueur(s) · {details}",
        "reason_movement": "Mouvement (scaffold, fly, speed…)", "reason_combat": "Combat (reach, autoclick, killaura…)",
        "reason_other": "Autre", "rs_movement": "Mouvement", "rs_combat": "Combat", "rs_other": "Autre",
        "trust_0": "Vert", "trust_1": "Jaune", "trust_2": "Orange", "trust_3": "Rouge",
        "r_report": "Signaler un cheat", "r_unreport": "Retirer mes signalements",
        "t_reported": "{name} signalé pour {reason}", "t_unreported": "Signalements sur {name} retirés",
        "t_screenshot": "📸 Capture enregistrée : {file}", "t_screenshot_fail": "Impossible de prendre la capture",
        "alert_trust": "🚨 {name} a rejoint — {level} ({reason})",
        "tip_trust": "Toi : {level} · signalé dans {n} partie(s) : {details}", "tip_trust_none": "Jamais signalé",
        "c_trust": "Tes signalements : {level} · {n} partie(s) · {details}", "c_trust_none": "Tes signalements : aucun",
        "c_report": "Signaler :", "c_clear": "Retirer mes signalements",
        "m_auto_screenshot": "Capture quand un suspect me tue", "m_screens": "Ouvrir le dossier des captures",
        "m_hotkeys2": "Raccourcis : {toggle} afficher / masquer · {click} clic à travers · {shot} capture",
        "p_title": "Ma progression",
        "p_need": "Pas encore assez de données. Fais /stat {name} au lobby après chaque session : chaque résultat ajoute un point au graphique.",
        "p_since": "Depuis le {date} : +{finals} finals · +{wins} wins · +{games} parties · FKDR {a} → {b} · WLR {c} → {d}",
    },
    "ru": {
        "columns": {"player": "Игрок", "trust": "Доверие", "fkdr": "FKDR", "wlr": "WLR", "kdr": "KDR", "kills": "Убийства", "finals": "Финалы",
                    "wins": "Победы", "games": "Игры", "met": "Встр.", "game": "Матч"},
        "tip_log": "Выбрать файл latest.log", "tip_lang": "Язык", "tip_settings": "Настройки",
        "tip_compact": "Скрыть / показать таблицу", "tip_minimize": "Свернуть в панель задач", "tip_close": "Закрыть",
        "tip_copy": "Копирует следующую команду /stat. Вставь её в чат в лобби (Ctrl+V).",
        "tip_opacity": "Прозрачность", "tip_update": "Доступна новая версия",
        "empty": "Ожидание игры… Здесь появятся игроки.",
        "unknown_user": "ник неизвестен",
        "status": "{user} · игроков в базе: {n}",
        "no_log": "latest.log не найден — нажми 📂",
        "you": "ты",
        "session": "Сессия ({mins} мин): убийства {kills} · финалы {finals} · FKDR {fkdr} · кровати {beds} · победы {wins}/{games}",
        "queue_one": "{n} игрок для проверки в лобби",
        "queue_few": "{n} игрока для проверки в лобби",
        "queue_many": "{n} игроков для проверки в лобби",
        "queue_none": "Все встреченные игроки актуальны ✓",
        "copy": "Копировать /stat", "copy_name": "Копировать /stat {name}", "copied": "Скопировано ✓ (Ctrl+V в чат)",
        "choose_log": "Выбрать latest.log", "all_files": "Все файлы",
        "tag_none": "Без метки", "tag_friend": "Друг", "tag_danger": "Опасный",
        "tag_cheater": "Читер", "tag_teamer": "Тимер",
        "alert_fkdr": "⚠ {name} зашёл — FKDR {fkdr}", "alert_tag": "{glyph} {name} зашёл — {tag}",
        "tip_name": "Встречен {met}× · Ты → он: убийства {mk}, финалы {mf} · Он → ты: убийства {tk}, финалы {tf}",
        "m_theme": "Тема", "theme_dark": "Тёмная", "theme_midnight": "Полночь", "theme_berry": "Ягодная",
        "theme_oled": "Чёрная OLED", "theme_glass": "Стекло",
        "m_columns": "Столбцы", "m_click_through": "Клики сквозь окно", "m_auto_hide": "Скрывать, когда Minecraft не активен",
        "m_alert_sound": "Звуковые оповещения", "m_alert_fkdr": "Оповещать от FKDR", "m_off": "Выкл.",
        "m_import": "Импортировать базу друга…", "m_progress": "Мой прогресс…",
        "m_updates": "Проверить обновления", "m_github": "Страница на GitHub", "m_hotkeys": "Клавиши: {toggle} показать / скрыть · {click} клики сквозь окно",
        "r_open": "Карточка игрока…", "r_tag": "Метка",
        "t_click_on": "Клики сквозь окно включены — чтобы нажать на оверлей: держи Ctrl над ним, нажми {key} или используй значок у часов",
        "t_click_off": "Клики сквозь окно выключены",
        "t_click_no_key": "Клики сквозь окно включены — выключить можно через значок у часов",
        "s_click": "👻 клики сквозь окно · держи Ctrl над оверлеем, чтобы им пользоваться",
        "tray_toggle": "Показать / скрыть оверлей", "tray_quit": "Выход",
        "t_imported": "Импортировано игроков: {n}", "t_import_fail": "Этот файл не является базой оверлея",
        "t_update": "Доступна версия {v} — нажми ⬆", "t_uptodate": "У тебя последняя версия (v{v})",
        "t_update_fail": "Не удалось проверить обновления",
        "c_no_stats": "Статистики пока нет — /stat {name} в лобби", "c_updated": "Статистика от {date}",
        "c_kills": "Убийства", "c_deaths": "Смерти", "c_finals": "Финальные убийства", "c_final_deaths": "Финальные смерти",
        "c_games": "Игры", "c_wins": "Победы", "c_beds": "Сломано кроватей", "c_time": "Время в игре",
        "c_met": "Встречен {n}× · впервые {first} · последний раз {last}", "c_never": "Ни разу не встречался в игре",
        "c_you_on": "Ты → он: убийства {k}, финалы {f}", "c_them_on": "Он → ты: убийства {k}, финалы {f}",
        "c_note": "Заметка", "c_note_ph": "например: рашит мид, хорошо бриджит, тимится с…",
        "c_save": "Сохранить", "c_close": "Закрыть",
        "t_listed": "👥 {n} игроков добавлено в очередь /stat",
        "m_chatlog": "Открыть папку с chat_capture.txt",
        "m_game_click": "Пропускать клики во время игры (Ctrl — чтобы пользоваться оверлеем)",
        "t_in_game": "🎮 В игре клики проходят сквозь оверлей. Держи Ctrl над ним, чтобы им пользоваться.",
        "m_share": "Делиться моими /stat и встреченными игроками",
        "m_help_wanted": "Помогать заполнять базу (добавлять нужных игроков в мою очередь)",
        "m_log": "Лог игры", "m_log_auto": "Автоматически (следит за запущенной игрой)",
        "m_log_now": "пишется сейчас", "m_log_age": "изменён {age} назад",
        "m_log_none": "Логи игры не найдены", "m_log_browse": "Выбрать файл…",
        "t_log_switched": "Читается лог {launcher}",
        "t_stat_saved": "📊 Статистика сохранена: {names}",
        "tip_log_state": "Читается: {path}\nС запуска: строк лога {lines}, строк чата {chat}",
        "m_community": "Общая база…", "d_community_title": "Общая база",
        "d_community_text": "Адрес сервера общей базы (например, http://123.45.67.89:25571).\nОставь пустым, чтобы выключить.",
        "t_community_ok": "Подключено к общей базе (игроков с жалобами: {players})",
        "t_community_fail": "Общая база недоступна: проверь адрес",
        "t_community_off": "Общая база выключена",
        "tip_community": "Сообщество: {level} · жалоб от игроков: {n} · {details}",
        "reason_movement": "Движение (scaffold, fly, speed…)", "reason_combat": "Бой (reach, автокликер, killaura…)",
        "reason_other": "Другое", "rs_movement": "Движение", "rs_combat": "Бой", "rs_other": "Другое",
        "trust_0": "Зелёный", "trust_1": "Жёлтый", "trust_2": "Оранжевый", "trust_3": "Красный",
        "r_report": "Пожаловаться на читы", "r_unreport": "Убрать мои жалобы",
        "t_reported": "Жалоба на {name}: {reason}", "t_unreported": "Жалобы на {name} убраны",
        "t_screenshot": "📸 Скриншот сохранён: {file}", "t_screenshot_fail": "Не удалось сделать скриншот",
        "alert_trust": "🚨 {name} зашёл — {level} ({reason})",
        "tip_trust": "Ты: {level} · жалобы в играх: {n} · {details}", "tip_trust_none": "Жалоб не было",
        "c_trust": "Твои жалобы: {level} · игр: {n} · {details}", "c_trust_none": "Твои жалобы: нет",
        "c_report": "Жалоба:", "c_clear": "Убрать мои жалобы",
        "m_auto_screenshot": "Скриншот, когда меня убивает подозреваемый", "m_screens": "Открыть папку скриншотов",
        "m_hotkeys2": "Клавиши: {toggle} показать / скрыть · {click} клики сквозь окно · {shot} скриншот",
        "p_title": "Мой прогресс",
        "p_need": "Пока мало данных. Делай /stat {name} в лобби после каждой сессии: каждый результат — точка на графике.",
        "p_since": "С {date}: +{finals} финалов · +{wins} побед · +{games} игр · FKDR {a} → {b} · WLR {c} → {d}",
    },
}


def system_language():
    code = QLocale.system().name()[:2].lower()
    return code if code in LANGUAGES else "en"


def plural_key(lang, n):
    if lang == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return "queue_one"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return "queue_few"
        return "queue_many"
    return "queue_one" if n == 1 else "queue_many"


def flag_icon(lang, w=21, h=14):
    """Draws the flag in code: emoji flags don't render on Windows."""
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if lang == "fr":
        for i, c in enumerate(("#0055A4", "#FFFFFF", "#EF4135")):
            p.fillRect(QRect(i * w // 3, 0, w // 3 + 1, h), QColor(c))
    elif lang == "ru":
        for i, c in enumerate(("#FFFFFF", "#0039A6", "#D52B1E")):
            p.fillRect(QRect(0, i * h // 3, w, h // 3 + 1), QColor(c))
    else:  # Union Jack, simplified
        p.fillRect(QRect(0, 0, w, h), QColor("#012169"))
        p.setPen(QPen(QColor("#FFFFFF"), 3.2))
        p.drawLine(0, 0, w, h)
        p.drawLine(0, h, w, 0)
        p.setPen(QPen(QColor("#C8102E"), 1.2))
        p.drawLine(0, 0, w, h)
        p.drawLine(0, h, w, 0)
        p.fillRect(QRect(w // 2 - 2, 0, 5, h), QColor("#FFFFFF"))
        p.fillRect(QRect(0, h // 2 - 2, w, 5), QColor("#FFFFFF"))
        p.fillRect(QRect(w // 2 - 1, 0, 3, h), QColor("#C8102E"))
        p.fillRect(QRect(0, h // 2 - 1, w, 3), QColor("#C8102E"))
    p.setPen(QPen(QColor(0, 0, 0, 60), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRect(0, 0, w - 1, h - 1)
    p.end()
    return QIcon(pm)


# 16×16 pixel-art cherry (L/l leaf, S stem, R berry, D berry shade, H highlight)
CHERRY_GRID = [
    "................", "..........lLL...", ".........lLLLL..", "........S.lLL...",
    ".......S.S......", "......S...S.....", ".....S.....S....", "....S.......SS..",
    "...S.......RRRR.", "..RRRR....RHRRRR", ".RHRRRR...RHRRRD", ".RHRRRD...RRRRRD",
    ".RRRRRD...RRRRDD", ".RRRRDD....DDDD.", "..DDDD..........", "................",
]
ICON_COLORS = {"L": "#ffffff", "l": "#ffffff", "S": "#ffffff", "R": "#ffffff", "D": "#ffe3ec", "H": "#ffc2d6"}


def icon_pixmap(size):
    """The app icon: a white pixel cherry on a berry-pink rounded square."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#c2185b"))
    radius = size * 0.22
    p.drawRoundedRect(0, 0, size, size, radius, radius)
    p.setRenderHint(QPainter.Antialiasing, False)
    cell = size / 18                     # 16 cells + a 1-cell margin each side
    for y, row in enumerate(CHERRY_GRID):
        for x, ch in enumerate(row):
            if ch in ICON_COLORS:
                p.fillRect(QRect(round((x + 1) * cell), round((y + 0.9) * cell),
                                 max(1, round((x + 2) * cell) - round((x + 1) * cell)),
                                 max(1, round((y + 1.9) * cell) - round((y + 0.9) * cell))),
                           QColor(ICON_COLORS[ch]))
    p.end()
    return pm


def app_icon():
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(icon_pixmap(size))
    return icon


def color_icon(hex_color, size=10):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(hex_color))
    p.setPen(QPen(QColor(0, 0, 0, 90), 1))
    p.drawRoundedRect(0, 0, size - 1, size - 1, 2, 2)
    p.end()
    return QIcon(pm)


def fmt(v, digits=2):
    if v is None:
        return "?"
    return f"{v:.{digits}f}"


def fmt_int(v, sep=","):
    return "?" if v is None else f"{v:,}".replace(",", sep)


def fmt_duration(sec):
    if sec is None:
        return "?"
    d, rem = divmod(int(sec), 86400)
    return f"{d} d {rem // 3600} h" if d else f"{rem // 3600} h {rem % 3600 // 60} min"


def fmt_age(minutes):
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h"
    return f"{minutes // 1440} d"


def fmt_date(ts):
    return time.strftime("%d/%m/%Y", time.localtime(ts)) if ts else "?"


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


# --------------------------------------------------------------------------
# Themes
# --------------------------------------------------------------------------
THEMES = {
    "dark": dict(bg="rgba(14, 15, 20, 225)", solid="#16171d", border="rgba(255,255,255,30)", text="#e8eaed",
                 muted="#9aa0a6", accent="#c2185b", accent_hover="#d81b60", button="rgba(255,255,255,18)",
                 button_hover="rgba(255,255,255,38)", line="rgba(255,255,255,12)"),
    "midnight": dict(bg="rgba(10, 18, 38, 230)", solid="#0e1830", border="rgba(120,160,255,45)", text="#e3ebff",
                     muted="#8fa3c8", accent="#3b6fe0", accent_hover="#4f80f0", button="rgba(120,160,255,22)",
                     button_hover="rgba(120,160,255,45)", line="rgba(120,160,255,18)"),
    "berry": dict(bg="rgba(32, 10, 24, 230)", solid="#2a0d1f", border="rgba(255,120,180,45)", text="#fde7f1",
                  muted="#c99ab1", accent="#e91e63", accent_hover="#f0417b", button="rgba(255,120,180,22)",
                  button_hover="rgba(255,120,180,45)", line="rgba(255,120,180,18)"),
    "oled": dict(bg="rgba(0, 0, 0, 240)", solid="#000000", border="rgba(255,255,255,22)", text="#f1f3f4",
                 muted="#80868b", accent="#3c4043", accent_hover="#5f6368", button="rgba(255,255,255,14)",
                 button_hover="rgba(255,255,255,30)", line="rgba(255,255,255,10)"),
    "glass": dict(bg="rgba(24, 26, 32, 140)", solid="#1b1d23", border="rgba(255,255,255,55)", text="#ffffff",
                  muted="#c4c7cc", accent="rgba(194,24,91,200)", accent_hover="rgba(216,27,96,230)",
                  button="rgba(255,255,255,26)", button_hover="rgba(255,255,255,50)", line="rgba(255,255,255,20)"),
}

STYLE = string.Template("""
#card { background: $bg; border: 1px solid $border; border-radius: 12px; }
QDialog { background: $solid; }
QLabel { color: $text; }
#title { font-weight: 700; font-size: 13px; letter-spacing: 0.5px; }
#muted { color: $muted; font-size: 11px; }
#big { font-size: 18px; font-weight: 700; }
#toast { background: $button; border-radius: 6px; padding: 4px 8px; font-weight: 600; }
QPushButton { background: $button; color: $text; border: none; border-radius: 6px; padding: 4px 9px; font-size: 11px; }
QPushButton:hover { background: $button_hover; }
QPushButton:checked { background: $accent; }
QPushButton#icon { padding: 2px 7px; font-size: 13px; }
QPushButton#accent { background: $accent; font-weight: 600; }
QPushButton#accent:hover { background: $accent_hover; }
QPushButton:disabled { color: #5f6368; background: rgba(255,255,255,8); }
QTableWidget { background: transparent; color: $text; border: none; gridline-color: transparent; font-size: 12px; }
QTableWidget::item { padding: 2px 6px; border-bottom: 1px solid $line; }
QHeaderView { background: transparent; border: none; }
QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; color: $muted; border: none; border-bottom: 1px solid $border; padding: 4px 6px; font-size: 11px; font-weight: 600; }
QSlider::groove:horizontal { height: 4px; background: $border; border-radius: 2px; }
QSlider::handle:horizontal { width: 10px; margin: -4px 0; border-radius: 5px; background: $text; }
QPlainTextEdit { background: $button; color: $text; border: 1px solid $border; border-radius: 6px; padding: 4px; }
QMenu { background: $solid; color: $text; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 5px 16px 5px 10px; border-radius: 5px; }
QMenu::item:selected { background: $button_hover; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $line; margin: 4px 6px; }
QToolTip { background: $solid; color: $text; border: 1px solid $border; padding: 4px; }
""")


def style_for(theme):
    return STYLE.substitute(THEMES.get(theme, THEMES["dark"]))


# --------------------------------------------------------------------------
# Global hotkeys (Windows)
# --------------------------------------------------------------------------
VK_NAMES = {"insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
            "pause": 0x13, "scrolllock": 0x91, "space": 0x20, "tab": 0x09}


def parse_hotkey(combo):
    """'Ctrl+Shift+O' -> (modifiers, virtual key)"""
    mods, vk = 0, None
    for part in (combo or "").replace(" ", "").split("+"):
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= 0x2
        elif low == "alt":
            mods |= 0x1
        elif low == "shift":
            mods |= 0x4
        elif low == "win":
            mods |= 0x8
        elif re.fullmatch(r"f([1-9]|1\d|2[0-4])", low):
            vk = 0x6F + int(low[1:])
        elif re.fullmatch(r"numpad\d", low):
            vk = 0x60 + int(low[-1])
        elif low in VK_NAMES:
            vk = VK_NAMES[low]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
    return mods, vk


class WinHotkeys(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312

    def __init__(self):
        super().__init__()
        self.callbacks = {}
        self.next_id = 0xB0

    def register(self, combo, callback):
        if not IS_WINDOWS:
            return False
        mods, vk = parse_hotkey(combo)
        if vk is None:
            return False
        hid = self.next_id
        self.next_id += 1
        if ctypes.windll.user32.RegisterHotKey(None, hid, mods | 0x4000, vk):   # 0x4000 = no repeat
            self.callbacks[hid] = callback
            return True
        print(f"Could not register the {combo} shortcut (already used by another app?)")
        return False

    def unregister_all(self):
        if IS_WINDOWS:
            for hid in self.callbacks:
                ctypes.windll.user32.UnregisterHotKey(None, hid)
        self.callbacks.clear()

    def nativeEventFilter(self, event_type, message):
        try:
            et = bytes(event_type.data()) if hasattr(event_type, "data") else bytes(event_type)
            if et.startswith(b"windows"):
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == self.WM_HOTKEY and msg.wParam in self.callbacks:
                    QTimer.singleShot(0, self.callbacks[msg.wParam])
                    return True, 0
        except Exception:
            pass
        return False, 0


def foreground_window(keywords):
    """-> "self" (one of our windows), "game" (Minecraft) or "other". Always "self" off Windows."""
    if not IS_WINDOWS:
        return "self"
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "other"
    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return "self"
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value.lower()
    return "game" if any(k.lower() in title for k in keywords) else "other"


def foreground_is_game(keywords):
    """True if the active window is Minecraft (or one of our own windows)."""
    return foreground_window(keywords) in ("self", "game")


def play_alert():
    try:
        if IS_WINDOWS:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        else:
            QApplication.beep()
    except Exception:
        pass


# --------------------------------------------------------------------------
# Update check
# --------------------------------------------------------------------------
class UpdateChecker:
    def __init__(self):
        self.state = None        # None, "checking", "done", "failed"
        self.latest = None
        self.url = f"https://github.com/{GITHUB_REPO}/releases/latest"

    def start(self):
        if self.state == "checking":
            return
        self.state = "checking"
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            req = urllib.request.Request(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                                         headers={"User-Agent": "MineBerryOverlay", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = json.load(r)
            self.latest = (data.get("tag_name") or "").lstrip("vV")
            self.url = data.get("html_url") or self.url
            self.state = "done"
        except Exception:
            self.state = "failed"

    def newer(self):
        return self.state == "done" and self.latest and version_tuple(self.latest) > version_tuple(__version__)


def merge_shared_stats(db, pl):
    """Shared stats newer than yours go into your own database. -> True if saved"""
    sh = pl.get("shared")
    if not sh or not isinstance(sh.get("stats"), dict):
        return False
    mine = db.get(pl["name"]) or {}
    if (mine.get("updated") or 0) >= (sh.get("updated") or 0):
        return False
    db.save_stats(sh.get("display") or pl["name"], {k: int(sh["stats"].get(k) or 0) for k in STAT_KEYS},
                  sh.get("ranks") or {}, ts=sh["updated"])
    return True


class CommunityClient:
    """Fetches trust levels from the community server in a background thread."""

    def __init__(self):
        self.url = ""
        self.cache = {}          # name (lower) -> (fetched at, data)
        self.busy = False
        self.results = None      # list of player dicts, picked up by the UI thread
        self.error = False
        self.last_try = 0.0
        self.pushing = False
        self.last_push = 0.0
        self.wanted_result = None
        self.last_wanted = 0.0

    def set_url(self, url):
        self.url = (url or "").strip().rstrip("/")
        self.cache.clear()
        self.error = False

    def wanted(self, names, refresh):
        now = time.time()
        return [n for n in names if now - self.cache.get(n.lower(), (0, None))[0] > refresh][:32]

    def fetch(self, names):
        if not self.url or self.busy or not names:
            return
        self.busy = True
        self.last_try = time.time()
        threading.Thread(target=self._run, args=(list(names),), daemon=True).start()

    def _run(self, names):
        try:
            q = urllib.request.quote(",".join(names), safe=",")
            req = urllib.request.Request(f"{self.url}/api/trust?names={q}", headers={"User-Agent": "MineBerryOverlay"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                players = json.load(resp).get("players", [])
            now = time.time()
            for pl in players:
                self.cache[pl["name"].lower()] = (now, pl)
            self.results = players
            self.error = False
        except Exception:
            self.error = True
        finally:
            self.busy = False

    def _request(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(f"{self.url}{path}", data=data, headers={
            "User-Agent": "MineBerryOverlay", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.load(resp)

    def push(self, client, stats, seen):
        """Sends /stat results and players met in games (background thread)."""
        if not self.url or self.pushing or not (stats or seen):
            return
        self.pushing = True
        self.last_push = time.time()

        def run():
            try:
                for i in range(0, len(stats), 20):
                    self._request("/api/stats", {"client": client, "players": stats[i:i + 20]})
                seen_list = sorted(seen)
                for i in range(0, len(seen_list), 50):
                    self._request("/api/seen", {"client": client, "names": seen_list[i:i + 50]})
            except Exception:
                self.error = True
            finally:
                self.pushing = False
        threading.Thread(target=run, daemon=True).start()

    def fetch_wanted(self):
        if not self.url:
            return
        self.last_wanted = time.time()

        def run():
            try:
                self.wanted_result = self._request("/api/wanted?limit=20").get("names", [])
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def ping(self):
        """Blocking check used when the address is changed. -> service info or None"""
        try:
            req = urllib.request.Request(f"{self.url}/", headers={"User-Agent": "MineBerryOverlay"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                info = json.load(resp)
            return info if info.get("service") else None
        except Exception:
            return None


# --------------------------------------------------------------------------
# Dialogs
# --------------------------------------------------------------------------
class PlayerCard(QDialog):
    def __init__(self, overlay, name):
        super().__init__(overlay)
        self.ov, self.name = overlay, name
        t = overlay.t
        db = overlay.tracker.db
        st = db.get(name) or {"display": name}
        self.setWindowTitle(name)
        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(style_for(overlay.cfg.get("theme")))
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        fkdr, wlr, kdr = player_ratios(st)
        head = QHBoxLayout()
        title = QLabel(st.get("display") or name, objectName="big")
        title.setStyleSheet(f"color: {overlay.fkdr_color(fkdr) if fkdr is not None else ''};")
        head.addWidget(title)
        head.addStretch(1)
        ratios = QLabel(f"FKDR <b>{fmt(fkdr)}</b> · WLR <b>{fmt(wlr)}</b> · KDR <b>{fmt(kdr)}</b>")
        head.addWidget(ratios)
        lay.addLayout(head)

        # Tags (exclusive buttons)
        tags = QHBoxLayout()
        self.tag_buttons = {}
        for key in [None, *TAGS]:
            glyph = TAGS[key][0] + " " if key else ""
            b = QPushButton(glyph + t(f"tag_{key or 'none'}"))
            b.setCheckable(True)
            b.setChecked(st.get("tag") == key)
            b.clicked.connect(lambda _=False, k=key: self.pick_tag(k))
            self.tag_buttons[key] = b
            tags.addWidget(b)
        lay.addLayout(tags)

        # Stats
        sep = overlay.num_sep()
        if st.get("updated"):
            lay.addWidget(QLabel(t("c_updated", date=fmt_date(st["updated"])), objectName="muted"))
            grid = QGridLayout()
            grid.setHorizontalSpacing(14)
            ranks = json.loads(st.get("ranks") or "{}")
            labels = [("kills", "c_kills"), ("deaths", "c_deaths"), ("finals", "c_finals"),
                      ("final_deaths", "c_final_deaths"), ("games", "c_games"), ("wins", "c_wins"),
                      ("beds", "c_beds"), ("time_sec", "c_time")]
            for i, (key, label) in enumerate(labels):
                r, c = divmod(i, 2)
                val = fmt_duration(st.get(key)) if key == "time_sec" else fmt_int(st.get(key), sep)
                rank = f'  <span style="color:#9aa0a6">#{fmt_int(ranks[key], sep)}</span>' if key in ranks else ""
                grid.addWidget(QLabel(t(label), objectName="muted"), r, c * 2)
                grid.addWidget(QLabel(f"<b>{val}</b>{rank}"), r, c * 2 + 1)
            lay.addLayout(grid)
        else:
            lay.addWidget(QLabel(t("c_no_stats", name=name), objectName="muted"))

        # Encounters
        if st.get("seen_count"):
            lay.addWidget(QLabel(t("c_met", n=st["seen_count"], first=fmt_date(st.get("first_seen")),
                                   last=fmt_date(st.get("last_seen")))))
            lay.addWidget(QLabel(t("c_you_on", k=st.get("my_kills") or 0, f=st.get("my_finals") or 0)
                                 + "   ·   " + t("c_them_on", k=st.get("their_kills") or 0, f=st.get("their_finals") or 0),
                                 objectName="muted"))
        else:
            lay.addWidget(QLabel(t("c_never"), objectName="muted"))

        # Trust + reports
        self.trust_lbl = QLabel("")
        lay.addWidget(self.trust_lbl)
        rep = QHBoxLayout()
        rep.addWidget(QLabel(t("c_report"), objectName="muted"))
        for reason, glyph in REPORT_REASONS.items():
            b = QPushButton(f'{glyph} {t("rs_" + reason)}')
            b.setToolTip(t("reason_" + reason))
            b.clicked.connect(lambda _=False, rs=reason: self.report(rs))
            rep.addWidget(b)
        b_clear = QPushButton(t("c_clear"))
        b_clear.clicked.connect(self.clear_reports)
        rep.addWidget(b_clear)
        rep.addStretch(1)
        lay.addLayout(rep)
        self.update_trust()

        # Note
        lay.addWidget(QLabel(t("c_note"), objectName="muted"))
        self.note = QPlainTextEdit(st.get("note") or "")
        self.note.setPlaceholderText(t("c_note_ph"))
        self.note.setFixedHeight(70)
        lay.addWidget(self.note)

        btns = QHBoxLayout()
        b_copy = QPushButton(t("copy_name", name=name))
        b_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(f"/stat {name}"))
        btns.addWidget(b_copy)
        btns.addStretch(1)
        b_save = QPushButton(t("c_save"), objectName="accent")
        b_save.clicked.connect(self.save)
        b_close = QPushButton(t("c_close"))
        b_close.clicked.connect(self.reject)
        btns.addWidget(b_close)
        btns.addWidget(b_save)
        lay.addLayout(btns)
        self.tag = st.get("tag")

    def update_trust(self):
        level, _, reasons, n = self.ov.tracker.db.trust(self.name, self.ov.tracker.expire_days())
        combined, _, _, com = self.ov.tracker.combined_trust(self.name)
        self.trust_lbl.setStyleSheet(f"color: {TRUST_COLORS[combined]}; font-weight: 600;")
        lines = [self.ov.t("c_trust", level=self.ov.t(f"trust_{level}"), n=n,
                           details=self.ov.reason_details(reasons)) if n else self.ov.t("c_trust_none")]
        if self.ov.community_line(com):
            lines.append(self.ov.community_line(com))
        self.trust_lbl.setText("\n".join(lines))

    def report(self, reason):
        self.ov.report(self.name, reason)
        self.update_trust()

    def clear_reports(self):
        self.ov.unreport(self.name)
        self.update_trust()

    def pick_tag(self, key):
        self.tag = key
        for k, b in self.tag_buttons.items():
            b.setChecked(k == key)

    def save(self):
        db = self.ov.tracker.db
        db.set_tag(self.name, self.tag)
        db.set_note(self.name, self.note.toPlainText())
        self.ov.refresh()
        self.accept()


class ProgressChart(QWidget):
    def __init__(self, points, parent=None):
        super().__init__(parent)
        self.points = points          # [(ts, fkdr, wlr)]
        self.setMinimumSize(460, 220)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m_l, m_r, m_t, m_b = 40, 14, 14, 26
        w, h = self.width() - m_l - m_r, self.height() - m_t - m_b
        vals = [v for _, a, b in self.points for v in (a, b) if v is not None]
        top = max(vals + [1.0]) * 1.15
        grid_pen = QPen(QColor(255, 255, 255, 25), 1)
        p.setFont(QFont("Segoe UI", 8))
        for i in range(5):                                   # horizontal grid + labels
            y = m_t + h - h * i / 4
            p.setPen(grid_pen)
            p.drawLine(m_l, int(y), m_l + w, int(y))
            p.setPen(QColor("#9aa0a6"))
            p.drawText(QRect(0, int(y) - 8, m_l - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{top * i / 4:.1f}")
        n = len(self.points)

        def xy(i, v):
            x = m_l + (w * i / (n - 1) if n > 1 else w / 2)
            return QPointF(x, m_t + h - h * v / top)

        for idx, color in ((1, "#c2185b"), (2, "#8ab4f8")):   # FKDR, WLR
            path = QPainterPath()
            pts = [(i, pt[idx]) for i, pt in enumerate(self.points) if pt[idx] is not None]
            for j, (i, v) in enumerate(pts):
                path.moveTo(xy(i, v)) if j == 0 else path.lineTo(xy(i, v))
            p.setPen(QPen(QColor(color), 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.setBrush(QColor(color))
            for i, v in pts:
                p.drawEllipse(xy(i, v), 3, 3)
        p.setPen(QColor("#9aa0a6"))                           # dates
        for i in sorted({0, n - 1, n // 2}):
            x = xy(i, 0).x()
            p.drawText(QRect(int(x) - 40, m_t + h + 6, 80, 16), Qt.AlignCenter, fmt_date(self.points[i][0])[:5])
        p.setPen(QColor("#c2185b"))                           # legend
        p.drawText(m_l + 8, m_t + 12, "● FKDR")
        p.setPen(QColor("#8ab4f8"))
        p.drawText(m_l + 70, m_t + 12, "● WLR")
        p.end()


class ProgressDialog(QDialog):
    def __init__(self, overlay):
        super().__init__(overlay)
        t = overlay.t
        me = overlay.tracker.username
        self.setWindowTitle(t("p_title"))
        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(style_for(overlay.cfg.get("theme")))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(t("p_title"), objectName="big"))
        hist = overlay.tracker.db.history(me) if me else []
        if len(hist) < 2:
            msg = QLabel(t("p_need", name=me or "<pseudo>"), objectName="muted")
            msg.setWordWrap(True)
            msg.setMinimumWidth(380)
            lay.addWidget(msg)
        else:
            points = [(r["ts"], ratio(r["finals"], r["final_deaths"]),
                       ratio(r["wins"], (r["games"] or 0) - (r["wins"] or 0))) for r in hist]
            lay.addWidget(ProgressChart(points))
            a, b = hist[0], hist[-1]
            lay.addWidget(QLabel(t("p_since", date=fmt_date(a["ts"]),
                                   finals=(b["finals"] or 0) - (a["finals"] or 0),
                                   wins=(b["wins"] or 0) - (a["wins"] or 0),
                                   games=(b["games"] or 0) - (a["games"] or 0),
                                   a=fmt(points[0][1]), b=fmt(points[-1][1]),
                                   c=fmt(points[0][2]), d=fmt(points[-1][2])), objectName="muted"))
        close = QPushButton(t("c_close"))
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)


# --------------------------------------------------------------------------
# Overlay window
# --------------------------------------------------------------------------
class Overlay(QWidget):
    def __init__(self, cfg, tracker, tailer):
        super().__init__()
        self.cfg, self.tracker, self.tailer = cfg, tracker, tailer
        self.drag_pos = None
        self.compact = False
        self.queue = []
        self.row_names = []
        self.user_hidden = False
        self.auto_hidden = False
        self.click_through = False
        self.updates = UpdateChecker()
        self.manual_update_check = False
        self.lang = cfg.get("language") if cfg.get("language") in LANGUAGES else system_language()
        self.hotkeys = WinHotkeys()
        if not cfg.get("client_id"):
            cfg["client_id"] = uuid.uuid4().hex
            save_config(cfg)
        self.community = CommunityClient()
        self.community.set_url(cfg.get("community_api"))
        self.share_outbox = set()

        self.setWindowTitle("MineBerry Overlay")
        # A normal top-level window (not Qt.Tool): it gets a taskbar button and can be minimized.
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)   # showing the overlay never takes focus from the game
        self.setFont(QFont("Segoe UI", 9))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(objectName="card")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)

        # Header (also the handle to drag the window)
        head = QHBoxLayout()
        self.dot = QLabel("●")
        title = QLabel("MINEBERRY · BEDWARS", objectName="title")
        self.status = QLabel("", objectName="muted")
        head.addWidget(self.dot)
        head.addWidget(title)
        head.addSpacing(6)
        head.addWidget(self.status, 1)

        self.b_update = QPushButton("⬆", objectName="accent")
        self.b_update.setVisible(False)
        self.b_update.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.updates.url)))
        self.b_lang = QPushButton(objectName="icon")
        self.lang_menu = QMenu(self)
        for code, label in LANGUAGES.items():
            act = self.lang_menu.addAction(flag_icon(code), label)
            act.triggered.connect(lambda _=False, c=code: self.set_language(c))
        self.b_lang.clicked.connect(lambda: self.lang_menu.exec(self.b_lang.mapToGlobal(self.b_lang.rect().bottomLeft())))
        self.b_settings = QPushButton("⚙", objectName="icon")
        self.settings_menu = QMenu(self)
        self.settings_menu.aboutToShow.connect(self.build_settings_menu)
        self.b_settings.clicked.connect(
            lambda: self.settings_menu.exec(self.b_settings.mapToGlobal(self.b_settings.rect().bottomLeft())))
        self.b_log = QPushButton("📂", objectName="icon")
        self.b_log.clicked.connect(self.choose_log)
        self.b_compact = QPushButton("▴", objectName="icon")
        self.b_compact.clicked.connect(self.toggle_compact)
        self.b_minimize = QPushButton("–", objectName="icon")
        self.b_minimize.clicked.connect(self.showMinimized)
        self.b_close = QPushButton("✕", objectName="icon")
        self.b_close.clicked.connect(self.close)
        for b in (self.b_update, self.b_lang, self.b_settings, self.b_log, self.b_compact, self.b_minimize, self.b_close):
            head.addWidget(b)
        lay.addLayout(head)

        self.toast = QLabel("", objectName="toast")
        self.toast.setVisible(False)
        self.toast.setWordWrap(True)
        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(lambda: (self.toast.setVisible(False), setattr(self, "_toast_color", None)))
        lay.addWidget(self.toast)

        # Table
        self.table = QTableWidget(0, len(COLUMN_KEYS))
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setMouseTracking(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setMinimumSectionSize(36)
        for i in range(1, len(COLUMN_KEYS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setContextMenuPolicy(Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(lambda pos: self.columns_menu().exec(hh.mapToGlobal(pos)))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.row_menu)
        self.table.cellDoubleClicked.connect(lambda row, _c: self.open_card(row))
        lay.addWidget(self.table, 1)

        self.empty = QLabel("", objectName="muted")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty)

        # Footer: session + /stat queue + opacity
        self.footer = QWidget()
        fl = QVBoxLayout(self.footer)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(4)
        self.session_lbl = QLabel("", objectName="muted")
        fl.addWidget(self.session_lbl)
        row = QHBoxLayout()
        self.queue_lbl = QLabel("", objectName="muted")
        row.addWidget(self.queue_lbl, 1)
        self.b_copy = QPushButton("", objectName="accent")
        self.b_copy.clicked.connect(self.copy_next)
        row.addWidget(self.b_copy)
        row.addSpacing(8)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(30, 100)
        self.slider.setFixedWidth(70)
        self.slider.setValue(int(cfg.get("opacity", 0.92) * 100))
        self.slider.valueChanged.connect(lambda v: self.setWindowOpacity(v / 100))
        row.addWidget(self.slider)
        row.addWidget(QSizeGrip(self), 0, Qt.AlignBottom | Qt.AlignRight)
        fl.addLayout(row)
        lay.addWidget(self.footer)

        w = cfg.get("window", {})
        self.setGeometry(w.get("x", 40), w.get("y", 40), w.get("w", 740), w.get("h", 390))
        self.setWindowOpacity(cfg.get("opacity", 0.92))

        self.peeking = False
        self.in_game = False
        self.setup_tray()
        self.apply_theme()
        self.apply_columns()
        self.setup_hotkeys()
        self.peek_timer = QTimer(self)
        self.peek_timer.timeout.connect(self.check_peek)
        self.peek_timer.start(80)
        if cfg.get("check_updates", True):
            self.updates.start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        self.scan_username()
        self.apply_language()

    # -- language / theme / columns ---------------------------------------------
    def t(self, key, **kw):
        text = TEXTS[self.lang].get(key, TEXTS["en"].get(key, key))
        return text.format(**kw) if kw and isinstance(text, str) else text

    def num_sep(self):
        return "," if self.lang == "en" else " "

    def set_language(self, code):
        self.lang = code
        self.cfg["language"] = code
        save_config(self.cfg)
        self.apply_language()

    def apply_language(self):
        self.retranslate_tray()
        self.b_lang.setIcon(flag_icon(self.lang))
        self.b_lang.setToolTip(f'{self.t("tip_lang")} · {LANGUAGES[self.lang]}')
        self.b_settings.setToolTip(self.t("tip_settings"))
        self.b_update.setToolTip(self.t("tip_update"))
        self.b_log.setToolTip(self.t("tip_log"))
        self.b_compact.setToolTip(self.t("tip_compact"))
        self.b_minimize.setToolTip(self.t("tip_minimize"))
        self.b_close.setToolTip(self.t("tip_close"))
        self.b_copy.setToolTip(self.t("tip_copy"))
        self.slider.setToolTip(self.t("tip_opacity"))
        cols = self.t("columns")
        self.table.setHorizontalHeaderLabels([cols[k] for k in COLUMN_KEYS])
        self.empty.setText(self.t("empty"))
        self.refresh()

    def set_theme(self, theme):
        self.cfg["theme"] = theme
        save_config(self.cfg)
        self.apply_theme()

    def apply_theme(self):
        css = style_for(self.cfg.get("theme"))
        self.setStyleSheet(css)
        self.lang_menu.setStyleSheet(css)
        self.settings_menu.setStyleSheet(css)

    def toggle_column(self, key):
        hidden = set(self.cfg.get("hidden_columns") or [])
        hidden ^= {key}
        self.cfg["hidden_columns"] = [k for k in COLUMN_KEYS if k in hidden]
        save_config(self.cfg)
        self.apply_columns()

    def apply_columns(self):
        hidden = set(self.cfg.get("hidden_columns") or [])
        for i, key in enumerate(COLUMN_KEYS):
            self.table.setColumnHidden(i, key in hidden and key != "player")

    def columns_menu(self, parent=None):
        menu = QMenu(self.t("m_columns"), parent or self)
        menu.setStyleSheet(style_for(self.cfg.get("theme")))
        hidden = set(self.cfg.get("hidden_columns") or [])
        cols = self.t("columns")
        for key in COLUMN_KEYS[1:]:
            act = menu.addAction(cols[key])
            act.setCheckable(True)
            act.setChecked(key not in hidden)
            act.triggered.connect(lambda _=False, k=key: self.toggle_column(k))
        return menu

    # -- settings menu --------------------------------------------------------
    def build_settings_menu(self):
        m = self.settings_menu
        m.clear()
        themes = m.addMenu(self.t("m_theme"))
        for key in THEME_KEYS:
            act = themes.addAction(color_icon(THEMES[key]["accent"] if "rgba" not in THEMES[key]["accent"] else "#c2185b"),
                                   self.t(f"theme_{key}"))
            act.setCheckable(True)
            act.setChecked(self.cfg.get("theme") == key)
            act.triggered.connect(lambda _=False, k=key: self.set_theme(k))
        m.addMenu(self.columns_menu(m))
        m.addSeparator()

        if IS_WINDOWS:
            act = m.addAction(self.t("m_game_click"))
            act.setCheckable(True)
            act.setChecked(bool(self.cfg.get("game_click_through", True)))
            act.triggered.connect(lambda: self.set_cfg("game_click_through", not self.cfg.get("game_click_through", True)))
        act = m.addAction(self.t("m_click_through"))
        act.setCheckable(True)
        act.setChecked(self.click_through)
        act.triggered.connect(lambda: self.set_click_through(not self.click_through))
        if IS_WINDOWS:
            act = m.addAction(self.t("m_auto_hide"))
            act.setCheckable(True)
            act.setChecked(bool(self.cfg.get("auto_hide")))
            act.triggered.connect(self.toggle_auto_hide)
        act = m.addAction(self.t("m_alert_sound"))
        act.setCheckable(True)
        act.setChecked(bool(self.cfg.get("alert_sound", True)))
        act.triggered.connect(lambda: self.set_cfg("alert_sound", not self.cfg.get("alert_sound", True)))
        act = m.addAction(self.t("m_auto_screenshot"))
        act.setCheckable(True)
        act.setChecked(bool(self.cfg.get("auto_screenshot", True)))
        act.triggered.connect(lambda: self.set_cfg("auto_screenshot", not self.cfg.get("auto_screenshot", True)))
        alert = m.addMenu(self.t("m_alert_fkdr"))
        for v in (0, 1, 2, 3, 4, 6, 8):
            act = alert.addAction(self.t("m_off") if v == 0 else f"≥ {v}")
            act.setCheckable(True)
            act.setChecked(float(self.cfg.get("alert_fkdr") or 0) == v)
            act.triggered.connect(lambda _=False, val=v: self.set_cfg("alert_fkdr", float(val)))
        m.addSeparator()
        m.addAction(self.t("m_progress")).triggered.connect(lambda: ProgressDialog(self).exec())
        m.addAction(self.t("m_import")).triggered.connect(self.import_db)
        m.addAction(self.t("m_screens")).triggered.connect(self.open_screenshots)
        m.addAction(self.t("m_chatlog")).triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(CAPTURE_PATH.parent))))
        m.addMenu(self.log_menu(m))
        state = ("✓ " if self.community.url and not self.community.error else
                 "⚠ " if self.community.url else "")
        m.addAction(state + self.t("m_community")).triggered.connect(self.set_community)
        if self.community.url:
            for key, label in (("community_share", "m_share"), ("help_wanted", "m_help_wanted")):
                act = m.addAction(self.t(label))
                act.setCheckable(True)
                act.setChecked(bool(self.cfg.get(key, True)))
                act.triggered.connect(lambda _=False, k=key: self.set_cfg(k, not self.cfg.get(k, True)))
        m.addSeparator()
        m.addAction(self.t("m_updates")).triggered.connect(self.check_updates_now)
        m.addAction(f'{self.t("m_github")} · v{__version__}').triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{GITHUB_REPO}")))
        if IS_WINDOWS and self.hotkeys.callbacks:
            hk = self.cfg.get("hotkeys") or {}
            info = m.addAction(self.t("m_hotkeys2", toggle=hk.get("toggle", "?"), click=hk.get("click_through", "?"),
                                      shot=hk.get("screenshot", "?")))
            info.setEnabled(False)

    def open_screenshots(self):
        SCREENSHOT_DIR.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SCREENSHOT_DIR)))

    def set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)
        self.refresh()

    # -- visibility, click-through, hotkeys ---------------------------------------
    def setup_hotkeys(self):
        if not IS_WINDOWS:
            return
        QApplication.instance().installNativeEventFilter(self.hotkeys)
        hk = self.cfg.get("hotkeys") or {}
        self.hotkeys.register(hk.get("toggle"), self.toggle_visible)
        self.hotkeys.register(hk.get("click_through"), lambda: self.set_click_through(not self.click_through))
        self.hotkeys.register(hk.get("screenshot"), self.manual_screenshot)

    def toggle_visible(self):
        if self.isMinimized() or (self.user_hidden is False and not self.isVisible() and not self.auto_hidden):
            self.user_hidden = False
            self.showNormal()
            self.raise_()
            return
        if self.isMinimized():
            self.user_hidden = False
            self.showNormal()
            self.raise_()
            return
        self.user_hidden = not self.user_hidden
        self.update_visibility()

    def toggle_auto_hide(self):
        self.cfg["auto_hide"] = not self.cfg.get("auto_hide")
        save_config(self.cfg)
        if not self.cfg["auto_hide"]:
            self.auto_hidden = False
            self.update_visibility()

    def update_visibility(self):
        want = not self.user_hidden and not self.auto_hidden
        if want != self.isVisible():
            self.setVisible(want)

    def set_click_through(self, on):
        self.click_through = on
        self.peeking = False
        self.update_input()
        if not self.user_hidden and not self.auto_hidden:
            self.show()
        key = (self.cfg.get("hotkeys") or {}).get("click_through")
        if on:
            self.show_toast(self.t("t_click_on", key=key) if self.hotkeys.callbacks else self.t("t_click_no_key"))
        else:
            self.show_toast(self.t("t_click_off"))
        if getattr(self, "tray_click", None):
            self.tray_click.setChecked(on)
        self.refresh_status()

    def update_input(self):
        """Clicks go through the overlay when click-through is on, or while you play
        (Minecraft is the active window) — unless you hold Ctrl over it."""
        want = (self.click_through or self.in_game) and not self.peeking
        if want != getattr(self, "_input_transparent", False):
            self._input_transparent = want
            self.set_input_transparent(want)

    def set_input_transparent(self, on):
        """Lets mouse clicks go through the overlay (or not)."""
        if IS_WINDOWS:
            try:   # WS_EX_TRANSPARENT: instant, no window re-creation, no flicker
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                ex = user32.GetWindowLongW(hwnd, -20)
                flags = 0x00080000 | 0x00000020          # WS_EX_LAYERED | WS_EX_TRANSPARENT
                user32.SetWindowLongW(hwnd, -20, (ex | flags) if on else (ex & ~0x00000020))
                return
            except Exception:
                pass
        self.setWindowFlag(Qt.WindowTransparentForInput, on)
        self._minbox = False
        if not self.user_hidden and not self.auto_hidden:
            self.show()

    def check_peek(self):
        """While clicks go through the overlay, holding Ctrl over it makes it clickable
        again until the mouse leaves it. Also follows whether Minecraft is the active window."""
        if not self.isVisible():
            return
        if IS_WINDOWS and self.cfg.get("game_click_through", True):
            fg = foreground_window(self.cfg.get("game_window_keywords") or [])
            in_game = fg == "game" or (fg == "self" and self.in_game and self.peeking)
            if in_game != self.in_game:
                self.in_game = in_game
                if in_game and not getattr(self, "_told_in_game", False):
                    self._told_in_game = True
                    self.show_toast(self.t("t_in_game"))
                self.update_input()
        elif self.in_game:
            self.in_game = False
            self.update_input()
        if not (self.click_through or self.in_game):
            if self.peeking:
                self.peeking = False
                self.update_input()
            return
        over = self.frameGeometry().contains(QCursor.pos())
        if IS_WINDOWS:
            ctrl = bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)
        else:
            ctrl = bool(QGuiApplication.queryKeyboardModifiers() & Qt.ControlModifier)
        if not self.peeking and over and ctrl:
            self.peeking = True
            self.update_input()
            self.refresh_status()
        elif self.peeking and not over:
            self.peeking = False
            self.update_input()
            self.refresh_status()

    def setup_tray(self):
        """Tray icon next to the clock: always reachable, even in click-through mode."""
        self.tray = None
        self.tray_click = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(f"MineBerry Overlay {__version__}")
        menu = QMenu()
        menu.setStyleSheet(style_for(self.cfg.get("theme")))
        self.tray_toggle = menu.addAction("", self.toggle_visible)
        self.tray_click = menu.addAction("", lambda: self.set_click_through(not self.click_through))
        self.tray_click.setCheckable(True)
        menu.addSeparator()
        self.tray_quit = menu.addAction("", self.close)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_visible() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def retranslate_tray(self):
        if getattr(self, "tray", None):
            self.tray_toggle.setText(self.t("tray_toggle"))
            self.tray_click.setText(self.t("m_click_through"))
            self.tray_quit.setText(self.t("tray_quit"))

    def show_toast(self, text, color=None, ms=5000):
        """Messages pile up (3 max) while the banner is visible, so an alert is never hidden by a later toast."""
        if self.toast.isVisible() and self.toast_timer.isActive():
            lines = (self.toast.text().split("\n") + text.split("\n"))[-3:]
            text = "\n".join(lines)
            ms = max(ms, self.toast_timer.remainingTime())
            color = getattr(self, "_toast_color", None) or color
        self._toast_color = color
        self.toast.setText(text)
        self.toast.setStyleSheet(f"color: {color};" if color else "")
        self.toast.setVisible(not self.compact)
        self.toast_timer.start(ms)

    # -- loop ------------------------------------------------------------------
    def tick(self):
        changed = False
        for line in self.tailer.poll():
            changed |= self.tracker.feed(line)
        if changed:
            self.refresh()
        elif int(time.time() * 4) % 20 == 0:
            self.refresh_status()
        self.follow_game_log()
        self.handle_saved()          # before handle_community, so new /stat results leave right away
        self.handle_community()
        self.handle_alerts()
        self.handle_captures()
        self.handle_updates()
        if IS_WINDOWS and self.cfg.get("auto_hide"):
            hidden = not foreground_is_game(self.cfg.get("game_window_keywords") or [])
            if hidden != self.auto_hidden:
                self.auto_hidden = hidden
                self.update_visibility()

    def handle_alerts(self):
        if not self.tracker.alerts:
            return
        msgs = []
        for name, (kind, value) in self.tracker.alerts:
            if kind == "trust":
                level, reason = value
                msgs.append(self.t("alert_trust", name=name, level=self.t(f"trust_{level}"),
                                   reason=self.t(f"rs_{reason or 'other'}")))
            elif kind == "tag":
                msgs.append(self.t("alert_tag", glyph=TAGS[value][0], name=name, tag=self.t(f"tag_{value}")))
            else:
                msgs.append(self.t("alert_fkdr", name=name, fkdr=fmt(value)))
        self.tracker.alerts.clear()
        self.show_toast("\n".join(msgs[-3:]), color="#f6a04d", ms=8000)
        if self.cfg.get("alert_sound", True):
            play_alert()

    # -- reports and screenshots --------------------------------------------------
    def reason_details(self, reasons):
        return ", ".join(f'{REPORT_REASONS.get(k, "")} {self.t("rs_" + k)} ×{v}'
                         for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))

    def report(self, name, reason):
        self.tracker.report(name, reason)
        self.show_toast(self.t("t_reported", name=name, reason=self.t("rs_" + reason)), color="#f6a04d")
        self.refresh()

    def unreport(self, name):
        self.tracker.db.clear_reports(name)
        self.show_toast(self.t("t_unreported", name=name))
        self.refresh()

    def handle_community(self):
        c = self.community
        if not c.url:
            return
        refresh_every = float(self.cfg.get("community_refresh") or 300)
        if c.results is not None:
            for pl in c.results:
                self.tracker.community[pl["name"].lower()] = pl
                self.merge_shared(pl)
            c.results = None
            self.tracker.recheck_alerts()
            self.refresh()
        if not c.busy and time.time() - c.last_try > (30 if c.error else 2):
            names = [p["name"] for p in self.tracker.game.values()]
            c.fetch(c.wanted(names, refresh_every))
        # send what you collected, every 30 s at most
        if self.cfg.get("community_share", True) and not c.pushing and (
                time.time() - c.last_push > 30 or (self.share_outbox and time.time() - c.last_push > 3)):
            stats = [self.stat_payload(n) for n in self.share_outbox]
            stats = [x for x in stats if x]
            seen = set(self.tracker.seen_outbox)
            if stats or seen:
                self.share_outbox.clear()
                self.tracker.seen_outbox.clear()
                c.push(self.cfg["client_id"], stats, seen)
        # the community's wish list, every 5 min
        if c.wanted_result is not None:
            self.tracker.wanted = c.wanted_result
            c.wanted_result = None
            self.refresh()
        if self.cfg.get("help_wanted", True) and time.time() - c.last_wanted > refresh_every:
            c.fetch_wanted()

    def merge_shared(self, pl):
        merge_shared_stats(self.tracker.db, pl)

    def stat_payload(self, name):
        st = self.tracker.db.get(name)
        if not st or st.get("updated") is None:
            return None
        try:
            ranks = json.loads(st.get("ranks") or "{}")
        except ValueError:
            ranks = {}
        return {"name": st.get("display") or name, "stats": {k: st.get(k) or 0 for k in STAT_KEYS}, "ranks": ranks}

    def set_community(self):
        url, ok = QInputDialog.getText(self, self.t("d_community_title"), self.t("d_community_text"),
                                       text=self.cfg.get("community_api") or "")
        if not ok:
            return
        url = url.strip().rstrip("/")
        if url and not url.startswith(("http://", "https://")):
            url = "http://" + url
        self.cfg["community_api"] = url
        save_config(self.cfg)
        self.community.set_url(url)
        self.tracker.community.clear()
        if not url:
            self.show_toast(self.t("t_community_off"))
        else:
            info = self.community.ping()
            if info:
                self.show_toast(self.t("t_community_ok", players=info.get("players", 0)), color="#81c995")
            else:
                self.show_toast(self.t("t_community_fail"), color="#f28b82")
        self.refresh()

    def community_line(self, com):
        if not com or not com.get("reporters"):
            return ""
        return self.t("tip_community", level=self.t(f'trust_{com["level"]}'), n=com["reporters"],
                      details=self.reason_details(com.get("reasons") or {}))

    def follow_game_log(self):
        """Automatic mode: switch to whichever game log is being written right now
        (you changed launcher or version)."""
        if self.cfg.get("log_path"):
            return
        now = time.time()
        if now - getattr(self, "_last_follow", 0) < 15:
            return
        self._last_follow = now
        newest = find_log()
        if not newest or newest == self.tailer.path:
            return
        try:
            fresh = now - newest.stat().st_mtime < 120
            current_age = now - self.tailer.path.stat().st_mtime if self.tailer.path else 1e9
        except OSError:
            return
        if fresh and current_age > 120:
            self.tailer.set_path(newest)
            self.tracker.username = self.cfg.get("username") or ""
            self.scan_username()
            self.show_toast(self.t("t_log_switched", launcher=launcher_label(newest)))
            self.refresh()

    def set_log(self, path):
        """None = automatic mode (follow the most recent game log)."""
        self.cfg["log_path"] = str(path) if path else ""
        save_config(self.cfg)
        self.tailer.set_path(path or find_log())
        self.tracker.username = self.cfg.get("username") or ""
        self.scan_username()
        self.refresh()

    def log_menu(self, parent):
        menu = QMenu(self.t("m_log"), parent)
        auto = menu.addAction(self.t("m_log_auto"))
        auto.setCheckable(True)
        auto.setChecked(not self.cfg.get("log_path"))
        auto.triggered.connect(lambda: self.set_log(None))
        menu.addSeparator()
        now = time.time()
        for path in candidate_logs()[:10]:
            try:
                mins = int((now - path.stat().st_mtime) / 60)
            except OSError:
                continue
            age = self.t("m_log_now") if mins < 2 else self.t("m_log_age", age=fmt_age(mins))
            act = menu.addAction(f"{launcher_label(path)} — {age}")
            act.setToolTip(str(path))
            act.setCheckable(True)
            act.setChecked(self.tailer.path == path and bool(self.cfg.get("log_path")))
            act.triggered.connect(lambda _=False, p=path: self.set_log(p))
        if menu.actions()[-1].isSeparator():
            menu.addAction(self.t("m_log_none")).setEnabled(False)
        menu.addSeparator()
        menu.addAction(self.t("m_log_browse")).triggered.connect(self.choose_log)
        return menu

    def handle_saved(self):
        if self.tracker.listed:
            self.show_toast(self.t("t_listed", n=sum(self.tracker.listed)), color="#81c995", ms=4000)
            self.tracker.listed.clear()
        if self.tracker.saved:
            self.share_outbox.update(self.tracker.saved)    # your /stat results go to the community
            names = ", ".join(self.tracker.saved[-3:])
            self.tracker.saved.clear()
            self.show_toast(self.t("t_stat_saved", names=names), color="#81c995", ms=4000)

    def scan_username(self):
        """The game writes "Setting user: <name>" once, at launch: if the overlay starts
        later, read it from the beginning of the log."""
        if self.tracker.username or not self.tailer.path:
            return
        try:
            with open(self.tailer.path, "rb") as f:
                head = f.read(2_000_000).decode("utf-8", "replace")
            m = SETUSER_RE.search(head)
            if m:
                self.tracker.username = m.group(1)
        except OSError:
            pass

    def handle_captures(self):
        if self.tracker.captures:
            who, reason = self.tracker.captures[-1]
            self.tracker.captures.clear()
            QTimer.singleShot(150, lambda: self.take_screenshot(who, reason))

    def manual_screenshot(self):
        rows = [r for r in self.tracker.rows() if not r["me"]]
        rows.sort(key=lambda r: -r["trust"])
        if rows and rows[0]["trust"] > 0:
            self.take_screenshot(rows[0]["name"], rows[0]["trust_reason"] or "other")
        else:
            self.take_screenshot("manual", "screenshot")

    def take_screenshot(self, who, reason):
        """Captures YOUR screen (the one the overlay is on) as evidence for a report."""
        try:
            SCREENSHOT_DIR.mkdir(exist_ok=True)
            screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
            pm = screen.grabWindow(0)
            if pm.isNull():
                raise RuntimeError("empty capture")
            fname = f'{time.strftime("%Y-%m-%d_%H-%M-%S")}_{who}_{reason}.png'
            if not pm.save(str(SCREENSHOT_DIR / fname)):
                raise RuntimeError("could not save")
            self.show_toast(self.t("t_screenshot", file=fname), color="#81c995")
        except Exception:
            self.show_toast(self.t("t_screenshot_fail"), color="#f28b82")

    def handle_updates(self):
        st = self.updates.state
        if st in ("done", "failed") and getattr(self, "_update_seen", None) != (st, self.updates.latest):
            self._update_seen = (st, self.updates.latest)
            newer = self.updates.newer()
            self.b_update.setVisible(bool(newer))
            if newer:
                self.show_toast(self.t("t_update", v=self.updates.latest))
            elif self.manual_update_check:
                self.show_toast(self.t("t_update_fail") if st == "failed" else self.t("t_uptodate", v=__version__))
            self.manual_update_check = False

    def check_updates_now(self):
        self.manual_update_check = True
        self._update_seen = None
        self.updates.start()

    def refresh_status(self):
        ok = self.tailer.path is not None and self.tailer.path.exists()
        self.dot.setStyleSheet(f"color: {'#81c995' if ok else '#f28b82'}; font-size: 10px;")
        user = self.tracker.username or self.t("unknown_user")
        self.dot.setToolTip(self.t("tip_log_state", path=str(self.tailer.path or "?"),
                                   lines=self.tracker.lines_read, chat=self.tracker.chat_read))
        self.status.setText(self.t("s_click") if self.click_through and not self.peeking else
                            self.t("status", user=user, n=self.tracker.db.count()) if ok else self.t("no_log"))

    def refresh(self):
        self.refresh_status()
        rows = self.tracker.rows()
        sep = self.num_sep()
        self.row_names = [r["name"] for r in rows]
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            color = QColor(self.fkdr_color(r["fkdr"]))
            name = r["name"] + (f'  ({self.t("you")})' if r["me"] else "")
            if r["tag"] in TAGS:
                name = TAGS[r["tag"]][0] + " " + name
            if r["final_dead"]:
                name = "✝ " + name
            elif r["left"]:
                name = name + "  ⇠"
            game = f'{r["kills"]}k {r["finals"]}f' + (f' {r["beds"]}🛏' if r["beds"] else "")
            values = {"player": name, "fkdr": fmt(r["fkdr"]), "wlr": fmt(r["wlr"]), "kdr": fmt(r["kdr"]),
                      "kills": fmt_int(r["s_kills"], sep), "finals": fmt_int(r["s_finals"], sep), "wins": fmt_int(r["s_wins"], sep),
                      "games": fmt_int(r["s_games"], sep), "met": f'{r["met"]}×', "game": game,
                      "trust": "●" + (f' {REPORT_REASONS.get(r["trust_reason"], "")}' if r["trust"] else "")}
            for c, key in enumerate(COLUMN_KEYS):
                item = QTableWidgetItem(values[key])
                item.setTextAlignment((Qt.AlignLeft if c == 0 else Qt.AlignRight) | Qt.AlignVCenter)
                if r["final_dead"]:
                    item.setForeground(QColor("#5f6368"))
                    f = item.font(); f.setStrikeOut(c == 0); item.setFont(f)
                elif c == 0 and r["me"]:
                    item.setForeground(QColor("#81c995"))
                elif c == 0 and r["tag"] in TAGS:
                    item.setForeground(QColor(TAGS[r["tag"]][1]))
                elif key in ("player", "fkdr"):
                    item.setForeground(color if r["known"] else QColor("#9aa0a6"))
                elif key == "game":
                    item.setForeground(QColor("#fdd663" if r["finals"] else "#9aa0a6"))
                elif key == "met":
                    item.setForeground(QColor("#9aa0a6"))
                if key == "trust":
                    item.setForeground(QColor(TRUST_COLORS[r["trust"]]))
                    item.setTextAlignment(Qt.AlignCenter)
                    tips = []
                    if r["reports"]:
                        local_level, _, reasons, _ = self.tracker.db.trust(r["name"], self.tracker.expire_days())
                        tips.append(self.t("tip_trust", level=self.t(f"trust_{local_level}"),
                                           n=r["reports"], details=self.reason_details(reasons)))
                    if self.community_line(r["community"]):
                        tips.append(self.community_line(r["community"]))
                    item.setToolTip("\n".join(tips) or self.t("tip_trust_none"))
                if key in ("player", "fkdr"):
                    f = item.font(); f.setBold(True); item.setFont(f)
                if c == 0:
                    if r["team"] in MC_COLORS:
                        item.setIcon(color_icon(MC_COLORS[r["team"]]))
                    tip = self.t("tip_name", met=r["met"], mk=r["my_kills"], mf=r["my_finals"],
                                 tk=r["their_kills"], tf=r["their_finals"])
                    item.setToolTip(tip + (f'\n📝 {r["note"]}' if r["note"] else ""))
                self.table.setItem(i, c, item)
        has_rows = bool(rows)
        self.table.setVisible(has_rows and not self.compact)
        self.empty.setVisible(not has_rows and not self.compact)

        s = self.tracker.session_view()
        self.session_lbl.setText(("📊 " if s.get("from_stat") else "") + self.t(
            "session", mins=int((time.time() - s["start"]) / 60), kills=s["kills"], finals=s["finals"],
            fkdr=fmt(ratio(s["finals"], s["final_deaths"])), beds=s["beds"], wins=s["wins"], games=s["games"]))
        self.queue = self.tracker.lookup_queue()
        n = len(self.queue)
        self.queue_lbl.setText(self.t(plural_key(self.lang, n), n=n) if n else self.t("queue_none"))
        self.b_copy.setEnabled(bool(n))
        self.b_copy.setText(self.t("copy_name", name=self.queue[0]) if n else self.t("copy"))

    def fkdr_color(self, v):
        col = "#9aa0a6"
        if v is None:
            return col
        for threshold, c in self.cfg["fkdr_colors"]:
            if v >= threshold:
                col = c
        return col

    # -- table interactions -------------------------------------------------------
    def open_card(self, row):
        if 0 <= row < len(self.row_names):
            PlayerCard(self, self.row_names[row]).exec()

    def row_menu(self, pos):
        row = self.table.rowAt(pos.y())
        if not 0 <= row < len(self.row_names):
            return
        name = self.row_names[row]
        current = (self.tracker.db.get(name) or {}).get("tag")
        menu = QMenu(self)
        menu.setStyleSheet(style_for(self.cfg.get("theme")))
        menu.addAction(self.t("r_open")).triggered.connect(lambda: self.open_card(row))
        tags = menu.addMenu(self.t("r_tag"))
        for key in [None, *TAGS]:
            label = (TAGS[key][0] + "  " if key else "") + self.t(f"tag_{key or 'none'}")
            act = tags.addAction(label)
            act.setCheckable(True)
            act.setChecked(current == key)
            act.triggered.connect(lambda _=False, k=key: (self.tracker.db.set_tag(name, k), self.refresh()))
        rep = menu.addMenu("🚨 " + self.t("r_report"))
        for reason, glyph in REPORT_REASONS.items():
            rep.addAction(f'{glyph}  {self.t("reason_" + reason)}').triggered.connect(
                lambda _=False, rs=reason: self.report(name, rs))
        rep.addSeparator()
        rep.addAction(self.t("r_unreport")).triggered.connect(lambda: self.unreport(name))
        menu.addAction(self.t("copy_name", name=name)).triggered.connect(
            lambda: QGuiApplication.clipboard().setText(f"/stat {name}"))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # -- actions ---------------------------------------------------------------
    def copy_next(self):
        if not self.queue:
            return
        name = self.queue[0]
        QGuiApplication.clipboard().setText(f"/stat {name}")
        # move it to the back of the queue until the result arrives
        self.tracker.db.con.execute("UPDATE players SET last_seen = last_seen - 1e7 WHERE name = ?", (name,))
        self.tracker.db.con.commit()
        self.refresh()
        self.b_copy.setText(self.t("copied"))
        QTimer.singleShot(1200, self.refresh)

    def import_db(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("m_import"), str(Path.home()),
                                              f'stats.db (*.db);;{self.t("all_files")} (*)')
        if not path:
            return
        try:
            n = self.tracker.db.merge(path)
            self.show_toast(self.t("t_imported", n=n), color="#81c995")
        except Exception:
            self.show_toast(self.t("t_import_fail"), color="#f28b82")
        self.refresh()

    def choose_log(self):
        start = str(self.tailer.path.parent) if self.tailer.path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, self.t("choose_log"), start,
                                              f'Log (*.log);;{self.t("all_files")} (*)')
        if path:
            self.set_log(Path(path))

    def toggle_compact(self):
        self.compact = not self.compact
        self.footer.setVisible(not self.compact)
        self.b_compact.setText("▾" if self.compact else "▴")
        if self.compact:
            self._full_h = self.height()
            self.toast.setVisible(False)
        self.refresh()                  # hides the table first, so the window can really shrink
        if self.compact:
            QTimer.singleShot(0, lambda: self.resize(self.width(), self.minimumSizeHint().height()))
        else:
            self.resize(self.width(), getattr(self, "_full_h", 390))

    def showEvent(self, e):
        super().showEvent(e)
        if IS_WINDOWS and not getattr(self, "_minbox", False):
            # Frameless windows lack the minimize style: without it, clicking the
            # taskbar button can't minimize / restore the overlay.
            try:
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                style = user32.GetWindowLongW(hwnd, -16)
                user32.SetWindowLongW(hwnd, -16, style | 0x00020000 | 0x00080000)  # WS_MINIMIZEBOX | WS_SYSMENU
                self._minbox = True
            except Exception:
                pass

    # -- dragging ---------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag_pos = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self.drag_pos is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self.drag_pos)

    def mouseReleaseEvent(self, e):
        self.drag_pos = None

    def closeEvent(self, e):
        g = self.geometry()
        self.cfg["window"] = {"x": g.x(), "y": g.y(), "w": g.width(),
                              "h": getattr(self, "_full_h", g.height()) if self.compact else g.height()}
        self.cfg["opacity"] = self.slider.value() / 100
        save_config(self.cfg)
        self.hotkeys.unregister_all()
        if getattr(self, "tray", None):
            self.tray.hide()
        super().closeEvent(e)
        QApplication.instance().quit()


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="MineBerry BedWars Overlay")
    ap.add_argument("--log", help="path to latest.log")
    ap.add_argument("--replay", action="store_true", help="re-read the whole log from the start")
    ap.add_argument("--lang", choices=list(LANGUAGES), help="interface language")
    ap.add_argument("--version", action="version", version=f"MineBerry Overlay {__version__}")
    args = ap.parse_args()

    cfg = load_config()
    if not cfg.get("client_id"):
        cfg["client_id"] = uuid.uuid4().hex
        save_config(cfg)
    if args.lang:
        cfg["language"] = args.lang
    if not CONFIG_PATH.exists():
        save_config(cfg)

    log = args.log or cfg.get("log_path") or find_log()
    if IS_WINDOWS:
        try:   # own taskbar group and icon instead of Python's
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nzsqh.MineBerryOverlay")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("MineBerry Overlay")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)   # dialogs closing must not quit the app
    db = StatsDB(DB_PATH)
    tracker = Tracker(cfg, db)
    tailer = LogTailer(log, replay=args.replay)
    win = Overlay(cfg, tracker, tailer)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
