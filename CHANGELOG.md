# Changelog

## [Unreleased]

### Added
- Interface available in English, French and Russian, switched from a flag button in the top bar (remembered in `config.json`, defaults to the system language, `--lang` option).
- Russian variants of the in-game message rules.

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
