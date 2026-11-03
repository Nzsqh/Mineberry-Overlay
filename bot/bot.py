"""
MineBerry Overlay — Discord bot + community trust API.

One process does both:
  - a Discord bot with /report, /trust, /unreport and moderator commands,
  - a read-only HTTP API the overlay reads trust levels from.

Setup: copy config.example.json to config.json and fill it in (see docs/bot.md).
The token can also come from the DISCORD_TOKEN environment variable.
"""
import datetime as dt
import json
import logging
import os
from pathlib import Path

import discord
from aiohttp import web
from discord import app_commands

from trust_api import REASONS, TrustStore, create_app, valid_name

BASE = Path(__file__).resolve().parent
log = logging.getLogger("mbo-bot")

CONFIG_DEFAULTS = {
    "token": "",
    "guild_id": 0,              # your Discord server id (commands show up instantly there)
    "log_channel_id": 0,        # channel where every report is posted for moderators (0 = off)
    "min_account_age_days": 7,  # Discord accounts younger than this can't report
    "port": 0,                  # 0 = SERVER_PORT from the host panel, else 8080
    "thresholds": [1, 3, 5],
    "expire_days": 30,
    "cooldown_hours": 24,
    "max_reports_per_day": 15,
}

REASON_LABELS = {
    "movement": "🏃 Movement (scaffold, fly, speed…)",
    "combat": "⚔ Combat (reach, autoclick, killaura…)",
    "other": "❔ Other",
}
LEVELS = [("🟢 Green", 0x81C995), ("🟡 Yellow", 0xFDD663), ("🟠 Orange", 0xF6A04D), ("🔴 Red", 0xF28B82)]
ERRORS = {
    "invalid_name": "That isn't a valid Minecraft username (2–16 letters, digits or _).",
    "invalid_reason": "Unknown reason.",
    "blocked": "You can't report players anymore. Contact a moderator if you think this is a mistake.",
    "daily_limit": "You've reached the daily report limit. Try again tomorrow.",
}


def load_config():
    cfg = dict(CONFIG_DEFAULTS)
    path = BASE / "config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    cfg["token"] = os.environ.get("DISCORD_TOKEN") or cfg["token"]
    cfg["port"] = int(cfg["port"] or os.environ.get("SERVER_PORT") or 8080)
    return cfg


def trust_embed(t):
    name, color = LEVELS[t["level"]]
    e = discord.Embed(title=f'{t["name"]} — {name}', color=color)
    e.add_field(name="Reporters (last 30 days)", value=str(t["reporters"]))
    if t["reasons"]:
        e.add_field(name="Reasons", value="\n".join(
            f'{REASON_LABELS[r]} × {n}' for r, n in sorted(t["reasons"].items(), key=lambda kv: -kv[1])))
    e.set_footer(text="A report is a suspicion, not proof. Only MineBerry staff can ban players.")
    return e


class OverlayBot(discord.Client):
    def __init__(self, cfg):
        super().__init__(intents=discord.Intents.default())
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        self.store = TrustStore(BASE / "trust.db", thresholds=cfg["thresholds"], expire_days=cfg["expire_days"],
                                cooldown_hours=cfg["cooldown_hours"], max_reports_per_day=cfg["max_reports_per_day"])
        self.runner = None
        register_commands(self)

    async def setup_hook(self):
        # HTTP API next to the bot
        self.runner = web.AppRunner(create_app(self.store))
        await self.runner.setup()
        await web.TCPSite(self.runner, "0.0.0.0", self.cfg["port"]).start()
        log.info("Trust API listening on port %s", self.cfg["port"])
        # Slash commands: instant in your server, ~1 h to appear elsewhere
        if self.cfg["guild_id"]:
            guild = discord.Object(id=int(self.cfg["guild_id"]))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def close(self):
        if self.runner:
            await self.runner.cleanup()
        await super().close()

    async def on_ready(self):
        log.info("Logged in as %s", self.user)

    async def log_report(self, interaction, player, reason, comment, proof):
        channel_id = int(self.cfg.get("log_channel_id") or 0)
        channel = self.get_channel(channel_id) if channel_id else None
        if not channel:
            return
        e = discord.Embed(title=f"Report: {player}", color=0xF6A04D, timestamp=dt.datetime.now(dt.timezone.utc))
        e.add_field(name="Reason", value=REASON_LABELS[reason])
        e.add_field(name="By", value=f"{interaction.user.mention} (`{interaction.user.id}`)")
        if comment:
            e.add_field(name="Comment", value=comment[:1000], inline=False)
        if proof:
            e.set_image(url=proof)
        t = self.store.trust(player)
        e.set_footer(text=f"Now {LEVELS[t['level']][0]} · {t['reporters']} reporter(s)")
        await channel.send(embed=e)


