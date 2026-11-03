"""Tests for the log parsing, the database and the game tracking (no window is opened)."""
import copy
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mineberry_overlay as mo  # noqa: E402

SAMPLE = Path(__file__).with_name("sample.log")


@pytest.fixture
def cfg():
    c = copy.deepcopy(mo.DEFAULT_CONFIG)
    c["capture_chat"] = False
    return c


@pytest.fixture
def db(tmp_path):
    return mo.StatsDB(tmp_path / "stats.db")


def replay(cfg, db, path=SAMPLE):
    tracker = mo.Tracker(cfg, db)
    for line in mo.LogTailer(path, replay=True).poll():
        tracker.feed(line)
    tracker.flush_stat()
    return tracker


# -- helpers -----------------------------------------------------------------
def test_to_int_and_duration():
    assert mo.to_int("3,983") == 3983
    assert mo.to_int("9 100") == 9100
    assert mo.parse_duration("28 d 17 h 0 min 11 sec") == 28 * 86400 + 17 * 3600 + 11


def test_ratio():
    assert mo.ratio(10, 4) == 2.5
    assert mo.ratio(5, 0) == 5.0
    assert mo.ratio(None, 3) is None


def test_hotkey_parsing():
    assert mo.parse_hotkey("F8") == (0, 0x77)
    assert mo.parse_hotkey("Ctrl+Shift+O") == (0x2 | 0x4, ord("O"))
    assert mo.parse_hotkey("Insert") == (0, 0x2D)
    assert mo.parse_hotkey("nonsense")[1] is None


def test_version_compare():
    assert mo.version_tuple("0.10.0") > mo.version_tuple("0.9.9")
    assert mo.version_tuple("v1.0") > mo.version_tuple("0.2.0")


def test_every_language_has_every_key():
    for lang, texts in mo.TEXTS.items():
        missing = set(mo.TEXTS["en"]) - set(texts)
        assert not missing, f"{lang} is missing {missing}"
        assert set(texts["columns"]) == set(mo.COLUMN_KEYS)


def test_russian_plurals():
    assert mo.plural_key("ru", 1) == "queue_one"
    assert mo.plural_key("ru", 3) == "queue_few"
    assert mo.plural_key("ru", 11) == "queue_many"
    assert mo.plural_key("ru", 22) == "queue_few"


# -- /stat ---------------------------------------------------------------------
def test_stat_block_is_saved(cfg, db):
    replay(cfg, db)
    st = db.get("yoelmc")   # case-insensitive
    assert st["display"] == "yoelMC"
    assert st["kills"] == 3983 and st["final_deaths"] == 2594 and st["wins"] == 388
    assert st["time_sec"] == 28 * 86400 + 17 * 3600 + 11
    fkdr, wlr, kdr = mo.player_ratios(st)
    assert round(fkdr, 2) == 0.48 and round(wlr, 3) == 0.079


def test_ranks_are_saved(cfg, db):
    replay(cfg, db)
    import json
    ranks = json.loads(db.get("yoelMC")["ranks"])
    assert ranks["finals"] == 15943 and ranks["final_deaths"] == 157


# -- game tracking ---------------------------------------------------------------
def test_players_kills_and_finals(cfg, db):
    tr = replay(cfg, db)
    assert tr.username == "xNzsqh_"
    names = {r["name"] for r in tr.rows()}
    assert names == {"xNzsqh_", "yoelMC", "Sweaty_God", "NoobDu93", "Inconnu_42", "PvPmaster"}
    g = tr.game
    assert g["sweaty_god"]["kills"] == 3 and g["sweaty_god"]["finals"] == 1 and g["sweaty_god"]["beds"] == 1
    assert g["noobdu93"]["final_dead"] and g["inconnu_42"]["final_dead"]
    assert tr.session["kills"] == 1 and tr.session["finals"] == 1 and tr.session["deaths"] == 1
    assert tr.session["games"] == 1


def test_teams_from_colour_codes(cfg, db):
    tr = replay(cfg, db)
    g = tr.game
    assert g["sweaty_god"]["team"] == "c"
    assert g["xnzsqh_"]["team"] == "9" and g["yoelmc"]["team"] == "9"
    assert g["noobdu93"]["team"] == "a"
    rows = tr.rows()
    assert rows[0]["team"] == "9"          # your own team comes first
    assert [r["team"] for r in rows].index("c") < [r["team"] for r in rows].index("a")  # most dangerous next


