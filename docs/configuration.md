# ⚙️ Configuration

`config.json` is created next to the program on first launch. You can edit it with any text editor, **with the overlay closed** (it rewrites its settings when it exits).

## General settings

| Key | Default | Purpose |
|---|---|---|
| `log_path` | `""` | Path to `latest.log`. Empty = auto-detect. |
| `username` | `""` | Your username. Empty = read from the log (`Setting user: …`). |
| `language` | `""` | Interface language: `"en"`, `"fr"` or `"ru"`. Empty = system language. Also changeable with the flag button. |
| `opacity` | `0.92` | Window opacity (0.3 to 1). |
| `window` | `{x, y, w, h}` | Position and size, remembered on close. |
| `stale_days` | `7` | After this many days, a player goes back into the `/stat` queue. |
| `capture_chat` | `true` | Copies chat to `chat_capture.txt` (useful for calibration). |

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

## Generated files

| File | Contents |
|---|---|
| `stats.db` | SQLite database of players (stats, leaderboard ranks, last update, times encountered) |
| `chat_capture.txt` | Timestamped chat, without colour codes |