def register_commands(bot):
    tree = bot.tree
    reason_choices = [app_commands.Choice(name=label, value=key) for key, label in REASON_LABELS.items()]

    @tree.command(name="report", description="Report a MineBerry player you suspect of cheating")
    @app_commands.describe(player="Minecraft username", reason="What you saw",
                           proof="Screenshot or clip (recommended)", comment="Details (optional)")
    @app_commands.choices(reason=reason_choices)
    async def report(interaction: discord.Interaction, player: str, reason: app_commands.Choice[str],
                     proof: discord.Attachment = None, comment: str = None):
        age = dt.datetime.now(dt.timezone.utc) - interaction.user.created_at
        if age.days < int(bot.cfg["min_account_age_days"]):
            await interaction.response.send_message(
                f'Your Discord account must be at least {bot.cfg["min_account_age_days"]} days old to report.',
                ephemeral=True)
            return
        proof_url = proof.url if proof and (proof.content_type or "").startswith(("image/", "video/")) else None
        result = bot.store.add_report(player, interaction.user.id, reason.value,
                                      comment=(comment or None) and comment[:500], proof_url=proof_url)
        if result not in ("added", "updated"):
            await interaction.response.send_message(ERRORS[result], ephemeral=True)
            return
        t = bot.store.trust(player)
        msg = "Report saved, thanks!" if result == "added" else "You already reported this player recently: your report was updated."
        await interaction.response.send_message(msg, embed=trust_embed(t), ephemeral=True)
        await bot.log_report(interaction, player, reason.value, comment, proof_url)

    @tree.command(name="trust", description="See a player's community trust level")
    @app_commands.describe(player="Minecraft username")
    async def trust(interaction: discord.Interaction, player: str):
        if not valid_name(player):
            await interaction.response.send_message(ERRORS["invalid_name"], ephemeral=True)
            return
        await interaction.response.send_message(embed=trust_embed(bot.store.trust(player)), ephemeral=True)

    @tree.command(name="stats", description="BedWars stats shared by overlay users")
    @app_commands.describe(player="Minecraft username")
    async def stats(interaction: discord.Interaction, player: str):
        if not valid_name(player):
            await interaction.response.send_message(ERRORS["invalid_name"], ephemeral=True)
            return
        sh = bot.store.shared_stats(player)
        if not sh:
            await interaction.response.send_message(
                f"No shared stats for **{player}** yet. Someone with the overlay just has to `/stat {player}` in a BedWars lobby.",
                ephemeral=True)
            return
        st, t = sh["stats"], bot.store.trust(player)
        ratio = lambda a, b: f"{a / b:.2f}" if b else f"{a:.2f}"
        e = discord.Embed(title=f'{sh["display"]} — BedWars', color=LEVELS[t["level"]][1])
        e.add_field(name="FKDR", value=ratio(st["finals"], st["final_deaths"]))
        e.add_field(name="WLR", value=ratio(st["wins"], st["games"] - st["wins"]))
        e.add_field(name="KDR", value=ratio(st["kills"], st["deaths"]))
        e.add_field(name="Kills", value=f'{st["kills"]:,}')
        e.add_field(name="Final kills", value=f'{st["finals"]:,}')
        e.add_field(name="Wins / games", value=f'{st["wins"]:,} / {st["games"]:,}')
        e.add_field(name="Beds broken", value=f'{st["beds"]:,}')
        e.add_field(name="Trust", value=f'{LEVELS[t["level"]][0]} ({t["reporters"]} reporter(s))')
        e.set_footer(text=f'Updated {dt.datetime.fromtimestamp(sh["updated"], dt.timezone.utc):%Y-%m-%d %H:%M} UTC · '
                          f'confirmed by {sh["confirmations"]} overlay(s)')
        await interaction.response.send_message(embed=e, ephemeral=True)

    @tree.command(name="wanted", description="Players seen in games whose stats are missing: /stat them in the lobby!")
    async def wanted(interaction: discord.Interaction):
        names = bot.store.wanted(25)
        await interaction.response.send_message(
            ("Players to `/stat` in a BedWars lobby:\n" + ", ".join(f"`{n}`" for n in names)) if names
            else "Nothing wanted right now, the database is up to date 🎉", ephemeral=True)

    @tree.command(name="unreport", description="Remove your reports on a player")
    @app_commands.describe(player="Minecraft username")
    async def unreport(interaction: discord.Interaction, player: str):
        n = bot.store.remove_report(player, interaction.user.id)
        await interaction.response.send_message(
            f"{n} report(s) removed." if n else "You haven't reported this player.", ephemeral=True)

    # -- moderators (needs the "Manage Messages" permission by default) ----------
    mod = app_commands.Group(name="mod", description="Moderator tools",
                             default_permissions=discord.Permissions(manage_messages=True), guild_only=True)

    @mod.command(name="reports", description="List the latest reports on a player")
    async def mod_reports(interaction: discord.Interaction, player: str):
        rows = bot.store.reports_for(player)
        if not rows:
            await interaction.response.send_message("No reports.", ephemeral=True)
            return
        lines = [f'<t:{int(r["ts"])}:R> <@{r["reporter_id"]}> — {REASON_LABELS[r["reason"]]}'
                 + (f' — “{r["comment"]}”' if r["comment"] else "") + (f' — [proof]({r["proof_url"]})' if r["proof_url"] else "")
                 for r in rows]
        await interaction.response.send_message(embed=trust_embed(bot.store.trust(player)),
                                                content="\n".join(lines)[:1900], ephemeral=True)

    @mod.command(name="clear", description="Delete every report on a player (e.g. after an appeal)")
    async def mod_clear(interaction: discord.Interaction, player: str):
        n = bot.store.clear_player(player)
        await interaction.response.send_message(f"{n} report(s) on {player} deleted.", ephemeral=True)

    @mod.command(name="clearstats", description="Delete the shared stats of a player (e.g. fake numbers)")
    async def mod_clearstats(interaction: discord.Interaction, player: str):
        n = bot.store.clear_stats(player)
        await interaction.response.send_message(f"Shared stats of {player} deleted." if n else "No shared stats.",
                                                ephemeral=True)

    @mod.command(name="block", description="Stop a member from reporting and delete their reports")
    async def mod_block(interaction: discord.Interaction, member: discord.User):
        n = bot.store.block(member.id, by_id=interaction.user.id)
        await interaction.response.send_message(f"{member.mention} blocked, {n} report(s) deleted.", ephemeral=True)

    @mod.command(name="unblock", description="Allow a member to report again")
    async def mod_unblock(interaction: discord.Interaction, member: discord.User):
        bot.store.unblock(member.id)
        await interaction.response.send_message(f"{member.mention} can report again.", ephemeral=True)

    tree.add_command(mod)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config()
    if not cfg["token"]:
        # No token: run the API alone (handy to test the overlay connection)
        log.warning("No Discord token: starting the trust API only, on port %s", cfg["port"])
        store = TrustStore(BASE / "trust.db", thresholds=cfg["thresholds"], expire_days=cfg["expire_days"])
        web.run_app(create_app(store), host="0.0.0.0", port=cfg["port"])
        return
    OverlayBot(cfg).run(cfg["token"], log_handler=None)


if __name__ == "__main__":
    main()
