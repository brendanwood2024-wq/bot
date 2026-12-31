import asyncio
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from bot.db import Database
from bot.services.reminders import reminder_loop

load_dotenv()
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("epic-rpg-companion")

class CompanionBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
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
