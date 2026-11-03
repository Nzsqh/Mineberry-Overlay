# Changelog

## [0.6.0] - 2026-11-03

Calibrated on a real MineBerry session (Lunar Client 1.8.9).

### Fixed
- Kills, joins and leaves were missed: MineBerry starts every game message with `BedWars ➥` (written `BedWars ?` in some logs) and a rank like `[Player]`.
- Joins without parentheses (`has joined 11/16`) or without a count are recognised.

### Added
- Game start (`Only the strongest team will win!`) and end (`Game will reset in…`, `The … team won!`) messages.
- Player lists (`Name1, Name2, …`, e.g. from `/list`) add every name to your `/stat` queue and the community's.
- Session finals, final deaths and wins come from the difference between your first and latest `/stat` of the session (MineBerry doesn't show final kills or your team in the chat), marked 📊.

## [0.5.2] - 2026-11-03

### Fixed
- Kill messages are recognised whatever their wording ("<victim> was … by <killer>": killed, shot, knocked into the void, thrown off a cliff…) and with symbols or team tags in front.
- Bed messages are checked before kills, so "Bed was destroyed by X" is never counted as a kill.

### Added
- **⚙ → Open the folder with chat_capture.txt**, to share chat lines for calibration.

## [0.5.1] - 2026-11-03

### Fixed
- Clicking in Minecraft could hit the overlay (the game parks the hidden cursor in the middle of its window), which took the focus and released the mouse. While Minecraft is the active window, clicks now go through the overlay; hold **Ctrl** over it to use it.
- Showing the overlay no longer takes the focus away from the game.

### Added
- Setting **⚙ → Let clicks through while I play** (on by default, Windows).
- Feather and LabyMod window titles are recognised as the game.

## [0.5.0] - 2026-11-03

### Added
- **Kills** column (total kills from `/stat`).
- Community sharing: your `/stat` results and the players you meet in games are sent to the community server, and the stats others found are added to your database automatically, every 5 minutes.
- Community *wanted* list: players seen in games with no fresh stats are added to everyone's `/stat` queue.
- Settings to turn sharing and the wanted list off.
- Server: `POST /api/stats`, `POST /api/seen`, `GET /api/wanted`, shared stats in `/api/trust`; stats are refused if lower than the stored ones and count confirmations from different overlays; rate limit per IP.
- Bot: `/stats`, `/wanted` and `/mod clearstats`.

## [0.4.4] - 2026-11-03

### Added
- The game log is found for every version (1.8 → latest) and many launchers: Minecraft / Forge / LabyMod, TLauncher, Lunar Client, Badlion, Feather, Prism, MultiMC, CurseForge, Modrinth, ATLauncher, GDLauncher.
- Automatic mode follows the game you launch, even if you change launcher or version.
- **⚙ → Game log** lists every log found, with its launcher and when it was last written.

### Fixed
- A launcher's own log (with no chat) could be picked instead of the game log.

## [0.4.3] - 2026-11-03

### Fixed
- `/stat` results were ignored on recent game versions, which log a multi-line chat message as one entry (only its first line carries `[CHAT]`).
- Your username stayed unknown when the overlay was started after the game.

### Added
- Notification when a `/stat` result is saved.
- Hover the green / red dot to see which log file is read and how many chat lines were seen.

## [0.4.2] - 2026-11-03

### Added
- Tray icon next to the clock (show / hide, click-through, quit), always reachable.
- While click-through is on, **hold Ctrl over the overlay** to use it again until the mouse leaves it.
- The header shows 👻 when click-through is on.

### Fixed
- You could get stuck in click-through mode when the shortcut didn't work.
- Turning click-through on or off no longer makes the window flicker on Windows.

## [0.4.1] - 2026-11-03

### Added
- App icon (pixel cherry) in the taskbar, the window and the `.exe`.
- **–** button minimizes the overlay to the taskbar; the `Insert` shortcut restores it.

### Fixed
- The overlay now has its own taskbar button (it was a hidden tool window).
- Collapsing the table (▴ / ▾) now shrinks the window to the header bar, without an empty area.

## [0.4.0] - 2026-11-03

### Added
- Community trust server in `bot/`: a Discord bot (`/report`, `/trust`, `/unreport`, `/mod reports|clear|block|unblock`) and a read-only web API, in one Python program.
- Trust levels counted on distinct reporters, with cooldown, daily limit, minimum account age, expiry and moderator tools.
- Overlay setting **⚙ → Community database**: the Trust column, alerts and screenshots use the worst of your reports and the community level.
- Setup guide for the bot and SparkedHost in `docs/bot.md`.

## [0.3.0] - 2026-11-03

### Added
- Cheat reports (Movement, Combat, Other) from a right-click or the player card, one per player per game.
- Trust level per player (green, yellow, orange, red) in a new *Trust* column, with reports expiring after 30 days.
- Alert when an orange or red player joins.
- Evidence screenshots of your own screen: automatic when a suspect kills you, manual with `End`, saved in `screenshots/`.

### Changed
- Notifications now stack (3 max) instead of replacing each other.
- Wider default window; the KDR column is hidden by default.

## [0.2.0] - 2026-11-03

### Added
- Interface available in English, French and Russian, switched from a flag button in the top bar (remembered in `config.json`, defaults to the system language, `--lang` option).
- Russian variants of the in-game message rules.
- Player tags (friend, dangerous, cheater, teamer) and personal notes, from a right-click on a player.
- Alerts (banner + sound) when a player above an FKDR threshold or with an alert tag joins.
- Encounter history: games shared, kills and finals between you and each player.
- Team detection from the colour of names, table grouped by team.
- Player card on double-click: stats with ranks, encounters, tag and note.
- Progression chart from your own `/stat` history.
- Import a friend's `stats.db` (newest stats win, your tags and notes are kept).
- Global shortcuts on Windows: show / hide (`Insert`) and click-through (`Home`).
- Click-through mode and auto-hide when Minecraft isn't focused.
- Five themes and a column picker.
- Update notice when a new release is published on GitHub.
- Automated tests (pytest) running on GitHub Actions for Linux and Windows.

### Changed
- `stats.db` gains new columns and a `history` table; older databases are migrated automatically.

## [0.1.0] - 2026-11-03

First release.

### Added
- Transparent, always-on-top overlay: draggable, resizable, compact mode, adjustable opacity.
- `latest.log` auto-detection (Minecraft, TLauncher, Lunar Client, Badlion).
- `/stat` result parsing (kills, deaths, finals, final deaths, games, wins, beds, time played, ranks).
- Local SQLite database `stats.db`.
- FKDR, WLR and KDR with colour coding.
- Lobby `/stat` queue with copy to clipboard.
- In-game tracking (kills, final kills, beds) and session stats.
- Chat capture to `chat_capture.txt` for calibration.
- Configurable message rules in `config.json`.
- Automatic Windows `.exe` build with GitHub Actions.
