import asyncpg

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
  guild_id BIGINT PRIMARY KEY,
  prefix TEXT NOT NULL DEFAULT 'E',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS profiles (
  user_id BIGINT NOT NULL,
  guild_id BIGINT NOT NULL,
  level INTEGER,
  strength INTEGER,
  defense INTEGER,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, guild_id)
);
CREATE TABLE IF NOT EXISTS cooldowns (
  user_id BIGINT NOT NULL,
  guild_id BIGINT NOT NULL,
  activity TEXT NOT NULL,
  ready_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, guild_id, activity)
);
CREATE TABLE IF NOT EXISTS reminders (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL,
  guild_id BIGINT NOT NULL,
  channel_id BIGINT NOT NULL,
  activity TEXT NOT NULL,
  due_at TIMESTAMPTZ NOT NULL,
  sent_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS cards (
  user_id BIGINT NOT NULL,
  guild_id BIGINT NOT NULL,
  card_name TEXT NOT NULL,
  count INTEGER NOT NULL CHECK (count >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (user_id, guild_id, card_name)
);
"""

class Database:
    def __init__(self, dsn: str):
        if dsn.startswith("postgresql://"):
            dsn = "postgres://" + dsn.removeprefix("postgresql://")
        self.dsn = dsn
        self.pool = None

    async def connect(self):
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=5)

    async def initialize(self):
        async with self.pool.acquire() as conn:
            await conn.execute(SCHEMA)

    async def close(self):
        if self.pool:
            await self.pool.close()
