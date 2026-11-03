# 🤖 Community bot and trust server

The `bot/` folder contains **one Python program** that runs two things:

- a **Discord bot** where players report cheaters with `/report`,
- a small **read-only web API** the overlay reads trust levels from.

```
 Discord                          Your host (e.g. SparkedHost)              Players' overlays
 ───────                          ─────────────────────────────             ─────────────────
 /report PvPmaster Combat  ───►   bot.py ──► trust.db ──► GET /api/trust  ◄───  every ~2 min
 (with a screenshot)              (counts distinct reporters)                    🟢 🟡 🟠 🔴
```

Reports are only made through Discord, so every reporter is a real Discord account. The overlay never sends anything: it has no key, no password, and can't be used to spam reports.

## How the trust level works

| Level | Distinct reporters in the last 30 days (default) |
|---|---|
| 🟢 Green | 0 |
| 🟡 Yellow | 1–2 |
| 🟠 Orange | 3–4 |
| 🔴 Red | 5+ |

Anti-abuse rules:
- one person reporting the same player many times still counts **once**; within 24 h a new report only updates the previous one,
- Discord accounts younger than 7 days can't report,
- 15 reports per person per day at most,
- moderators can delete reports, and block a member (which deletes all their reports),
- reports expire after 30 days.

All of these numbers are in `config.json`.

## Commands

| Command | Who | What it does |
|---|---|---|
| `/report player reason [proof] [comment]` | everyone | Report a player. Reason: 🏃 Movement, ⚔ Combat, ❔ Other. Attach a screenshot or clip as proof. |
| `/trust player` | everyone | See a player's level and reasons. |
| `/unreport player` | everyone | Remove your own reports on a player. |
| `/mod reports player` | moderators | Latest reports with who reported, comments and proofs. |
| `/mod clear player` | moderators | Delete every report on a player (e.g. after an appeal). |
| `/mod block member` | moderators | Stop someone from reporting and delete their reports. |
| `/mod unblock member` | moderators | Allow them to report again. |

Bot replies are only visible to the person who used the command. `/mod` commands require the **Manage Messages** permission (changeable in *Server Settings → Integrations*).

If you set a `log_channel_id`, every report is also posted there (reporter, reason, comment, proof) so moderators can review them.

## 1. Create the Discord bot

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) → **New Application**, give it a name.
2. **Bot** tab → **Reset Token** → copy the token. Keep it secret: anyone with it controls your bot.
3. No privileged intent is needed.
4. **OAuth2 → URL Generator**: tick `bot` and `applications.commands`, then the permissions **Send Messages**, **Embed Links** and **Attach Files**. Open the generated link and add the bot to your server.
5. In Discord, turn on *Developer Mode* (User Settings → Advanced), then right-click your server → **Copy Server ID**, and right-click the log channel → **Copy Channel ID**.

## 2. Configure

Copy `config.example.json` to `config.json` and fill it in:

```json
{
  "token": "your bot token",
  "guild_id": 123456789012345678,
  "log_channel_id": 123456789012345678,
  "min_account_age_days": 7,
  "port": 0,
  "thresholds": [1, 3, 5],
  "expire_days": 30,
  "cooldown_hours": 24,
  "max_reports_per_day": 15
}
```

| Key | Purpose |
|---|---|
| `token` | Bot token. Can also come from the `DISCORD_TOKEN` environment variable. |
| `guild_id` | Your server ID: commands appear there instantly. `0` = global (can take up to an hour). |
| `log_channel_id` | Channel for the moderator report log. `0` = off. |
| `port` | Port of the web API. `0` = the `SERVER_PORT` given by the host panel, or `8080`. |
| `thresholds` | Distinct reporters needed for yellow, orange and red. |

`config.json` and `trust.db` are in `.gitignore`: never commit your token.

## 3. Host it on SparkedHost (Discord Bot Hosting)

1. In the panel, **Files** → upload `bot.py`, `trust_api.py`, `requirements.txt` and your `config.json`.
2. **Startup** → set the Python file to `bot.py` (and the requirements file to `requirements.txt` if there is a field for it).
3. **Network** → note the **IP and port** of your allocation. That's the address of the API.
4. **Start**. The console should show `Trust API listening on port …` then `Logged in as …`.
5. Check it in a browser: `http://IP:PORT/` should show `"service": "MineBerry Overlay trust API"`.

> [!TIP]
> No token yet? Start `bot.py` anyway: it runs the API alone, which is enough to test the overlay connection.

Any other host that runs Python 3.10+ works the same way (`pip install -r requirements.txt`, then `python bot.py`).

## 4. Connect the overlay

In the overlay: **⚙ → Community database…** → paste `http://IP:PORT`. A green message confirms the connection. Share this address with your community (e.g. in a pinned message on your Discord).

The overlay then shows, for each player, the **worst** of your own reports and the community level, and alerts / takes screenshots from orange upwards.

## API reference

| Request | Answer |
|---|---|
| `GET /` | service info and totals |
| `GET /api/trust/{name}` | `{"name", "level", "reporters", "reasons", "main", "last_report"}` |
| `GET /api/trust?names=a,b,c` | `{"players": [...]}`, up to 32 names |

The API is read-only and never exposes who reported whom.

## Good practice

- Present levels as **suspicions**, never as "X is a cheater", and give people a way to appeal (moderators use `/mod clear`).
- Push players to file official reports with their proofs on the [MineBerry Discord](https://discord.gg/38BpaBT): only MineBerry staff can ban.
- Ask MineBerry staff whether they're fine with a community report list.
