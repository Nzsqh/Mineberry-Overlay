# 🧪 Calibrating in-game messages

MineBerry doesn't document its chat messages. For the overlay to recognise the players in your game, it needs the **exact** text of those messages.

## What to collect

1. Run the overlay (with `capture_chat` set to `true`, the default).
2. Play **one full** BedWars game: waiting room, start, a few kills, a final kill, a broken bed, the end.
3. Go back to the lobby and `/stat` someone.
4. Open `chat_capture.txt` in the overlay's folder.

## What we're looking for

| Moment | Example of what we need |
|---|---|
| A player joins the waiting room | `Name has joined (3/8)` |
| A player leaves | `Name has quit` |
| Game start | `The game has started` |
| Regular kill | `A was killed by B` |
| Void death, fall… | `A fell into the void` |
| Final kill | `… FINAL KILL!` |
| Bed broken | `Red Bed was destroyed by B` |
| Victory / end | `Victory!` |

## Sharing

Open an [issue](../../../issues/new/choose) using the **Calibration** template and paste the relevant lines.

> [!WARNING]
> Remove private messages and anything you don't want to make public before sharing the file.

## Testing a rule yourself

1. Paste a line from the file into [regex101.com](https://regex101.com/) with the **Python** flavour selected.
2. Tweak the regex until it matches the line and fills the right groups (`player`, `victim`, `killer`…).
3. Add it to `config.json` (see [configuration.md](configuration.md#server-messages-patterns)).
4. Replay an old log to check: `python mineberry_overlay.py --log path/to/latest.log --replay`