def test_encounters(cfg, db):
    replay(cfg, db)
    assert db.get("Inconnu_42")["my_finals"] == 1
    assert db.get("Sweaty_God")["their_kills"] == 1
    assert db.get("yoelMC")["seen_count"] == 1


def test_alert_on_strong_player(cfg, db):
    tr = replay(cfg, db)
    alerted = [name for name, _ in tr.alerts]
    assert "Sweaty_God" in alerted        # FKDR 7 >= 3
    assert "yoelMC" not in alerted and "xNzsqh_" not in alerted


def test_alert_on_tag(cfg, db):
    db.set_tag("PvPmaster", "cheater")
    tr = replay(cfg, db)
    assert ("PvPmaster", ("tag", "cheater")) in tr.alerts


def test_tags_and_notes(db):
    db.set_tag("Someone", "friend")
    db.set_note("Someone", "  plays with me  ")
    st = db.get("someone")
    assert st["tag"] == "friend" and st["note"] == "plays with me"
    db.set_tag("Someone", None)
    assert db.get("Someone")["tag"] is None


def test_lookup_queue(cfg, db):
    tr = replay(cfg, db)
    queue = tr.lookup_queue()
    assert set(queue) == {"Inconnu_42", "PvPmaster"}   # the others already have stats


# -- database --------------------------------------------------------------------
def test_history_only_keeps_changes(db):
    stats = {k: 1 for k in mo.STAT_KEYS}
    db.save_stats("Me", stats, {}, ts=1)
    db.save_stats("Me", stats, {}, ts=2)
    db.save_stats("Me", {**stats, "wins": 2}, {}, ts=3)
    assert [h["ts"] for h in db.history("me")] == [1, 3]


def test_merge_keeps_newest_and_my_tags(tmp_path, db):
    db.save_stats("Shared", {k: 1 for k in mo.STAT_KEYS}, {}, ts=100)
    db.set_tag("Shared", "danger")
    friend = mo.StatsDB(tmp_path / "friend.db")
    friend.save_stats("Shared", {k: 5 for k in mo.STAT_KEYS}, {}, ts=200)    # newer
    friend.save_stats("OnlyFriend", {k: 3 for k in mo.STAT_KEYS}, {}, ts=50)
    friend.con.close()
    assert db.merge(tmp_path / "friend.db") == 2
    assert db.get("Shared")["kills"] == 5 and db.get("Shared")["tag"] == "danger"
    assert db.get("OnlyFriend")["wins"] == 3
    assert db.merge(tmp_path / "friend.db") == 0    # nothing newer the second time


def test_merge_rejects_other_files(tmp_path, db):
    other = sqlite3.connect(tmp_path / "other.db")
    other.execute("CREATE TABLE stuff (x INT)")
    other.commit()
    other.close()
    with pytest.raises(ValueError):
        db.merge(tmp_path / "other.db")


