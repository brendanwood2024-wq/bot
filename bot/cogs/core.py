from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands



class DungeonGuideView(discord.ui.View):
    def __init__(self, cog, current=1):
        super().__init__(timeout=300)
        self.cog = cog
        self.current = current
        self.add_item(DungeonPicker(self))
        self.previous.disabled = current == 1
        self.next.disabled = current == 15

    async def show(self, interaction, number):
        self.current = number
        self.children[0].options = [discord.SelectOption(label=f'Dungeon {n}', value=str(n), description=self.cog.dungeon_label(n)[:100], default=(n == number)) for n in range(1, 16)]
        self.previous.disabled = number == 1
        self.next.disabled = number == 15
        await interaction.response.edit_message(embed=self.cog.build_dungeon_embed(number), view=self)

    @discord.ui.button(label='◀ Previous', style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.show(interaction, max(1, self.current - 1))

    @discord.ui.button(label='Next ▶', style=discord.ButtonStyle.primary)
    async def next(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.show(interaction, min(15, self.current + 1))


class DungeonPicker(discord.ui.Select):
    def __init__(self, parent_view):
        self.parent_view = parent_view
        options = [discord.SelectOption(label=f'Dungeon {n}', value=str(n), description=parent_view.cog.dungeon_label(n)[:100], default=(n == parent_view.current)) for n in range(1, 16)]
        super().__init__(placeholder='Choose a dungeon…', min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        await self.parent_view.show(interaction, int(self.values[0]))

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

    DUNGEON_DATA = {
        1: ("Ancient Dragon", 5000, "10,000–45,000", 50, 37, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT", "Wooden Sword; Fish Armor", "Level 5; AT 9; DEF 14; Life 120; Carry DEF 30"),
        2: ("The Too Ancient Dragon", 25000, "30,000–50,000", 225, 71, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Epic Punch 5% / 4000% AT", "Fish Sword [Epic]; Wolf Armor [Epic]", "Level 10; AT 37; DEF 48; Life 145; Carry DEF 50"),
        3: ("The Ancientest Dragon", 60000, "50,000–70,000", 425, 109, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Epic Punch 5% / 4000% AT", "Zombie Sword [Epic]; Epic Armor [Epic]", "Level 15; AT 93; DEF 91; Life 170; Carry DEF 85"),
        4: ("The just purple Dragon", 150000, "75,000–110,000", 625, 143, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Healing Spell 90% / 20% HP", "Zombie Sword [Epic]; Epic Armor [Hyper]", "Level 20; AT 101; DEF 105; Life 195; Carry DEF 125"),
        5: ("The huh idk Dragon", 350000, "90,000–150,000", 1500, 179, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Healing Spell 90% / 20% HP", "Ruby Sword [Ultimate]; Epic Armor [Ultimate]", "Level 30; AT 167; DEF 130; Life 245; Life Boost 50; Carry DEF 169"),
        6: ("The xd Dragon", 600000, "120,000–190,000", 2500, 215, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Healing Spell 90% / 20% HP", "Coin Sword [Hyper]; Coin Armor [Ultimate]", "Level 30; AT 214; DEF 176; Life 245; Life Boost 50; Carry DEF 210"),
        7: ("The 4nC13nT Dragon", 1000000, "140,000–220,000", 4000, 253, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Dodge 50% / 150% AT", "Coin Sword [Hyper]; Coin Armor [Perfect]; Cooking 5 Orange", "Level 40; AT 257; DEF 234; Life 295; Carry DEF 240"),
        8: ("The Meme Dragon", 1500000, "170,000–270,000", 6000, 286, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Dodge 50% / 150% AT", "Coin Sword [Hyper]; Coin Armor [Perfect]", "Level 55; AT 282; DEF 262; Life 370; Life Boost 50; Carry DEF 275"),
        9: ("The OwO Dragon", 2500000, "210,000–310,000", 15000, 283, "Bite 100% / 120% AT; Stab 70% / 200% AT; Power 40% / 400% AT; Dodge 50% / 150% AT", "Coin Sword [Hyper]; Edgy Armor [Hyper]", "Level 55; AT 282; DEF 459; Life 370; Carry DEF 330"),
    }

    def dungeon_label(self, number: int):
        if number in self.DUNGEON_DATA:
            return self.DUNGEON_DATA[number][0]
        return {10: 'EDGY Dragon', 11: 'ULTRA-EDGY Dragon', 12: 'OMEGA Dragon', 13: 'ULTRA-OMEGA Dragon', 14: 'GODLY Dragon', 15: 'TIME Dragon (15.1 / 15.2)'}.get(number, 'Unknown dungeon')

    def build_dungeon_embed(self, number: int):
        embed = discord.Embed(title=f'Dungeon Guide — D{number}: {self.dungeon_label(number)}', color=discord.Color.dark_purple())
        if number in self.DUNGEON_DATA:
            name, key, reward, hp, boss_at, commands_text, gear, stats = self.DUNGEON_DATA[number]
            embed.add_field(name='Entry key', value=f'{key:,} coins', inline=True)
            embed.add_field(name='Reward', value=f'{reward} coins', inline=True)
            embed.add_field(name='Boss', value=f'{hp:,} HP per player\nBoss AT: {boss_at}', inline=True)
            embed.add_field(name='Fight commands', value=commands_text, inline=False)
            embed.add_field(name='Recommended gear', value=gear, inline=False)
            embed.add_field(name='Recommended stats', value=stats, inline=False)
            embed.add_field(name='Time limit', value='2.5 minutes per player (up to 10 minutes for four players).', inline=False)
            embed.add_field(name='Fight tip', value='Power attacks generally deal heavy damage; switch to Bite when it can finish the boss. Stab is usually not recommended. Random events can heal the dragon, boost its damage, put it to sleep or trigger phase 2.', inline=False)
        else:
            advanced = {
                10: ('Set player HP; Edgy equipment charging and teamwork strategy.', 'Boss HP: 0.01; boss AT: 10; time limit: 6 minutes.'),
                11: ('Solo dungeon unlocked after 1 Time Travel. Based on movement, HP and luck.', 'Boss HP: 1,000; time limit: 12 minutes.'),
                12: ('Solo dungeon unlocked after 3 Time Travels. Based on movement, HP and collecting 10 orbs.', 'Boss HP not provided; time limit: 16 minutes.'),
                13: ('Solo dungeon unlocked after 5 Time Travels. Puzzle-based with EPIC RPG trivia.', 'Boss HP not provided; time limit: 18 minutes.'),
                14: ('Solo dungeon unlocked after 10 Time Travels. Movement-based fight.', 'Two dragons, 2 × 1,000 HP; time limit: 16 minutes.'),
                15: ('Solo dungeon unlocked after 25 Time Travels. D15.1 uses movement and one of each basic pet; D15.2 uses movement and healing the TIME Dragon. D15.1 leaves the dragon at 0.1 HP and does not award the kill achievement.', 'D15.1: 18 minutes. D15.2: 18 minutes plus a further 18 minutes. Some HP figures were unclear in the supplied guide.')
            }
            strategy, stats = advanced[number]
            embed.add_field(name='Strategy / unlock', value=strategy, inline=False)
            embed.add_field(name='Boss information', value=stats, inline=False)
        embed.set_footer(text='Use the menu to jump to a dungeon, or Previous / Next to browse.')
        return embed

    @app_commands.command(name="dungeon-guide", description="Show requirements, boss stats, rewards and strategy for a dungeon.")
    async def dungeon_guide(self, interaction: discord.Interaction, dungeon: app_commands.Range[int, 1, 15]):
        if dungeon <= 9:
            await interaction.response.send_message(embed=self.build_dungeon_embed(dungeon), view=DungeonGuideView(self, dungeon), ephemeral=True)
            return
        extra = {
            10: ("EDGY Dragon", "Set player HP; Edgy equipment charging and teamwork strategy.", "0.01 HP; boss AT 10; 6 minutes."),
            11: ("ULTRA-EDGY Dragon", "First solo dungeon; available after 1 Time Travel. Movement, HP and luck.", "1,000 HP; 12 minutes."),
            12: ("OMEGA Dragon", "Second solo dungeon; available after 3 Time Travels. Movement, HP and collecting 10 orbs.", "Boss HP not specified in supplied guide; 16 minutes."),
            13: ("ULTRA-OMEGA Dragon", "Third solo dungeon; available after 5 Time Travels. Puzzle and EPIC RPG trivia.", "Boss HP not specified; 18 minutes."),
            14: ("GODLY Dragon", "Fourth solo dungeon; available after 10 Time Travels. Movement-based.", "Two dragons, 2 × 1,000 HP; 16 minutes."),
            15: ("TIME Dragon (D15.1 and D15.2)", "Fifth solo dungeon; available after 25 Time Travels. D15.1 uses movement and one of each basic pet; D15.2 uses movement and healing the TIME Dragon. D15.1 leaves the dragon at 0.1 HP and does not award the kill achievement.", "D15.1: 18 minutes. D15.2: 18 minutes plus 18 minutes. HP details are incomplete in the supplied guide."),
        }[dungeon]
        name, strategy, stats = extra
        embed = discord.Embed(title=f"Dungeon Guide — D{dungeon}: {name}", description=strategy, color=discord.Color.dark_purple())
        embed.add_field(name="Boss and time information", value=stats, inline=False)
        embed.add_field(name="Unlock", value="Time Travel requirement shown above.", inline=False)
        embed.set_footer(text="Some advanced-dungeon figures were incomplete in the supplied guide; no missing values have been guessed.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.command(name="dungeon", aliases=["dguide"])
    async def text_dungeon_guide(self, ctx, dungeon: int = 1):
        if dungeon <= 9:
            embed = self.build_dungeon_embed(dungeon)
            if embed is None:
                await ctx.send("Choose a dungeon from 1 to 15.")
            else:
                await ctx.send(embed=embed, view=DungeonGuideView(self, dungeon))
            return
        if dungeon > 15:
            await ctx.send("Choose a dungeon from 1 to 15.")
            return
        await ctx.send(embed=self.build_dungeon_embed(dungeon), view=DungeonGuideView(self, dungeon))

    # Classic text commands: default prefix is E (for example, Ehelp and Ecd).
    @commands.command(name='help')
    async def text_help(self, ctx):
        embed = discord.Embed(title='⚔ Epic RPG Companion — Help', description=f'Your server prefix is {ctx.prefix}. Commands work without a space, e.g. {ctx.prefix}help.', color=discord.Color.blurple())
        embed.add_field(name='General', value='help — Show this menu\nprefix <new> — Change the server prefix (Manage Server)', inline=False)
        embed.add_field(name='Player', value='profile — View saved stats\ntraining — Review training info\ndungeon <1-15> — Open Dungeon Guide', inline=False)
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
