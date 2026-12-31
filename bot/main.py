import asyncio
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from bot.db import Database
from bot.services.reminders import reminder_loop

load_dotenv()

async def get_prefix(bot, message):
    prefix = 'crpg'
    if message.guild and bot.db.pool:
        saved = await bot.db.pool.fetchval('SELECT prefix FROM guild_settings WHERE guild_id=$1', message.guild.id)
        if saved:
            prefix = saved
    # Accept both compact commands (chelp) and spaced commands (c help).\n    return commands.when_mentioned_or(f'{prefix} ', prefix)(bot, message)
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("epic-rpg-companion")

class CompanionBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix=get_prefix, intents=intents, case_insensitive=True, help_command=None)
        self.db = Database(os.environ["DATABASE_URL"])
        self.reminder_task = None

    async def setup_hook(self):
        await self.db.connect()
        await self.db.initialize()
        await self.load_extension("bot.cogs.core")
        await self.tree.sync()
        self.reminder_task = asyncio.create_task(reminder_loop(self))
        log.info("Slash commands synced.")

    async def close(self):
        if self.reminder_task:
            self.reminder_task.cancel()
        await self.db.close()
        await super().close()

bot = CompanionBot()

@bot.event
async def on_ready():
    log.info("Logged in as %s (%s)", bot.user, bot.user.id)

def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is missing.")
    bot.run(token)

if __name__ == "__main__":
    main()