def test_migration_from_v01(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE players (name TEXT PRIMARY KEY COLLATE NOCASE, display TEXT,
                   kills INT, deaths INT, finals INT, final_deaths INT, games INT, wins INT, beds INT,
                   time_sec INT, ranks TEXT, updated REAL, seen_count INT DEFAULT 0, last_seen REAL)""")
    con.execute("INSERT INTO players (name, display, kills) VALUES ('Old', 'Old', 7)")
    con.commit()
    con.close()
    db = mo.StatsDB(path)
    db.set_tag("Old", "friend")
    assert db.get("Old")["kills"] == 7 and db.get("Old")["tag"] == "friend"


# -- cheat reports and trust ------------------------------------------------------
def test_trust_levels():
    assert [mo.trust_level(n) for n in range(5)] == [0, 1, 2, 3, 3]


def test_one_report_per_game(db):
    db.add_report("Sus", "combat", "g1")
    db.add_report("Sus", "movement", "g1")     # same game: only the reason changes
    level, main, reasons, n = db.trust("sus")
    assert (level, main, reasons, n) == (1, "movement", {"movement": 1}, 1)
    db.add_report("Sus", "movement", "g2")
    db.add_report("Sus", "combat", "g3")
    level, main, reasons, n = db.trust("Sus")
    assert level == 3 and n == 3 and main == "movement" and reasons == {"movement": 2, "combat": 1}


def test_reports_expire(db):
    db.add_report("Old", "combat", "g1")
    db.con.execute("UPDATE reports SET ts = ts - 40 * 86400")
    assert db.trust("Old", expire_days=30)[0] == 0
    assert db.trust("Old", expire_days=60)[0] == 1


def test_clear_reports(db):
    db.add_report("Sus", "combat", "g1")
    db.clear_reports("SUS")
    assert db.trust("Sus")[3] == 0


def test_alert_and_screenshot_for_suspect(cfg, db):
    for g in ("g1", "g2"):                           # orange
        db.add_report("Sweaty_God", "combat", g)
    tr = replay(cfg, db)
    assert ("Sweaty_God", ("trust", (2, "combat"))) in tr.alerts
    assert tr.captures == [("Sweaty_God", "combat")]  # he killed xNzsqh_ (you) in the sample
    assert next(r for r in tr.rows() if r["name"] == "Sweaty_God")["trust"] == 2


def test_no_screenshot_when_disabled(cfg, db):
    cfg["auto_screenshot"] = False
    for g in ("g1", "g2"):
        db.add_report("Sweaty_God", "combat", g)
    assert replay(cfg, db).captures == []


def test_cheater_tag_triggers_screenshot(cfg, db):
    db.set_tag("Sweaty_God", "cheater")
    assert replay(cfg, db).captures == [("Sweaty_God", "cheater")]


def test_report_uses_current_game(cfg, db):
    tr = replay(cfg, db)
    tr.report("PvPmaster", "movement")
    tr.report("PvPmaster", "movement")               # same game: still one
    assert db.trust("PvPmaster")[3] == 1
    tr.reset_game()
    tr.game_id = "another-game"
    tr.report("PvPmaster", "movement")
    assert db.trust("PvPmaster")[0] == 2


# -- community trust ------------------------------------------------------------------
def test_community_level_wins_when_higher(cfg, db):
    tr = replay(cfg, db)
    db.add_report("PvPmaster", "movement", "g1")                       # local: yellow
    tr.community["pvpmaster"] = {"name": "PvPmaster", "level": 3, "reporters": 6,
                                 "reasons": {"combat": 5, "movement": 1}, "main": "combat"}
    level, reason, local, com = tr.combined_trust("PvPmaster")
    assert (level, reason, local) == (3, "combat", 1) and com["reporters"] == 6
    row = next(r for r in tr.rows() if r["name"] == "PvPmaster")
    assert row["trust"] == 3 and row["trust_reason"] == "combat"


def test_local_level_wins_when_higher(cfg, db):
    tr = replay(cfg, db)
    for g in ("g1", "g2", "g3"):
        db.add_report("PvPmaster", "movement", g)                      # local: red
    tr.community["pvpmaster"] = {"name": "PvPmaster", "level": 1, "reporters": 1,
                                 "reasons": {"combat": 1}, "main": "combat"}
    assert tr.combined_trust("PvPmaster")[:2] == (3, "movement")


def test_community_data_triggers_late_alert(cfg, db):
    all_lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    lines = all_lines[:next(i for i, l in enumerate(all_lines) if "game has started" in l)]
    tr = mo.Tracker(cfg, db)
    for line in lines:                                                 # waiting room only
        tr.feed(line)
    tr.alerts.clear()
    tr.community["inconnu_42"] = {"name": "Inconnu_42", "level": 2, "reporters": 3,
                                  "reasons": {"movement": 3}, "main": "movement"}
    tr.recheck_alerts()
    assert ("Inconnu_42", ("trust", (2, "movement"))) in tr.alerts


def test_community_client_cache():
    c = mo.CommunityClient()
    c.set_url("http://example.invalid/")
    assert c.url == "http://example.invalid"
    c.cache["a"] = (mo.time.time(), {})
    assert c.wanted(["A", "B"], refresh=120) == ["B"]


# -- log formats ------------------------------------------------------------------------
def test_multiline_stat_message(cfg, db, tmp_path):
    """Recent versions log a multi-line chat message as one entry: only the first line has [CHAT]."""
    log = tmp_path / "latest.log"
    log.write_text(
        "[02:50:00] [Render thread/INFO]: [System] [CHAT] §aYou can see any player's §estatistics\n"
        "§aby typing §e/stat [username] §ain game lobby.\n"
        "§eStatistics §cBedWars §7- yoelMC\n"
        "§6➥ Kills: §e3,983 §7(#30,905)\n"
        "§6➥ Deaths: §e19,740 §7(#353)\n"
        "§6➥ Final Kills: §e1,247 §7(#15,943)\n"
        "§6➥ Final Deaths: §e2,594 §7(#157)\n"
        "§6➥ Games: §e5,280 §7(#731)\n"
        "§6➥ Wins: §e388 §7(#14,542)\n"
        "§6➥ Broken Beds: §e1,261 §7(#17,469)\n"
        "§6➥ Time Played: §e28 d 17 h 0 min 11 sec §7(#259)\n"
        "[02:50:01] [Render thread/INFO]: Some other log line\n",
        encoding="utf-8")
    tr = replay(cfg, db, log)
    st = db.get("yoelMC")
    assert st and st["finals"] == 1247 and st["time_sec"] == 28 * 86400 + 17 * 3600 + 11
    assert tr.saved == ["yoelMC"]


def test_non_chat_lines_are_not_treated_as_chat(cfg, db, tmp_path):
    log = tmp_path / "latest.log"
    log.write_text(
        "[02:50:00] [Render thread/INFO]: [CHAT] hello\n"
        "[02:50:01] [Render thread/INFO]: Statistics BedWars - Faker\n"
        "Kills: 5\nDeaths: 5\nFinal Kills: 5\nFinal Deaths: 5\n",
        encoding="utf-8")
    replay(cfg, db, log)
    assert db.get("Faker") is None


def test_header_variants(cfg, db):
    tr = mo.Tracker(cfg, db)
    for header in ("Statistics BedWars - Abc_1", "Statistics BedWars » Abc_1", "STATISTICS BEDWARS: Abc_1"):
        assert tr.match("stat_header", header).group("player") == "Abc_1"


# -- finding the game log --------------------------------------------------------------
def _log(path, text="[10:00:00] [Client thread/INFO]: Setting user: xNzsqh_\n", age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    t = mo.time.time() - age
    mo.os.utime(path, (t, t))
    return path


def test_finds_logs_of_many_launchers(tmp_path):
    home, appdata = tmp_path / "home", tmp_path / "home/AppData/Roaming"
    vanilla = _log(appdata / ".minecraft/logs/latest.log", age=300)
    badlion = _log(appdata / ".minecraft/logs/blclient/minecraft/latest.log", age=200)
    lunar = _log(home / ".lunarclient/offline/multiver/logs/latest.log", age=10)
    prism = _log(appdata / "PrismLauncher/instances/1.8.9/.minecraft/logs/latest.log", age=400)
    curse = _log(home / "curseforge/minecraft/Instances/BW/logs/latest.log", age=500)
    _log(home / ".lunarclient/logs/latest.log", "launcher started\nupdating assets\n", age=1)   # launcher log
    _log(appdata / ".minecraft/assets/logs/latest.log", age=0)                                 # skipped folder
    found = mo.candidate_logs(home=home, appdata=appdata)
    assert found == [lunar, badlion, vanilla, prism, curse]   # newest first, launcher log ignored
    assert mo.find_log(home=home, appdata=appdata) == lunar
    assert [mo.launcher_label(p) for p in found] == ["Lunar Client", "Badlion", "Minecraft", "Prism Launcher", "CurseForge"]


def test_modern_log_format_is_read(cfg, db, tmp_path):
    log = tmp_path / "latest.log"
    log.write_text(
        "[10:00:00] [Render thread/INFO]: Setting user: xNzsqh_\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] Statistics BedWars - Modern_1\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Kills: 10 (#1)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Deaths: 5 (#2)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Final Kills: 4 (#3)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Final Deaths: 2 (#4)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Games: 9 (#5)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Wins: 3 (#6)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Broken Beds: 1 (#7)\n"
        "[10:00:05] [Render thread/INFO]: [System] [CHAT] ➥ Time Played: 1 h 2 min 3 sec (#8)\n",
        encoding="utf-8")
    tr = replay(cfg, db, log)
    assert tr.username == "xNzsqh_" and db.get("Modern_1")["finals"] == 4


# -- sharing with the community server ---------------------------------------------------
def test_seen_players_go_to_outbox(cfg, db):
    tr = replay(cfg, db)
    assert tr.seen_outbox == {"yoelMC", "Sweaty_God", "NoobDu93", "Inconnu_42", "PvPmaster"}   # not you


def test_wanted_players_join_the_queue(cfg, db):
    tr = replay(cfg, db)
    tr.wanted = ["Stranger1", "yoelMC", "PvPmaster", "xNzsqh_"]
    q = tr.lookup_queue()
    assert q[:2] == ["PvPmaster", "Inconnu_42"] or set(q[:2]) == {"PvPmaster", "Inconnu_42"}
    assert "Stranger1" in q and "yoelMC" not in q and q.count("PvPmaster") == 1 and "xNzsqh_" not in q
    cfg["help_wanted"] = False
    assert "Stranger1" not in tr.lookup_queue()


def test_merge_shared_stats(db):
    shared = {"name": "Friendly", "shared": {"display": "Friendly", "updated": 2000.0, "ranks": {"wins": 5},
                                             "stats": {k: 7 for k in mo.STAT_KEYS}}}
    assert mo.merge_shared_stats(db, shared) is True
    assert db.get("friendly")["wins"] == 7 and db.get("friendly")["updated"] == 2000.0
    shared["shared"]["updated"] = 1000.0            # older than what we have: ignored
    shared["shared"]["stats"]["wins"] = 99
    assert mo.merge_shared_stats(db, shared) is False and db.get("Friendly")["wins"] == 7
    assert mo.merge_shared_stats(db, {"name": "X1", "shared": None}) is False


# -- kill messages ----------------------------------------------------------------------
@pytest.mark.parametrize("line, victim, killer", [
    ("OG_BISHNOI was knocked into the void by eskii111.", "OG_BISHNOI", "eskii111"),
    ("eskii111 was knocked into the void by OG_BISHNOI.", "eskii111", "OG_BISHNOI"),
    ("✦ Steve was killed by Alex. FINAL KILL!", "Steve", "Alex"),
    ("[R] Steve was shot by [B] Alex!", "Steve", "Alex"),
    ("Steve was thrown off a cliff by Alex_99", "Steve", "Alex_99"),
    ("Steve was struck down by Alex", "Steve", "Alex"),
    ("Steve got rekt by Alex", "Steve", "Alex"),
    ("Steve a été tué par Alex.", "Steve", "Alex"),
    ("Steve fell into the void.", "Steve", None),
    ("Steve died.", "Steve", None),
])
def test_kill_messages(cfg, db, line, victim, killer):
    m = mo.Tracker(cfg, db).match("kill", line)
    assert m and m.group("victim") == victim and m.groupdict().get("killer") == killer


@pytest.mark.parametrize("line", [
    "Bed was destroyed by Sweaty_God",          # a bed, not a player
    "Steve: Alex was killed by me lol",         # player chat
    "Statistics BedWars - Steve",
])
def test_not_kill_messages(cfg, db, line):
    assert mo.Tracker(cfg, db).match("kill", line) is None


def test_bed_line_is_not_a_kill(cfg, db):
    tr = mo.Tracker(cfg, db)
    tr.handle_chat("BED DESTRUCTION > Green Bed was destroyed by Sweaty_God!")
    assert tr.game["sweaty_god"]["beds"] == 1 and tr.game["sweaty_god"]["kills"] == 0
    assert "bed" not in tr.game and "green" not in tr.game


# -- the real MineBerry format (anonymised excerpt of a Lunar Client 1.8.9 log) -----------
MB = Path(__file__).with_name("mineberry.log")


def test_mineberry_game(cfg, db):
    tr = replay(cfg, db, MB)
    assert tr.username == "xNzsqh_" and tr.session["games"] == 1
    assert tr.session["kills"] == 2 and tr.session["beds"] == 1 and tr.session["deaths"] == 1
    assert db.get("Rich_Guy")["their_kills"] == 1 and db.get("Player_One")["my_kills"] == 1
    assert {"player_one", "rich_guy", "late_joiner"} <= set(tr.game) and "leaver_x" not in tr.game
    assert tr.game["late_joiner"]["dead"] and tr.game_ended


def test_mineberry_player_list_and_session_from_stat(cfg, db):
    tr = replay(cfg, db, MB)
    assert {"Lobby_A", "Lobby_B", "Lobby_C"} <= tr.seen_outbox and tr.listed == [4]
    assert db.get("Lobby_B")["seen_count"] == 1
    s = tr.session_view()   # finals and wins come from the two /stat
    assert s["from_stat"] and s["finals"] == 2 and s["wins"] == 1 and s["kills"] == 2


@pytest.mark.parametrize("line, player, count", [
    ("BedWars ? [Player] ZonG_1 has joined 11/16", "ZonG_1", "11"),
    ("BedWars ➥ [DIAMOND] Streyll has joined 15/16", "Streyll", "15"),
    ("BedWars ? TaufanSolar has joined", "TaufanSolar", None),
    ("Steve has joined (3/8)!", "Steve", "3"),
])
def test_mineberry_joins(cfg, db, line, player, count):
    m = mo.Tracker(cfg, db).match("join", line)
    assert m.group("player") == player and m.group("count") == count


def test_mineberry_chat_is_not_a_player_list(cfg, db):
    tr = mo.Tracker(cfg, db)
    assert tr.match("player_list", "hello, how are you") is None
    assert tr.match("player_list", "Alex_1, Steve_2") is not None
