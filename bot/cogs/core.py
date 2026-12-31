from datetime import datetime, timedelta, timezone
import re

import discord
from discord import app_commands
from discord.ext import commands



class DungeonGuideView(discord.ui.View):
    def __init__(self, cog, current=1):
        super().__init__(timeout=300)
        self.cog = cog
        self.current = current
        self.picker = DungeonPicker(self)
        self.add_item(self.picker)
        self.previous.disabled = current == 1
        self.next.disabled = current == 15

    async def show(self, interaction, number):
        self.current = number
        self.picker.options = [discord.SelectOption(label=f'Dungeon {n}', value=str(n), description=self.cog.dungeon_label(n)[:100], default=(n == number)) for n in range(1, 16)]
        self.previous.disabled = number == 1
        self.next.disabled = number == 15
        await interaction.response.edit_message(embed=self.cog.build_dungeon_embed(number), view=self)

    @discord.ui.button(label='◀ Previous', style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.show(interaction, max(1, self.current - 1))

    @discord.ui.button(label='Next ▶', style=discord.ButtonStyle.primary, row=1)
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
    EPIC_RPG_BOT_ID = 555955826880413696

    def __init__(self, bot):
        self.bot = bot
        self._live_tip_times = {}
        self._last_cd_request = {}

    @staticmethod
    def _epic_message_text(message):
        parts = [message.content or ""]
        for embed in message.embeds:
            parts.extend([embed.title or "", embed.description or ""])
            for field in embed.fields:
                parts.append(f"{field.name or ''}: {field.value or ''}")
        for row in message.components:
            for component in getattr(row, "children", []):
                label = getattr(component, "label", None)
                if label:
                    parts.append(label)
        return "\n".join(parts).strip()

    def _live_suggestion(self, text):
        lower = text.casefold()
        if not lower:
            return None

        # Card Hand: the user supplied the rules and exact reward calculations.
        if any(term in lower for term in ("card hand", "cardhand", "royal flush", "ace gala",
                                          "ace extravaganza", "straight flush", "unbreakable fortress")):
            return (
                "🃏 **Card Hand detected**\n"
                "Check the strongest hand you can still make before discarding. Keep cards that "
                "complete a higher-ranked hand, and remember: owned cards affect the payout "
                "through the owned-card multiplier. I can calculate the exact reward when the "
                "final five cards and ownership are known."
            )

        # Never classify a cooldown/ready list as live gameplay.
        if re.search(r"\\b(cooldowns?|ready)\\b", lower):
            return None

        # Dungeon advice requires combat-specific wording; a bare "dungeon"
        # label in a cooldown list, menu, or profile is not evidence of a fight.
        if any(term in lower for term in ("boss hp", "epic punch", "healing spell",
                                          "time dragon", "the dragon attacks", "dragon uses")):
            return (
                "🐉 **Dungeon activity detected**\n"
                "For the standard dragon fights: **Power** has the biggest hit (400% AT) but "
                "only 40% success; **Bite** is reliable (100% success, 120% AT) and is a safer "
                "finisher when the boss is nearly defeated. Use a healing option when your HP "
                "needs it. I won't guess a move if the message doesn't show the current fight state."
            )

        if "adventure" in lower:
            return (
                "⚔️ **Adventure detected**\n"
                "Adventure fights are tougher than hunts. Check your HP and equipment before "
                "starting another one; heal first if you're low. I'll give more specific advice "
                "when the game message exposes the enemy or available choices."
            )

        if "hunt" in lower or any(term in lower for term in ("you defeated", "you fought", "monster")):
            return (
                "🗡️ **Hunt/result detected**\n"
                "Your hunt result came through. Check the cooldown before trying again, and "
                "keep your HP healthy before moving to harder fights."
            )

        if "quest" in lower:
            return (
                "📜 **Quest detected**\n"
                "Check the objective and reward shown by EPIC RPG before choosing. If the message "
                "contains multiple choices, I'll surface the available options rather than guess "
                "which one is best."
            )

        if any(term in lower for term in ("fishing", "fish", "chop", "mining", "mine", "pickup", "work")):
            return (
                "🧰 **Gathering activity detected**\n"
                "Your gathering result came through. Check the activity cooldown and keep track "
                "of the materials you receive for crafting and progression."
            )

        if "arena" in lower or "miniboss" in lower:
            return (
                "🏟️ **Event detected**\n"
                "Check the event prompt and remaining time before responding. I won't submit "
                "game actions for you."
            )

        return None

    COOLDOWN_LABELS = {
        "hunt": ("hunt",),
        "adventure": ("adventure", "adv"),
        "quest": ("quest",),
        "fishing": ("fishing", "fish"),
        "chopping": ("chopping", "chop"),
        "work": ("work",),
        "pickup": ("pickup",),
        "mining": ("mining", "mine"),
        "farm": ("farm",),
        "training": ("training",),
        "ultraining": ("ultraining",),
        "duel": ("duel",),
        "daily": ("daily",),
        "weekly": ("weekly",),
        "arena": ("arena",),
        "miniboss": ("miniboss",),
        "card hand": ("card hand", "cardhand"),
        "lootbox": ("lootbox",),
    }

    @staticmethod
    def _duration_seconds(value):
        """Read explicit human durations or Discord absolute timestamps; never infer a default."""
        timestamp = re.search(r"<t:(\d+)(?::[tTdDfFR])?>", value)
        if timestamp:
            return max(0, int(timestamp.group(1)) - int(datetime.now(timezone.utc).timestamp()))
        units = {
            "d": 86400, "day": 86400, "days": 86400,
            "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
            "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
            "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
        }
        matches = re.findall(r"(\d+)\s*(d|days?|h|hrs?|hours?|m|mins?|minutes?|s|secs?|seconds?)\b", value.casefold())
        if not matches:
            return 0 if re.search(r"\b(ready|available|no cooldown)\b", value, re.I) else None
        total = 0
        for amount, unit in matches:
            total += int(amount) * units[unit]
        return total

    def _parse_cooldown_lines(self, text):
        parsed = {}
        for line in text.splitlines():
            normalized = line.casefold()
            for activity, aliases in self.COOLDOWN_LABELS.items():
                if activity in parsed:
                    continue
                if any(re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", normalized) for alias in aliases):
                    seconds = self._duration_seconds(line)
                    if seconds is not None:
                        parsed[activity] = seconds
        return parsed

    async def _save_detected_cooldowns(self, message, user_id, text):
        # Only parse messages that look like an actual cooldown/ready list.
        if not re.search(r"cooldown|ready", text, re.I):
            return 0
        parsed = self._parse_cooldown_lines(text)
        if not parsed:
            return 0
        now = datetime.now(timezone.utc)
        saved = 0
        async with self.bot.db.pool.acquire() as conn:
            for activity, seconds in parsed.items():
                ready_at = now + timedelta(seconds=seconds)
                await conn.execute("""
                    INSERT INTO cooldowns(user_id,guild_id,activity,ready_at)
                    VALUES($1,$2,$3,$4)
                    ON CONFLICT(user_id,guild_id,activity) DO UPDATE
                    SET ready_at=EXCLUDED.ready_at, updated_at=NOW()
                """, user_id, message.guild.id, activity, ready_at)
                # Notifications are scheduled automatically from the detected timer.
                if seconds > 0:
                    updated = await conn.execute("""
                        UPDATE reminders SET due_at=$4, channel_id=$3
                        WHERE user_id=$1 AND guild_id=$2 AND activity=$5 AND sent_at IS NULL
                    """, user_id, message.guild.id, message.channel.id, ready_at, activity)
                    if updated.endswith(" 0"):
                        await conn.execute("""
                            INSERT INTO reminders(user_id,guild_id,channel_id,activity,due_at)
                            VALUES($1,$2,$3,$4,$5)
                        """, user_id, message.guild.id, message.channel.id, activity, ready_at)
                else:
                    # A fresh cooldown list says this activity is already ready; cancel stale alerts.
                    await conn.execute("""
                        UPDATE reminders SET sent_at=NOW()
                        WHERE user_id=$1 AND guild_id=$2 AND activity=$3 AND sent_at IS NULL
                    """, user_id, message.guild.id, activity)
                saved += 1
        return saved

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.guild is None:
            return
        now = datetime.now(timezone.utc)

        # Remember who requested EPIC RPG's cooldown list, so its reply can be tied to that player.
        if not message.author.bot:
            command_text = (message.content or "").casefold().strip()
            if re.match(r"^(?:/|rpg\\s+)(?:cd|cooldowns|ready)\\b", command_text):
                self._last_cd_request[(message.guild.id, message.channel.id)] = (message.author.id, now)
            return

        # Only inspect the official EPIC RPG bot; ignore all other bots and ourselves.
        if message.author.id != self.EPIC_RPG_BOT_ID:
            return
        if message.channel.permissions_for(message.guild.me).send_messages is False:
            return

        text = self._epic_message_text(message)
        interaction_meta = getattr(message, "interaction_metadata", None)
        invoking_user = getattr(getattr(interaction_meta, "user", None), "id", None)
        if invoking_user is None:
            pending = self._last_cd_request.get((message.guild.id, message.channel.id))
            if pending and (now - pending[1]).total_seconds() <= 45:
                invoking_user = pending[0]
        if invoking_user is not None:
            count = await self._save_detected_cooldowns(message, invoking_user, text)
            if count:
                await message.reply(
                    f"⏱️ **Cooldowns synced!** I read {count} timer(s) from this EPIC RPG cooldown list. "
                    "I'll update them the next time you check cooldowns and notify you when they're ready.",
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none()
                )

        suggestion = self._live_suggestion(text)
        if not suggestion:
            return

        # Avoid flooding busy channels when EPIC RPG sends several updates rapidly.
        key = (message.guild.id, message.channel.id)
        previous = self._live_tip_times.get(key)
        if previous and (now - previous).total_seconds() < 8:
            return
        self._live_tip_times[key] = now
        await message.reply(suggestion, mention_author=False, allowed_mentions=discord.AllowedMentions.none())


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
        embed.set_footer(text='Use ◀ Previous / Next ▶ or the dungeon menu to browse all 15 dungeon entries.')
        return embed

    @app_commands.command(name="dungeon-guide", description="Browse the complete Dungeon Guide with buttons.")
    async def dungeon_guide(self, interaction: discord.Interaction, dungeon: app_commands.Range[int, 1, 15] = 1):
        await interaction.response.send_message(
            embed=self.build_dungeon_embed(dungeon),
            view=DungeonGuideView(self, dungeon),
            ephemeral=True
        )

    @commands.group(name="dungeon", invoke_without_command=True)
    async def text_dungeon(self, ctx):
        """Open the Dungeon Guide at Dungeon 1."""
        await ctx.send(embed=self.build_dungeon_embed(1), view=DungeonGuideView(self, 1))

    @text_dungeon.command(name="guide", aliases=["g"])
    async def text_dungeon_guide(self, ctx, dungeon: int = 1):
        """Open the Dungeon Guide at a selected dungeon (1–15)."""
        if not 1 <= dungeon <= 15:
            await ctx.send("Choose a dungeon from 1 to 15.")
            return
        await ctx.send(embed=self.build_dungeon_embed(dungeon), view=DungeonGuideView(self, dungeon))

    # Classic text commands: default prefix is E (for example, Ehelp and Ecd).
    @commands.command(name='help')
    async def text_help(self, ctx):
        p = ctx.prefix
        embed = discord.Embed(
            title='⚔ Epic RPG Companion — Command Help',
            description=(
                f'**Your prefix:** `{p}`\n'
                f'You can use commands with or without a space after the prefix: `{p}help` or `{p} help`, `{p}cd` or `{p} cd`.\\n'
                'Here is the full list of currently available prefix commands.'
            ),
            color=discord.Color.blurple()
        )
        embed.add_field(
            name='👤 Player',
            value=(
                f'`{p}profile` — View your saved level, strength and defense.\n'
                f'`{p}training` — View your saved stats and training information.'
            ),
            inline=False
        )
        embed.add_field(
            name='🐉 Dungeon Guide',
            value=(
                f'`{p}dungeon guide` or `{p} dungeon guide` — Open Dungeon 1.\\n'
                f'`{p}dungeon guide 5` or `{p} dungeon guide 5` — Open a chosen dungeon (1–15).\\n'
                f'Use the buttons and menu to browse all 15 dungeons.'
            ),
            inline=False
        )
        embed.add_field(
            name='⏰ Cooldowns & Reminders',
            value=(
                f'`{p}cd` — View your tracked cooldowns.\n'
                f'`{p}cooldowns` — Alias for cd.\n'
                'Cooldowns are read from tracked activity data; no manual reminder-setting command.'
            ),
            inline=False
        )
        embed.add_field(
            name='🃏 Cards',
            value=f'`{p}cards` — View your saved card counts.',
            inline=False
        )
        embed.add_field(
            name='⚙️ Server Settings',
            value=(
                f'`{p}prefix !` — Change this server’s prefix to ! (Manage Server permission required).\n'
                f'`{p}help` — Show this command list.'
            ),
            inline=False
        )
        embed.set_footer(text='Cooldowns sync automatically when you use EPIC RPG /cd. No manual reminder setup required.')
        await ctx.send(embed=embed)

    @commands.command(name='cd', aliases=['cooldowns'])
    async def text_cooldowns(self, ctx):
        rows = await self.bot.db.pool.fetch('SELECT activity, ready_at FROM cooldowns WHERE user_id=$1 AND guild_id=$2 ORDER BY ready_at', ctx.author.id, ctx.guild.id)
        if not rows:
            await ctx.send('No cooldowns synced yet. Run EPIC RPG `/cd` (or `/cooldowns`) in this channel and I will read the timers automatically.')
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

    @commands.command(name='cardhelp', aliases=['card-help'])
    async def text_card_help(self, ctx):
        """Explain Epic RPG Card Hand rules, hand rewards, and reward multipliers."""
        embed = discord.Embed(
            title='🃏 Epic RPG Card Hand — Help',
            description=(
                '**Cooldown:** 1 day · **Deck:** standard 52-card deck\n'
                'You start with 2 cards and play 3 rounds, ending with 5 cards. '
                'Each round, select one current card to discard and replace with a random card, '
                'or pass to keep your current cards. Either way, you receive one extra card. '
                'Discarded cards cannot appear again during that game. Cards you do not own '
                'may still be used in your hand.\n\n'
                '**Owned cards:** Every owned card in your final hand counts toward the reward multiplier.'
            ),
            color=discord.Color.dark_teal()
        )
        embed.add_field(
            name='🏆 Winning hands and base rewards (1/2)',
            value=(
                '**Ace Extravaganza** — Four Aces + Joker\n'
                '10 Time Capsules · 5,000 Time Cookies · 1 Eternal Lootbox · 42 Round Cards\n\n'
                '**Royal Hearted Flush** — 10-J-Q-K-A, all hearts\n'
                '3 Time Capsules · 1,200 Time Cookies · 4 Godly Lootboxes · 30 Omega Lootboxes · 15 Round Cards\n\n'
                '**Royal Flush** — 10-J-Q-K-A, same non-heart suit\n'
                '1 Time Capsule · 800 Time Cookies · 2 Godly Lootboxes · 20 Omega Lootboxes · 10 Round Cards\n\n'
                '**Ace Gala** — Four Aces + any fifth card\n'
                '1 Time Capsule · 600 Time Cookies · 1 Godly Lootbox · 15 Omega Lootboxes · 5 Round Cards\n\n'
                '**Straight Flush** — Five sequential cards, same suit (not 10-J-Q-K-A)\n'
                '450 Time Cookies · 1 Godly Lootbox · 8 Omega Lootboxes · 5 Round Cards\n\n'
                '**Four of a Kind** — Four same-rank cards except Aces + any fifth card\n'
                '250 Time Cookies · 4 Omega Lootboxes · 14 Flasks · 3 Round Cards\n\n'
                '**Full House** — Three of one rank + a pair of another rank\n'
                '160 Time Cookies · 3 Omega Lootboxes · 12 Flasks · 3 Round Cards\n\n'
                '**Game of Kings** — Pair of Kings + pair of Queens + any fifth different card\n'
                '140 Time Cookies · 3 Omega Lootboxes · 10 Flasks · 2 Round Cards'
            ),
            inline=False
        )
        embed.add_field(
            name='🏆 Winning hands and base rewards (2/2)',
            value=(
                '**Flush** — Five non-sequential cards of the same suit\n'
                '120 Time Cookies · 2 Omega Lootboxes · 8 Flasks · 2 Round Cards\n\n'
                '**Unbreakable Fortress** — A-2-3-4-5, at least two suits\n'
                '90 Time Cookies · 210 Guild Rings · 6 Flasks · 1 Round Card\n\n'
                '**Straight** — Five sequential cards except A-2-3-4-5, at least two suits\n'
                '70 Time Cookies · 180 Guild Rings · 4 Flasks · 1 Round Card\n\n'
                '**Three of a Kind** — Three same-rank cards + two other non-matching ranks\n'
                '35 Time Cookies · 120 Guild Rings · 2 Flasks · 160 Arena Cookies\n\n'
                '**Two Pairs** — Two different pairs (not Kings and Queens) + fifth non-matching card\n'
                '25 Time Cookies · 80 Guild Rings · 100 Arena Cookies\n\n'
                '**Pair** — One pair + three other non-matching ranks\n'
                '10 Time Cookies · 25 Guild Rings · 30 Arena Cookies\n\n'
                '**Random Cards** — Five different, non-sequential ranks, at least two suits\n'
                '10 Arena Cookies\n\n'
                '**Timeout** — Game timed out\n'
                '5 Arena Cookies'
            ),
            inline=False
        )
        embed.add_field(
            name='📈 Reward calculation',
            value=(
                '**Reward = Base amount × (0.15 + 0.17 × owned cards) × (1 + rank bonus)**\n'
                'Owned cards means the number of cards in your final hand that you own. '
                'Use a rank bonus only for hands that require matching ranks.\n\n'
                '**Rank bonuses:** Ace 70% · King 65% · Queen 60% · Jack 55% · '
                '10 50% · 9 45% · 8 40% · 7 35% · 6 30% · 5 25% · 4 20% · 3 15% · 2 10%.\n\n'
                '**Two Pairs:** Average the bonuses for the two pair ranks.\n'
                '**Full House:** (three-of-a-kind rank bonus × 2 + pair rank bonus) ÷ 3.\n\n'
                '**Example — Two Pair, Queens and Sevens, 3 owned cards:** '
                'Base × 0.66 × 1.475 = **97.35% of base**.\n'
                '**Example — Full House, 777QQ, 3 owned cards:** '
                'Base × 0.66 × 1.4333… = **about 94.6% of base**.'
            ),
            inline=False
        )
        embed.set_footer(text=f'Use {ctx.prefix}cardhelp or {ctx.prefix}card-help to show this guide.')
        await ctx.send(embed=embed)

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
