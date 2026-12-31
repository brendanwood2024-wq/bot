from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

class Core(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Check whether the companion bot is online.")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message("Epic RPG Companion is online.", ephemeral=True)

    profile = app_commands.Group(name="profile", description="View or update your player profile.")

    @profile.command(name="view", description="View your saved player stats.")
    async def profile_view(self, interaction: discord.Interaction):
        row = await self.bot.db.pool.fetchrow(
            "SELECT level, strength, defense FROM profiles WHERE user_id=$1 AND guild_id=$2",
            interaction.user.id, interaction.guild_id
        )
        if row is None:
            await interaction.response.send_message("No profile saved. Use /profile set.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"Level: {row['level']} · Strength: {row['strength']} · Defense: {row['defense']}",
            ephemeral=True
        )

    @profile.command(name="set", description="Save your level, strength and defense.")
    async def profile_set(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 100000],
                          strength: app_commands.Range[int, 0, 1000000],
                          defense: app_commands.Range[int, 0, 1000000]):
        await self.bot.db.pool.execute("""
            INSERT INTO profiles(user_id,guild_id,level,strength,defense)
            VALUES($1,$2,$3,$4,$5)
            ON CONFLICT(user_id,guild_id) DO UPDATE SET
              level=EXCLUDED.level, strength=EXCLUDED.strength,
              defense=EXCLUDED.defense, updated_at=NOW()
        """, interaction.user.id, interaction.guild_id, level, strength, defense)
        await interaction.response.send_message("Profile saved.", ephemeral=True)

    cooldown = app_commands.Group(name="cooldown", description="Track Epic RPG cooldowns.")

    @cooldown.command(name="set", description="Set a cooldown and schedule its reminder.")
    async def cooldown_set(self, interaction: discord.Interaction, activity: str,
                           minutes: app_commands.Range[int, 1, 10080]):
        activity = activity.strip()
        ready_at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        await self.bot.db.pool.execute("""
            INSERT INTO cooldowns(user_id,guild_id,activity,ready_at)
            VALUES($1,$2,$3,$4)
            ON CONFLICT(user_id,guild_id,activity) DO UPDATE
            SET ready_at=EXCLUDED.ready_at, updated_at=NOW()
        """, interaction.user.id, interaction.guild_id, activity.lower(), ready_at)
        await self.bot.db.pool.execute("""
            INSERT INTO reminders(user_id,guild_id,channel_id,activity,due_at)
            VALUES($1,$2,$3,$4,$5)
        """, interaction.user.id, interaction.guild_id, interaction.channel_id, activity, ready_at)
        await interaction.response.send_message(
            f"Tracked **{activity}**. I'll remind you in {minutes} minutes.", ephemeral=True
        )

    @app_commands.command(name="cooldowns", description="List your tracked cooldowns.")
    async def cooldowns(self, interaction: discord.Interaction):
        rows = await self.bot.db.pool.fetch("""
            SELECT activity, ready_at FROM cooldowns
            WHERE user_id=$1 AND guild_id=$2 ORDER BY ready_at
        """, interaction.user.id, interaction.guild_id)
        if not rows:
            await interaction.response.send_message("No cooldowns tracked yet.", ephemeral=True)
            return
        now = datetime.now(timezone.utc)
        lines = [
            f"**{row['activity']}** — " +
            ("Ready" if row["ready_at"] <= now else f"<t:{int(row['ready_at'].timestamp())}:R>")
            for row in rows
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="remind", description="Create a one-time reminder.")
    async def remind(self, interaction: discord.Interaction, activity: str,
                     in_minutes: app_commands.Range[int, 1, 10080]):
        due_at = datetime.now(timezone.utc) + timedelta(minutes=in_minutes)
        await self.bot.db.pool.execute("""
            INSERT INTO reminders(user_id,guild_id,channel_id,activity,due_at)
            VALUES($1,$2,$3,$4,$5)
        """, interaction.user.id, interaction.guild_id, interaction.channel_id, activity, due_at)
        await interaction.response.send_message(
            f"Reminder set for **{activity}** in {in_minutes} minutes.", ephemeral=True
        )

    @app_commands.command(name="card-set", description="Save your current count for a card.")
    async def card_set(self, interaction: discord.Interaction, card: str,
                       count: app_commands.Range[int, 0, 1000000]):
        await self.bot.db.pool.execute("""
            INSERT INTO cards(user_id,guild_id,card_name,count)
            VALUES($1,$2,$3,$4)
            ON CONFLICT(user_id,guild_id,card_name) DO UPDATE
            SET count=EXCLUDED.count, updated_at=NOW()
        """, interaction.user.id, interaction.guild_id, card.strip(), count)
        await interaction.response.send_message(f"Saved **{card}** count: {count}.", ephemeral=True)

    @app_commands.command(name="training", description="Review your training profile.")
    async def training(self, interaction: discord.Interaction):
        row = await self.bot.db.pool.fetchrow(
            "SELECT level,strength,defense FROM profiles WHERE user_id=$1 AND guild_id=$2",
            interaction.user.id, interaction.guild_id
        )
        if row is None:
            await interaction.response.send_message("Set your stats with /profile set first.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"Saved stats: level {row['level']}, strength {row['strength']}, defense {row['defense']}. "
            "Exact training priorities will be enabled after verifying the Epic RPG Guide formulas.",
            ephemeral=True
        )

    @app_commands.command(name="dungeon", description="Review your dungeon preparation.")
    async def dungeon(self, interaction: discord.Interaction):
        row = await self.bot.db.pool.fetchrow(
            "SELECT level,strength,defense FROM profiles WHERE user_id=$1 AND guild_id=$2",
            interaction.user.id, interaction.guild_id
        )
        if row is None:
            await interaction.response.send_message("Set your stats with /profile set first.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"Saved stats: level {row['level']}, strength {row['strength']}, defense {row['defense']}. "
            "Dungeon-specific recommendations need verified requirements plus equipment and party details.",
            ephemeral=True
        )

    # Classic text commands: default prefix is E (for example, Ehelp and Ecd).
    @commands.command(name='help')
    async def text_help(self, ctx):
        embed = discord.Embed(title='⚔ Epic RPG Companion — Help', description=f'Your server prefix is {ctx.prefix}. Commands work without a space, e.g. {ctx.prefix}help.', color=discord.Color.blurple())
        embed.add_field(name='General', value='help — Show this menu\nprefix <new> — Change the server prefix (Manage Server)', inline=False)
        embed.add_field(name='Player', value='profile — View saved stats\ntraining — Review training info\ndungeon — Review dungeon prep', inline=False)
        embed.add_field(name='Tracking', value='cd — List tracked cooldowns\nremind <minutes> <activity> — Set a reminder\ncards — List saved card counts', inline=False)
        embed.set_footer(text='Slash commands are also available. Automatic Epic RPG message detection is still under development.')
        await ctx.send(embed=embed)

    @commands.command(name='cd', aliases=['cooldowns'])
    async def text_cooldowns(self, ctx):
        rows = await self.bot.db.pool.fetch('SELECT activity, ready_at FROM cooldowns WHERE user_id=$1 AND guild_id=$2 ORDER BY ready_at', ctx.author.id, ctx.guild.id)
        if not rows:
            await ctx.send('You have no tracked cooldowns yet. Use /cooldown set to add one.')
            return
        now = datetime.now(timezone.utc)
        lines = [f"**{row['activity']}** — " + ('Ready' if row['ready_at'] <= now else f"<t:{int(row['ready_at'].timestamp())}:R>") for row in rows]
        await ctx.send('\n'.join(lines))

    @commands.command(name='profile')
    async def text_profile(self, ctx):
        row = await self.bot.db.pool.fetchrow('SELECT level,strength,defense FROM profiles WHERE user_id=$1 AND guild_id=$2', ctx.author.id, ctx.guild.id)
        if row is None:
            await ctx.send('No saved profile yet. Use /profile set to save your stats.')
            return
        await ctx.send(f"**Your profile**\nLevel: {row['level']} · Strength: {row['strength']} · Defense: {row['defense']}")

    @commands.command(name='remind')
    async def text_remind(self, ctx, in_minutes: int, *, activity: str):
        if not 1 <= in_minutes <= 10080:
            await ctx.send('Choose a reminder between 1 and 10080 minutes.')
            return
        due_at = datetime.now(timezone.utc) + timedelta(minutes=in_minutes)
        await self.bot.db.pool.execute('INSERT INTO reminders(user_id,guild_id,channel_id,activity,due_at) VALUES($1,$2,$3,$4,$5)', ctx.author.id, ctx.guild.id, ctx.channel.id, activity, due_at)
        await ctx.send(f'Reminder set for **{activity}** in {in_minutes} minutes.')

    @commands.command(name='cards')
    async def text_cards(self, ctx):
        rows = await self.bot.db.pool.fetch('SELECT card_name,count FROM cards WHERE user_id=$1 AND guild_id=$2 ORDER BY card_name', ctx.author.id, ctx.guild.id)
        if not rows:
            await ctx.send('No cards saved yet. Use /card-set to save a card count.')
            return
        await ctx.send('**Your saved cards**\n' + '\n'.join(f"**{r['card_name']}**: {r['count']}" for r in rows))

    @commands.command(name='training')
    async def text_training(self, ctx):
        row = await self.bot.db.pool.fetchrow('SELECT level,strength,defense FROM profiles WHERE user_id=$1 AND guild_id=$2', ctx.author.id, ctx.guild.id)
        if row is None:
            await ctx.send('Set your stats first with /profile set.')
            return
        await ctx.send(f"Saved stats: level {row['level']}, strength {row['strength']}, defense {row['defense']}. Accurate training priorities are still being implemented from verified Epic RPG guide data.")

    @commands.command(name='dungeon')
    async def text_dungeon(self, ctx):
        row = await self.bot.db.pool.fetchrow('SELECT level,strength,defense FROM profiles WHERE user_id=$1 AND guild_id=$2', ctx.author.id, ctx.guild.id)
        if row is None:
            await ctx.send('Set your stats first with /profile set.')
            return
        await ctx.send(f"Saved stats: level {row['level']}, strength {row['strength']}, defense {row['defense']}. Dungeon-specific recommendations are still being implemented.")

    @commands.command(name='prefix')
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def set_prefix(self, ctx, new_prefix: str):
        new_prefix = new_prefix.strip()
        if not new_prefix or len(new_prefix) > 5 or any(ch.isspace() for ch in new_prefix):
            await ctx.send('Choose a prefix of 1–5 characters with no spaces.')
            return
        await self.bot.db.pool.execute('INSERT INTO guild_settings(guild_id,prefix) VALUES($1,$2) ON CONFLICT(guild_id) DO UPDATE SET prefix=EXCLUDED.prefix, updated_at=NOW()', ctx.guild.id, new_prefix)
        await ctx.send(f'Prefix updated. Your commands now start with {new_prefix} (example: {new_prefix}help).')

    @set_prefix.error
    async def set_prefix_error(self, ctx, error):
        if isinstance(error, commands.MissingPermissions):
            await ctx.send('You need the Manage Server permission to change the prefix.')
        elif isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(f'Current prefix: {ctx.prefix}. Usage: {ctx.prefix}prefix !.')
        else:
            raise error

async def setup(bot):
    await bot.add_cog(Core(bot))
