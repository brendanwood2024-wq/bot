import asyncio
import logging
import discord

log = logging.getLogger(__name__)

async def reminder_loop(bot):
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            async with bot.db.pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT id, user_id, channel_id, activity
                    FROM reminders
                    WHERE sent_at IS NULL AND due_at <= NOW()
                    ORDER BY due_at
                    LIMIT 50
                """)
                for row in rows:
                    try:
                        channel = bot.get_channel(row["channel_id"])
                        if channel is None:
                            channel = await bot.fetch_channel(row["channel_id"])
                        await channel.send(
                            f"<@{row['user_id']}> ⏰ Your **{row['activity']}** reminder is due."
                        )
                    except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                        log.exception("Could not deliver reminder %s", row["id"])
                        continue
                    await conn.execute(
                        "UPDATE reminders SET sent_at=NOW() WHERE id=$1 AND sent_at IS NULL",
                        row["id"],
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Reminder worker failed")
        await asyncio.sleep(20)
