# ⚙️ Configuration

`config.json` is created next to the program on first launch. You can edit it with any text editor, **with the overlay closed** (it rewrites its settings when it exits).

## General settings

| Key | Default | Purpose |
|---|---|---|
| `log_path` | `""` | Path to `latest.log`. Empty = auto-detect. |
| `username` | `""` | Your username. Empty = read from the log (`Setting user: …`). |
| `language` | `""` | Interface language: `"en"`, `"fr"` or `"ru"`. Empty = system language. Also changeable with the flag button. |
| `theme` | `"dark"` | `dark`, `midnight`, `berry`, `oled` or `glass`. Also in ⚙ → Theme. |
| `opacity` | `0.92` | Window opacity (0.3 to 1). |
| `window` | `{x, y, w, h}` | Position and size, remembered on close. |
| `stale_days` | `7` | After this many days, a player goes back into the `/stat` queue. |
| `capture_chat` | `true` | Copies chat to `chat_capture.txt` (useful for calibration). |
| `hidden_columns` | `["kdr"]` | Columns to hide: `trust`, `fkdr`, `wlr`, `kdr`, `kills`, `finals`, `wins`, `games`, `met`, `game`. Also by right-clicking the column titles. |
| `alert_fkdr` | `3.0` | Alert when a player with at least this FKDR joins. `0` turns FKDR alerts off. |
| `alert_sound` | `true` | Play a sound with alerts. |
| `game_click_through` | `true` | While Minecraft is the active window, clicks go through the overlay (hold Ctrl over it to use it). Windows. |
| `auto_hide` | `false` | Hide the overlay when Minecraft isn't the active window (Windows). |
| `game_window_keywords` | `["Minecraft", "Lunar Client", "Badlion", "Feather", "LabyMod"]` | Window title words that count as "the game" for `auto_hide`. Add yours if your launcher has another title. |
| `hotkeys` | `{"toggle": "Insert", "click_through": "Home", "screenshot": "End"}` | Global shortcuts (Windows). Examples: `"F10"`, `"Ctrl+Shift+O"`, `"Alt+Numpad1"`. Restart the overlay after a change. |
| `auto_screenshot` | `true` | Capture your screen when an orange / red suspect kills you. |
| `report_expire_days` | `30` | Reports older than this no longer count towards the trust level. |
| `community_api` | `""` | Address of a community trust server, e.g. `"http://1.2.3.4:25571"`. Also in ⚙ → Community database. See [bot.md](bot.md). |
| `community_refresh` | `300` | Seconds before a player's community data (trust + shared stats) is fetched again, and between two refreshes of the wanted list. |
| `community_share` | `true` | Send your `/stat` results and the players you meet in games to the community server. |
| `help_wanted` | `true` | Add players the community is looking for to your `/stat` queue. |
| `client_id` | random | Anonymous id of your overlay for the community server (counts confirmations). Created on first launch. |
| `check_updates` | `true` | Check GitHub for a new version on launch. |
| `team_color_ignore` | `["7", "f", "r"]` | Minecraft colour codes that are not team colours (grey, white, reset). |

## Colours

```json
"fkdr_colors": [
  [0.0, "#9aa0a6"],
  [0.5, "#e8eaed"],
  [1.0, "#fdd663"],
  [2.0, "#f6a04d"],
  [4.0, "#f28b82"],
  [8.0, "#c58af9"]
]
```

Each pair is `[FKDR threshold, colour]`. The last colour whose threshold is reached wins.

## Server messages (`patterns`)

The rules that recognise chat messages are Python [regular expressions](https://regex101.com/). They are **not** written to `config.json` by default: only add the ones you want to replace, and everything else keeps the built-in values.

| Key | Expected named groups | Example message |
|---|---|---|
| `stat_header` | `player` | `Statistics BedWars - yoelMC` |
| `join` | `player`, optional `count`, `max` | `yoelMC has joined (3/8)!` |
| `quit` | `player` | `yoelMC has quit!` |
| `game_start` | — | `The game has started!` |
| `kill` | `victim`, optional `killer` | `A was killed by B.` |
| `final_marker` | — | `FINAL KILL!` (searched for in the kill line) |
| `bed` | `player` | `BED DESTRUCTION > Red Bed was destroyed by B!` |
| `game_end` | — | `Victory!` |
| `win` | — | a message that only shows up when **you** win |

The built-in rules already include English, French and Russian variants of each message (Russian ones are guesses until calibrated).

Example that only replaces the join rule:

```json
{
  "patterns": {
    "join": ["^(?P<player>[A-Za-z0-9_]{2,16}) joined the game \\((?P<count>\\d+)/(?P<max>\\d+)\\)"]
  }
}
```

> [!TIP]
> In a JSON file, every `\` in a regex must be written as `\\`.

Minecraft colour codes (`§a`, `§l`…) are stripped before parsing, so you don't need to account for them.

## Tags

| Tag | Icon | Triggers an alert |
|---|---|---|
| Friend | ★ | no |
| Dangerous | ⚠ | yes |
| Cheater | ☠ | yes |
| Teamer | ⚑ | yes |

## Trust levels

| Level | Reports in different games (last `report_expire_days`) |
|---|---|
| Green | 0 |
| Yellow | 1 |
| Orange | 2 (alert + automatic screenshot) |
| Red | 3 or more |

## Generated files

| File | Contents |
|---|---|
| `stats.db` | SQLite database: players (stats, leaderboard ranks, last update, times met, kills between you, tag, note), the history of every `/stat` result and your cheat reports |
| `chat_capture.txt` | Timestamped chat, without colour codes |
| `screenshots/` | Evidence screenshots, named `date_time_player_reason.png` |
