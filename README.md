<div align="center">

# MineBerry BedWars Overlay

**Your opponents' BedWars stats, right on top of your game, on [MineBerry](https://mineberry.org).**

[![Tests](https://github.com/Nzsqh/Mineberry-Overlay/actions/workflows/tests.yml/badge.svg)](https://github.com/Nzsqh/Mineberry-Overlay/actions/workflows/tests.yml)

<img src="assets/preview.png" alt="Overlay preview" width="560">

</div>

MineBerry has no public API and `/stat` only works in the lobby, so the usual Hypixel overlays don't work there. This one just reads Minecraft's log file: every `/stat` you (or the community) run gets saved to a local database, and the next time you meet those players their stats show up in the overlay.

What it does:

- lists everyone in your game by team, with FKDR, WLR, KDR, finals, wins, coloured from grey to purple
- tracks kills, finals and beds live, and your own session stats
- queues the `/stat` commands to type in the lobby (one click copies the next one)
- cheat reports with a trust level per player, alerts when a suspect joins, automatic screenshots when one kills you
- optional community server + Discord bot so everyone shares reports and stats
- tags, notes, encounter history, a player card on double-click, your FKDR/WLR progression
- finds the log for any version and launcher (vanilla, Forge, Lunar, Badlion, LabyMod, Prism…)
- English, French, Russian; a few themes; global hotkeys and click-through on Windows

## Installation

### Option 1: the executable (easiest)

Download `MineBerryOverlay.exe` from the **[Releases](../../releases)** tab and run it. That's it.

### Option 2: from source

1. Install [Python 3.10+](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"**.
2. Download the project (**Code → Download ZIP**) and unzip it.
3. Double-click **`Start.bat`**.

<details>
<summary>From the command line</summary>

```bash
git clone https://github.com/Nzsqh/Mineberry-Overlay.git
cd Mineberry-Overlay
pip install -r requirements.txt
python mineberry_overlay.py
```

Options: `--log PATH` to force a log file, `--lang en|fr|ru` to set the language, `--replay` to re-read the whole log from the start (handy for testing).
</details>

## Usage

> [!IMPORTANT]
> Run Minecraft in **windowed** or **borderless fullscreen** mode. Nothing can be drawn over the game in exclusive fullscreen.

```
 In game                            In the lobby
 ───────                            ────────────
 The overlay records every    ───►  "Copy /stat Name"
 player who joins or dies            T → Ctrl+V → Enter
                                            │
 Next game: stats shown         ◄───  Result read from the log
 instantly                            and saved to stats.db
```

| Control | Action |
|---|---|
| Click and drag | Move the overlay |
| **Double-click** a player | Open their player card |
| **Right-click** a player | Report them, tag them, open their card, copy `/stat` |
| **Right-click** the column titles | Show / hide columns |
| ⚙ | Settings: theme, columns, alerts, click-through, auto-hide, progression, import, updates |
| `Insert` *(Windows)* | Show / hide the overlay from anywhere |
| `Home` *(Windows)* | Turn click-through on / off |
| `End` *(Windows)* | Take an evidence screenshot |
| Bottom-right corner | Resize |
| `▴` / `▾` | Collapse the table to the header bar |
| `–` | Minimize to the taskbar |
| Flag 🇬🇧 🇫🇷 🇷🇺 | Change the interface language |
| 📂 | Pick `latest.log` manually |
| Slider | Opacity |
| ● green / red | Log found / not found |

### Cheat reports and trust level

Right-click a player → **🚨 Report cheating**, then pick a reason:

| Reason | Covers |
|---|---|
| 🏃 Movement | scaffold, fly, speed, no-fall… |
| ⚔ Combat | reach, autoclick, killaura, aim… |
| ❔ Other | anything else |

Each player has a **trust level** in the *Trust* column, based on how many different games they were reported in during the last 30 days:

| Level | Reports | What happens |
|---|---|---|
| 🟢 Green | 0 | nothing |
| 🟡 Yellow | 1 | shown in the table |
| 🟠 Orange | 2 | alert when they join, automatic screenshot if they kill you |
| 🔴 Red | 3+ | same, with the main reason shown |

You can only report a player once per game (reporting again just changes the reason), and **Remove my reports** undoes everything. These reports stay on your PC.

### Community database

With a community server, everyone shares the same trust levels: players report cheaters on Discord with `/report`, and every overlay connected to the server shows the result.

<img src="assets/community.png" alt="Community trust levels in the overlay" width="560">

In the overlay: **⚙ → Community database…** → paste the server address. Then:

- the *Trust* column shows the worst of your own reports and the community level (hover it for details);
- your `/stat` results and the players you meet in games are shared, and the stats found by others land in **your** database automatically (refreshed every 5 minutes) — the screenshot above comes from an overlay that never typed `/stat`;
- players the community is missing are added to your *to look up* queue, so lobbies fill the database quickly.

Both can be turned off in ⚙. Shared stats can only go up (a fake can't lower someone's numbers) and moderators can delete them with `/mod clearstats`.

To run your own server and Discord bot: **[docs/bot.md](docs/bot.md)**.

> [!NOTE]
> A report is a **suspicion**, not proof. Only MineBerry staff can ban someone: use the screenshots below to file an official report on the [MineBerry Discord](https://discord.gg/38BpaBT) (*Player report* forum).

### Evidence screenshots

The overlay can only capture **your own screen**, never another player's. It saves a PNG in the `screenshots` folder:

- **automatically** when an orange or red suspect (or a ☠ cheater-tagged player) kills you (turn off in ⚙),
- **manually** with `End` (Windows), named after the most suspicious player in your game.

Open the folder from **⚙ → Open screenshots folder**.

### Tags, notes and player cards

Right-click a player to give them a tag, or double-click to open their card: stats with leaderboard ranks, trust level and report buttons, how many times you met, kills between you two, and a free note. Tagged players show their icon in the table, and **⚠ / ☠ / ⚑** players trigger an alert when they join your game.

<img src="assets/features.png" alt="Player card and progression chart" width="100%">

### Alerts

When someone with an FKDR at or above your threshold (3 by default) or a ⚠ / ☠ / ⚑ tag joins the waiting room, a banner appears at the top of the overlay with a sound. Change the threshold or turn sounds off in ⚙.

### Your progression

`/stat` yourself in the lobby after each session (the queue reminds you twice a day). Every result is a point on the chart in **⚙ → My progression**.

### Sharing a database

Your friend sends you their `stats.db`, you pick **⚙ → Import a friend's database**. For each player the most recent stats are kept, and your own tags, notes and encounters are never touched.

### Shortcuts, click-through and auto-hide *(Windows)*

While Minecraft is the active window, **your clicks always go through the overlay**, so it never steals the mouse from the game. To use the overlay in game, **hold Ctrl** over it (or alt-tab). This can be turned off in ⚙.

- `Insert` shows or hides the overlay, even while you're in game.
- `Home` toggles **click-through**: the overlay stays visible but your clicks go to the game behind it. To click the overlay again, **hold Ctrl over it**, press `Home`, or use the **tray icon** next to the clock.
- **⚙ → Hide when Minecraft isn't focused** hides the overlay as soon as you alt-tab.

Both keys can be changed in `config.json` (`hotkeys`).

### Languages

Click the flag in the top bar to switch between **English**, **Français** and **Русский**. The choice is remembered. On first launch, the overlay follows your system language.

<img src="assets/languages.png" alt="French and Russian interface, language menu" width="100%">

### Reading the table

- **Name and FKDR colour**: ![](https://img.shields.io/badge/<0.5-9aa0a6) ![](https://img.shields.io/badge/<1-e8eaed) ![](https://img.shields.io/badge/<2-fdd663) ![](https://img.shields.io/badge/<4-f6a04d) ![](https://img.shields.io/badge/<8-f28b82) ![](https://img.shields.io/badge/8+-c58af9)
- **`?`**: player not in your database yet, `/stat` them in the lobby.
- **~~✝ Name~~**: eliminated (final kill).
- **Game**: kills `k`, finals `f` and beds 🛏 in the current game.
- **Trust**: 🟢 🟡 🟠 🔴 report level, with the main reason (🏃 movement, ⚔ combat, ❔ other). Hover it for details.
- **Met**: how many games you've shared with this player.
- **Coloured square**: the player's team (from the colour of their name in kill messages).
- **★ ⚠ ☠ ⚑**: your tags. Hover a name to see your note and your kill history with them.

## Configuration

Everything lives in `config.json`, created on first launch. Details in **[docs/configuration.md](docs/configuration.md)**.

## Status

| Part | State |
|---|---|
| Reading `/stat` | matches the real server format |
| Stats database, overlay, session | works |
| Tags, notes, cards, reports, screenshots, progression, merge, themes | works |
| In-game messages (joins, kills, beds) and team colours | guessed formats, not confirmed yet |

MineBerry's in-game messages aren't all known yet. The overlay saves chat to `chat_capture.txt` so they can be calibrated: **[docs/calibration.md](docs/calibration.md)** explains how to help.

## Roadmap

- [ ] Calibrate in-game messages and team colours against real logs
- [x] Team and colour detection
- [x] Merge `stats.db` databases between friends
- [x] Global hotkey to show / hide
- [x] Player blacklist / whitelist with notes
- [x] Local cheat reports with trust levels and evidence screenshots
- [x] Community trust database + Discord bot (`/report` command)
- [ ] Shortcut editor in the settings menu

## FAQ

<details>
<summary><b>Can I get banned for this?</b></summary>

The overlay **doesn't touch the game**: no mod, no injection, no commands sent automatically. It only reads a text file that Minecraft writes itself. That said, every server has its own rules: if in doubt, ask the staff on the [MineBerry Discord](https://discord.gg/38BpaBT).
</details>

<details>
<summary><b>Click-through is on and I can't click the overlay anymore</b></summary>

Hold **Ctrl** over the overlay: it becomes clickable again until your mouse leaves it. You can also press `Home`, or right-click the 🍒 **tray icon** next to the clock → *Click-through*. Click-through is never kept between launches.
</details>

<details>
<summary><b>The shortcuts don't work</b></summary>

Another app may already use `Insert` or `Home`. Change them in `config.json`, e.g. `"hotkeys": {"toggle": "Ctrl+Shift+O", "click_through": "F10"}`, then restart the overlay.
</details>

<details>
<summary><b>Why aren't stats fetched in the waiting room?</b></summary>

`/stat` only works in the lobby. The overlay shows what it already knows about each player, so run your `/stat` lookups between games to fill your database.
</details>

<details>
<summary><b>The dot is red / <code>/stat</code> does nothing</b></summary>

Hover the dot: it shows which log file is read and how many chat lines were seen. If it's not your game's log, open **⚙ → Game log** and pick the right one (each log shows its launcher and when it was last written), or **Choose a file…** to point to the `latest.log` in the `logs` folder of your Minecraft instance. **Automatic** follows whichever game is running.
</details>

<details>
<summary><b>How do I share my database with friends?</b></summary>

Send them your `stats.db` file; they import it with **⚙ → Import a friend's database**.
</details>

## Contributing

Issues and PRs are welcome. What helps most right now is sending `chat_capture.txt` excerpts so the in-game messages can be calibrated ([docs/calibration.md](docs/calibration.md)). Run `python -m pytest tests` before opening a PR.

## License

[MIT](LICENSE). Fan project, **not affiliated with MineBerry**, Mojang or Microsoft.
