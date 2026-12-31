# Epic RPG Companion

A Discord companion bot for Epic RPG card tracking, training and dungeon preparation suggestions, and automatic reminders.

## Current starter commands
- `/ping` — bot health check
- `/profile view` and `/profile set` — save player stats
- `/cooldown set` and `/cooldowns` — track cooldowns and schedule reminders
- `/remind` — create a one-off reminder
- `/card-set` — save a card count
- `/training` and `/dungeon` — initial review scaffolds

## Run locally
1. Create a Discord application and bot in the Discord Developer Portal.
2. Copy `.env.example` to `.env`; set `DISCORD_TOKEN` and `DATABASE_URL`.
3. Install Python 3.12+, then run `pip install -r requirements.txt`.
4. Start with `python -m bot.main`.

Enable Message Content Intent in the Discord Developer Portal only when preparing the message-detection feature. Detection is not implemented yet; it must be based on verified Epic RPG message formats and appropriate Discord permissions.

## Railway
Deploy this repository as a worker service, add a PostgreSQL service, set `DISCORD_TOKEN` and `DATABASE_URL`, and use start command `python -m bot.main`.

## Guide accuracy
Training and dungeon recommendations are placeholders until the Epic RPG Guide mechanics, requirements, and formulas have been verified and added to versioned guide data. The bot must not invent game advice.

Never commit tokens, passwords, or `.env`.
