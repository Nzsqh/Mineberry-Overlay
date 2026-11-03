#!/usr/bin/env python3
"""
MineBerry BedWars Overlay
-------------------------
Lit le fichier latest.log de Minecraft, récupère les résultats de /stat,
les garde dans une base locale (stats.db) et les affiche dans une petite
fenêtre transparente toujours au-dessus du jeu.

Lancement :  python mineberry_overlay.py
Options   :  --log CHEMIN    utiliser un fichier log précis
             --replay        relire tout le log depuis le début (pour tester)
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QSizeGrip, QSlider, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

# --------------------------------------------------------------------------
# Dossiers et configuration
# --------------------------------------------------------------------------
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
DB_PATH = APP_DIR / "stats.db"
CAPTURE_PATH = APP_DIR / "chat_capture.txt"

NAME = r"[A-Za-z0-9_]{2,16}"
RANK_PREFIX = r"(?:\[[^\]]{1,20}\]\s*)?"   # ex : "[VIP] Pseudo"

DEFAULT_CONFIG = {
    "log_path": "",            # vide = détection automatique
    "username": "",            # vide = détecté via "Setting user:" dans le log
    "opacity": 0.92,
    "window": {"x": 40, "y": 40, "w": 560, "h": 360},
    "stale_days": 7,           # au-delà, les stats d'un joueur sont à rafraîchir
    "capture_chat": True,      # écrit chaque ligne de chat dans chat_capture.txt
    # Seuils de couleur sur le FKDR : [seuil, couleur]
    "fkdr_colors": [
        [0.0, "#9aa0a6"], [0.5, "#e8eaed"], [1.0, "#fdd663"],
        [2.0, "#f6a04d"], [4.0, "#f28b82"], [8.0, "#c58af9"],
    ],
    # ---- Messages du serveur (À CALIBRER avec un vrai latest.log) ----
    # Chaque entrée est une liste de regex essayées dans l'ordre.
    "patterns": {
        "stat_header": [r"Statistics\s+BedWars\s*[-–—:»>]*\s*(?P<player>" + NAME + r")"],
        "join": [
            r"^" + RANK_PREFIX + r"(?P<player>" + NAME + r")\s+(?:has joined|joined|a rejoint)\b.*?\((?P<count>\d+)\s*/\s*(?P<max>\d+)\)",
        ],
        "quit": [
            r"^" + RANK_PREFIX + r"(?P<player>" + NAME + r")\s+(?:has quit|left|a quitté)\b",
        ],
        "game_start": [r"(?i)^the game has started", r"(?i)la partie a commencé"],
        "kill": [
            r"^(?P<victim>" + NAME + r")\s+(?:was killed by|was slain by|was shot by|was knocked into the void by|was thrown into the void by|a été tué par)\s+(?P<killer>" + NAME + r")",
            r"^(?P<victim>" + NAME + r")\s+(?:died|fell into the void|est mort)",
        ],
        "final_marker": [r"(?i)FINAL KILL"],
        "bed": [r"(?i)BED DESTRUCTION.*?\bby\s+(?P<player>" + NAME + r")", r"(?i)bed .*?(?:destroyed|broken) by\s+(?P<player>" + NAME + r")"],
        "game_end": [r"(?i)^\s*(?:winner|victory|game over|vous avez gagné|victoire)"],
        "win": [r"(?i)^\s*(?:victory|you won|vous avez gagné|victoire)"],
    },
}

CHAT_RE = re.compile(r"\[CHAT\]\s?(.*)$")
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
    except Exception as e:  # config cassée : on garde les valeurs par défaut
        print("config.json illisible :", e)
        return {}


def load_config():
    return deep_merge(DEFAULT_CONFIG, read_user_config())


# Seules ces clés sont écrites automatiquement : les "patterns" ne vont dans
# config.json que si tu les y ajoutes toi-même (pour surcharger les défauts).
SAVED_KEYS = ("log_path", "username", "opacity", "window", "stale_days", "capture_chat")


def save_config(cfg):
    data = read_user_config()
    data.update({k: cfg[k] for k in SAVED_KEYS if k in cfg})
    try:
        CONFIG_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("Impossible d'enregistrer config.json :", e)


# --------------------------------------------------------------------------
# Lecture du log
# --------------------------------------------------------------------------
def candidate_logs():
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", home))
    paths = [
        appdata / ".minecraft/logs/latest.log",
        appdata / ".minecraft/logs/blclient/minecraft/latest.log",
        appdata / ".tlauncher/legacy/Minecraft/game/logs/latest.log",
        home / ".minecraft/logs/latest.log",
        home / "Library/Application Support/minecraft/logs/latest.log",
    ]
    lunar = home / ".lunarclient"
    if lunar.exists():
        paths += list(lunar.glob("offline/*/logs/latest.log"))
        paths += list(lunar.glob("profiles/*/logs/latest.log"))
    return [p for p in paths if p.exists()]


def find_log():
    found = candidate_logs()
    if not found:
        return None
    return max(found, key=lambda p: p.stat().st_mtime)  # le plus récemment écrit


class LogTailer:
    """Suit un fichier comme `tail -f`, en gérant le redémarrage du jeu."""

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
        if size < self.pos:          # nouveau latest.log (jeu relancé)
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
# Base de données locale
# --------------------------------------------------------------------------
class StatsDB:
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
        self.con.commit()

    def get(self, name):
        r = self.con.execute("SELECT * FROM players WHERE name = ?", (name,)).fetchone()
        return dict(r) if r else None

    def save_stats(self, name, stats, ranks):
        vals = [stats.get(k) for k in STAT_KEYS]
        self.con.execute(
            f"""INSERT INTO players (name, display, {", ".join(STAT_KEYS)}, ranks, updated)
                VALUES (?, ?, {", ".join("?" * len(STAT_KEYS))}, ?, ?)
                ON CONFLICT(name) DO UPDATE SET display = excluded.display,
                {", ".join(f"{k} = excluded.{k}" for k in STAT_KEYS)},
                ranks = excluded.ranks, updated = excluded.updated""",
            [name, name, *vals, json.dumps(ranks), time.time()],
        )
        self.con.commit()

    def mark_seen(self, name):
        now = time.time()
        self.con.execute(
            """INSERT INTO players (name, display, seen_count, last_seen) VALUES (?, ?, 1, ?)
               ON CONFLICT(name) DO UPDATE SET seen_count = seen_count + 1, last_seen = excluded.last_seen""",
            (name, name, now),
        )
        self.con.commit()

    def to_lookup(self, stale_days, exclude=(), limit=50):
        limit_ts = time.time() - stale_days * 86400
        rows = self.con.execute(
            """SELECT display FROM players
               WHERE last_seen IS NOT NULL AND (updated IS NULL OR updated < ?)
               ORDER BY last_seen DESC LIMIT ?""",
            (limit_ts, limit + len(exclude)),
        ).fetchall()
        ex = {e.lower() for e in exclude}
        return [r["display"] for r in rows if r["display"].lower() not in ex][:limit]

    def count(self):
        return self.con.execute("SELECT COUNT(*) FROM players WHERE updated IS NOT NULL").fetchone()[0]


# --------------------------------------------------------------------------
# Analyse du chat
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


class Tracker:
    """Reçoit les lignes du log et tient à jour : partie en cours, session, base."""

    def __init__(self, cfg, db):
        self.cfg = cfg
        self.db = db
        self.username = cfg.get("username") or ""
        self.compile_patterns()
        self.pending_stat = None        # (pseudo, {stats}, {rangs}, t)
        self.game = {}                  # pseudo -> dict partie
        self.game_started = False
        self.game_ended = False
        self.last_event = 0.0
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
                    print(f"Regex invalide dans patterns.{key} : {e}")
            self.p[key] = comp

    def match(self, key, text):
        for rx in self.p.get(key, []):
            m = rx.search(text)
            if m:
                return m
        return None

    # -- partie --------------------------------------------------------------
    def reset_game(self):
        self.game = {}
        self.game_started = False
        self.game_ended = False

    def add_player(self, name):
        key = name.lower()
        if key not in self.game:
            self.game[key] = {"name": name, "kills": 0, "finals": 0, "beds": 0,
                              "dead": False, "final_dead": False, "left": False}
            self.db.mark_seen(name)
        self.game[key]["left"] = False
        return self.game[key]

    def is_me(self, name):
        return bool(self.username) and name.lower() == self.username.lower()

    # -- ligne de log --------------------------------------------------------
    def feed(self, line):
        """Retourne True si quelque chose a changé."""
        m = SETUSER_RE.search(line)
        if m and not self.cfg.get("username"):
            self.username = m.group(1)
            return True
        m = CHAT_RE.search(line)
        if not m:
            return False
        text = COLOR_RE.sub("", m.group(1)).strip()
        if not text:
            return False
        if self.capture:
            try:
                self.capture.write(time.strftime("%H:%M:%S ") + text + "\n")
                self.capture.flush()
            except OSError:
                pass
        return self.handle_chat(text)

    def handle_chat(self, text):
        now = time.time()

        # 1) Bloc /stat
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
            changed = self.flush_stat()   # ligne hors bloc : on clôt le bloc
            return self.handle_game(text, now) or changed
        return self.handle_game(text, now)

    def flush_stat(self):
        if not self.pending_stat:
            return False
        name, stats, ranks, _ = self.pending_stat
        self.pending_stat = None
        if len(stats) < 3:      # bloc trop incomplet, on ignore
            return False
        self.db.save_stats(name, stats, ranks)
        return True

    def handle_game(self, text, now):
        m = self.match("join", text)
        if m:
            name = m.group("player")
            count = int(m.groupdict().get("count") or 0)
            stale = now - self.last_event > 300
            if self.game_ended or stale or (self.game_started and count) or (count == 1):
                self.reset_game()
            self.add_player(name)
            if self.username:
                self.add_player(self.username)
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

        m = self.match("kill", text)
        if m:
            final = self.match("final_marker", text) is not None
            victim = self.add_player(m.group("victim"))
            killer_name = m.groupdict().get("killer")
            victim["dead"] = True
            if final:
                victim["final_dead"] = True
            if killer_name:
                killer = self.add_player(killer_name)
                killer["kills"] += 1
                if final:
                    killer["finals"] += 1
                if self.is_me(killer_name):
                    self.session["kills"] += 1
                    if final:
                        self.session["finals"] += 1
            if self.is_me(victim["name"]):
                self.session["deaths"] += 1
                if final:
                    self.session["final_deaths"] += 1
            self.game_started = True
            self.last_event = now
            return True

        m = self.match("bed", text)
        if m:
            p = self.add_player(m.group("player"))
            p["beds"] += 1
            if self.is_me(p["name"]):
                self.session["beds"] += 1
            self.last_event = now
            return True

        if self.match("win", text):
            self.session["wins"] += 1
        if self.match("game_end", text):
            self.game_ended = True
            self.last_event = now
            return True
        return False

    # -- données pour l'affichage ---------------------------------------------
    def rows(self):
        out = []
        for p in self.game.values():
            st = self.db.get(p["name"]) or {}
            has = st.get("updated") is not None
            out.append({
                **p,
                "known": has,
                "fkdr": ratio(st.get("finals"), st.get("final_deaths")) if has else None,
                "wlr": ratio(st.get("wins"), (st.get("games") or 0) - (st.get("wins") or 0)) if has else None,
                "kdr": ratio(st.get("kills"), st.get("deaths")) if has else None,
                "s_finals": st.get("finals"), "s_wins": st.get("wins"), "s_games": st.get("games"),
                "me": self.is_me(p["name"]),
            })
        out.sort(key=lambda r: (r["final_dead"], r["fkdr"] is None, -(r["fkdr"] or 0)))
        return out

    def lookup_queue(self):
        exclude = [self.username] if self.username else []
        return self.db.to_lookup(self.cfg.get("stale_days", 7), exclude=exclude)


# --------------------------------------------------------------------------
# Interface
# --------------------------------------------------------------------------
STYLE = """
#card { background: rgba(14, 15, 20, 225); border: 1px solid rgba(255,255,255,30); border-radius: 12px; }
QLabel { color: #e8eaed; }
#title { font-weight: 700; font-size: 13px; letter-spacing: 0.5px; }
#muted { color: #9aa0a6; font-size: 11px; }
QPushButton { background: rgba(255,255,255,18); color: #e8eaed; border: none; border-radius: 6px; padding: 4px 9px; font-size: 11px; }
QPushButton:hover { background: rgba(255,255,255,38); }
QPushButton#icon { padding: 2px 7px; font-size: 13px; }
QPushButton#accent { background: #c2185b; font-weight: 600; }
QPushButton#accent:hover { background: #d81b60; }
QPushButton:disabled { color: #5f6368; background: rgba(255,255,255,8); }
QTableWidget { background: transparent; color: #e8eaed; border: none; gridline-color: transparent; font-size: 12px; }
QTableWidget::item { padding: 2px 6px; border-bottom: 1px solid rgba(255,255,255,12); }
QHeaderView { background: transparent; border: none; }
QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; color: #9aa0a6; border: none; border-bottom: 1px solid rgba(255,255,255,30); padding: 4px 6px; font-size: 11px; font-weight: 600; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,30); border-radius: 2px; }
QSlider::handle:horizontal { width: 10px; margin: -4px 0; border-radius: 5px; background: #e8eaed; }
"""

COLUMNS = ["Joueur", "FKDR", "WLR", "KDR", "Finals", "Wins", "Games", "Partie"]


def fmt(v, digits=2):
    if v is None:
        return "?"
    return f"{v:.{digits}f}"


def fmt_int(v):
    return "?" if v is None else f"{v:,}".replace(",", " ")


class Overlay(QWidget):
    def __init__(self, cfg, tracker, tailer):
        super().__init__()
        self.cfg, self.tracker, self.tailer = cfg, tracker, tailer
        self.drag_pos = None
        self.compact = False
        self.queue = []

        self.setWindowTitle("MineBerry Overlay")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFont(QFont("Segoe UI", 9))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(objectName="card")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)

        # En-tête (sert de poignée pour déplacer la fenêtre)
        head = QHBoxLayout()
        self.dot = QLabel("●")
        title = QLabel("MINEBERRY · BEDWARS", objectName="title")
        self.status = QLabel("", objectName="muted")
        head.addWidget(self.dot)
        head.addWidget(title)
        head.addSpacing(6)
        head.addWidget(self.status, 1)
        b_log = QPushButton("📂", objectName="icon", toolTip="Choisir le fichier latest.log")
        b_log.clicked.connect(self.choose_log)
        self.b_compact = QPushButton("–", objectName="icon", toolTip="Réduire / agrandir")
        self.b_compact.clicked.connect(self.toggle_compact)
        b_close = QPushButton("✕", objectName="icon", toolTip="Fermer")
        b_close.clicked.connect(self.close)
        for b in (b_log, self.b_compact, b_close):
            head.addWidget(b)
        lay.addLayout(head)

        # Tableau
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(22)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, len(COLUMNS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)

        self.empty = QLabel("En attente d'une partie… Les joueurs apparaîtront ici.", objectName="muted")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty)

        # Bas : session + file /stat + opacité
        self.footer = QWidget()
        fl = QVBoxLayout(self.footer)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(4)
        self.session_lbl = QLabel("", objectName="muted")
        fl.addWidget(self.session_lbl)
        row = QHBoxLayout()
        self.queue_lbl = QLabel("", objectName="muted")
        row.addWidget(self.queue_lbl, 1)
        self.b_copy = QPushButton("Copier /stat", objectName="accent",
                                  toolTip="Copie la prochaine commande /stat. Colle-la dans le chat au lobby (Ctrl+V).")
        self.b_copy.clicked.connect(self.copy_next)
        row.addWidget(self.b_copy)
        row.addSpacing(8)
        self.slider = QSlider(Qt.Horizontal, toolTip="Opacité")
        self.slider.setRange(30, 100)
        self.slider.setFixedWidth(70)
        self.slider.setValue(int(cfg.get("opacity", 0.92) * 100))
        self.slider.valueChanged.connect(lambda v: self.setWindowOpacity(v / 100))
        row.addWidget(self.slider)
        row.addWidget(QSizeGrip(self), 0, Qt.AlignBottom | Qt.AlignRight)
        fl.addLayout(row)
        lay.addWidget(self.footer)

        w = cfg.get("window", {})
        self.setGeometry(w.get("x", 40), w.get("y", 40), w.get("w", 560), w.get("h", 360))
        self.setWindowOpacity(cfg.get("opacity", 0.92))

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)
        self.refresh()

    # -- boucle ----------------------------------------------------------------
    def tick(self):
        changed = False
        for line in self.tailer.poll():
            changed |= self.tracker.feed(line)
        if changed:
            self.refresh()
        elif int(time.time()) % 5 == 0:
            self.refresh_status()

    def refresh_status(self):
        ok = self.tailer.path is not None and self.tailer.path.exists()
        self.dot.setStyleSheet(f"color: {'#81c995' if ok else '#f28b82'}; font-size: 10px;")
        user = self.tracker.username or "pseudo inconnu"
        self.status.setText(f"{user} · {self.tracker.db.count()} joueurs en base" if ok
                            else "latest.log introuvable — clique sur 📂")

    def refresh(self):
        self.refresh_status()
        rows = self.tracker.rows()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            color = QColor(self.fkdr_color(r["fkdr"]))
            name = r["name"] + ("  (toi)" if r["me"] else "")
            if r["final_dead"]:
                name = "✝ " + name
            elif r["left"]:
                name = name + "  ⇠"
            game = f'{r["kills"]}k {r["finals"]}f' + (f' {r["beds"]}🛏' if r["beds"] else "")
            cells = [name, fmt(r["fkdr"]), fmt(r["wlr"]), fmt(r["kdr"]),
                     fmt_int(r["s_finals"]), fmt_int(r["s_wins"]), fmt_int(r["s_games"]), game]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment((Qt.AlignLeft if c == 0 else Qt.AlignRight) | Qt.AlignVCenter)
                if r["final_dead"]:
                    item.setForeground(QColor("#5f6368"))
                    f = item.font(); f.setStrikeOut(c == 0); item.setFont(f)
                elif c == 0 and r["me"]:
                    item.setForeground(QColor("#81c995"))
                elif c in (0, 1):
                    item.setForeground(color if r["known"] else QColor("#9aa0a6"))
                elif c == 7:
                    item.setForeground(QColor("#fdd663" if r["finals"] else "#9aa0a6"))
                if c in (0, 1):
                    f = item.font(); f.setBold(True); item.setFont(f)
                self.table.setItem(i, c, item)
        has_rows = bool(rows)
        self.table.setVisible(has_rows and not self.compact)
        self.empty.setVisible(not has_rows and not self.compact)

        s = self.tracker.session
        fk = ratio(s["finals"], s["final_deaths"])
        mins = int((time.time() - s["start"]) / 60)
        self.session_lbl.setText(
            f'Session ({mins} min) : {s["kills"]} kills · {s["finals"]} finals · FKDR {fmt(fk)} · '
            f'{s["beds"]} lits · {s["wins"]}/{s["games"]} wins'
        )
        self.queue = self.tracker.lookup_queue()
        n = len(self.queue)
        self.queue_lbl.setText(f"{n} joueur{'s' if n > 1 else ''} à chercher au lobby" if n
                               else "Tous les joueurs croisés sont à jour ✓")
        self.b_copy.setEnabled(bool(n))
        self.b_copy.setText(f"Copier /stat {self.queue[0]}" if n else "Copier /stat")

    def fkdr_color(self, v):
        col = "#9aa0a6"
        if v is None:
            return col
        for threshold, c in self.cfg["fkdr_colors"]:
            if v >= threshold:
                col = c
        return col

    # -- actions ---------------------------------------------------------------
    def copy_next(self):
        if not self.queue:
            return
        name = self.queue[0]
        QGuiApplication.clipboard().setText(f"/stat {name}")
        # on le fait passer en fin de file en attendant que le résultat arrive
        self.tracker.db.con.execute("UPDATE players SET last_seen = last_seen - 1e7 WHERE name = ?", (name,))
        self.tracker.db.con.commit()
        self.refresh()
        self.b_copy.setText("Copié ✓ (Ctrl+V dans le chat)")
        QTimer.singleShot(1200, self.refresh)

    def choose_log(self):
        start = str(self.tailer.path.parent) if self.tailer.path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Choisir latest.log", start, "Log (*.log);;Tous (*)")
        if path:
            self.tailer.set_path(path)
            self.cfg["log_path"] = path
            save_config(self.cfg)
            self.refresh()

    def toggle_compact(self):
        self.compact = not self.compact
        self.footer.setVisible(not self.compact)
        self.b_compact.setText("+" if self.compact else "–")
        if self.compact:
            self._full_h = self.height()
            self.resize(self.width(), 44)
        else:
            self.resize(self.width(), getattr(self, "_full_h", 360))
        self.refresh()

    # -- déplacement -------------------------------------------------------------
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
        super().closeEvent(e)


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="MineBerry BedWars Overlay")
    ap.add_argument("--log", help="chemin du latest.log")
    ap.add_argument("--replay", action="store_true", help="relire tout le log depuis le début")
    args = ap.parse_args()

    cfg = load_config()
    if not CONFIG_PATH.exists():
        save_config(cfg)

    log = args.log or cfg.get("log_path") or find_log()
    app = QApplication(sys.argv)
    db = StatsDB(DB_PATH)
    tracker = Tracker(cfg, db)
    tailer = LogTailer(log, replay=args.replay)
    win = Overlay(cfg, tracker, tailer)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
