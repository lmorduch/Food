# ABOUTME: Postgres schema, connection pool, and startup migrations for Macros.
# ABOUTME: Exposes get_conn() and init_db() used throughout the backend.

import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Railway does not auto-inject Postgres vars into other services — set
# DATABASE_URL=${{Postgres.DATABASE_URL}} in the Macros service variables.
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/macros")

# open=False so importing this module never blocks on a database that isn't
# up yet; init_db() opens the pool during app startup.
pool = ConnectionPool(
    DATABASE_URL,
    min_size=1,
    max_size=10,
    kwargs={"row_factory": dict_row},
    open=False,
)


def get_conn():
    """Pooled connection. Commits on clean exit, rolls back on exception.

    Usage mirrors the rest of the codebase:  with get_conn() as conn: ...
    """
    return pool.connection()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id        SERIAL PRIMARY KEY,
    google_id TEXT NOT NULL UNIQUE,
    email     TEXT NOT NULL,
    name      TEXT NOT NULL,
    picture   TEXT
);

-- Canonical food record. Macros are always stored per 100 g so every
-- portion the user might pick is a single multiply away.
--
-- user_id NULL  -> shared cache row pulled from OpenFoodFacts / USDA
-- user_id SET   -> a custom food this user created (source = 'custom')
CREATE TABLE IF NOT EXISTS foods (
    id            SERIAL PRIMARY KEY,
    user_id       INTEGER REFERENCES users(id) ON DELETE CASCADE,
    source        TEXT NOT NULL CHECK (source IN ('off','usda','custom')),
    source_id     TEXT NOT NULL,
    barcode       TEXT,
    name          TEXT NOT NULL,
    brand         TEXT,
    serving_grams DOUBLE PRECISION,
    serving_label TEXT,
    kcal_100      DOUBLE PRECISION NOT NULL DEFAULT 0,
    protein_100   DOUBLE PRECISION NOT NULL DEFAULT 0,
    carbs_100     DOUBLE PRECISION NOT NULL DEFAULT 0,
    fat_100       DOUBLE PRECISION NOT NULL DEFAULT 0,
    fiber_100     DOUBLE PRECISION NOT NULL DEFAULT 0,
    sugar_100     DOUBLE PRECISION NOT NULL DEFAULT 0,
    sat_fat_100   DOUBLE PRECISION NOT NULL DEFAULT 0,
    sodium_100    DOUBLE PRECISION NOT NULL DEFAULT 0,   -- mg per 100 g
    archived      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- COALESCE keeps the cache rows (user_id NULL) globally unique while still
-- letting two users each own a custom food with the same source_id. A plain
-- UNIQUE constraint would not work: in SQL, NULL never equals NULL.
CREATE UNIQUE INDEX IF NOT EXISTS idx_foods_source
    ON foods (source, source_id, COALESCE(user_id, 0));
CREATE INDEX IF NOT EXISTS idx_foods_barcode ON foods (barcode);
CREATE INDEX IF NOT EXISTS idx_foods_name ON foods (lower(name));

-- Alternate portions, e.g. "1 cup" = 240 g. Optional; grams always works.
CREATE TABLE IF NOT EXISTS food_servings (
    id      SERIAL PRIMARY KEY,
    food_id INTEGER NOT NULL REFERENCES foods(id) ON DELETE CASCADE,
    label   TEXT NOT NULL,
    grams   DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_servings_food ON food_servings (food_id);

-- A logged portion. The macro columns are a SNAPSHOT taken at log time:
-- editing a custom food must never silently rewrite last month's totals.
CREATE TABLE IF NOT EXISTS log_entries (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date       DATE NOT NULL,                   -- the user's local day
    meal       TEXT NOT NULL DEFAULT 'snack',
    food_id    INTEGER REFERENCES foods(id) ON DELETE SET NULL,
    food_name  TEXT NOT NULL,
    brand      TEXT,
    amount     DOUBLE PRECISION NOT NULL,       -- as typed by the user
    unit       TEXT NOT NULL DEFAULT 'g',       -- 'g' | 'serving'
    serving_id INTEGER REFERENCES food_servings(id) ON DELETE SET NULL,
    grams      DOUBLE PRECISION NOT NULL,       -- resolved weight
    kcal       DOUBLE PRECISION NOT NULL DEFAULT 0,
    protein    DOUBLE PRECISION NOT NULL DEFAULT 0,
    carbs      DOUBLE PRECISION NOT NULL DEFAULT 0,
    fat        DOUBLE PRECISION NOT NULL DEFAULT 0,
    fiber      DOUBLE PRECISION NOT NULL DEFAULT 0,
    sugar      DOUBLE PRECISION NOT NULL DEFAULT 0,
    sat_fat    DOUBLE PRECISION NOT NULL DEFAULT 0,
    sodium     DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_log_user_date ON log_entries (user_id, date);
CREATE INDEX IF NOT EXISTS idx_log_user_food ON log_entries (user_id, food_id);

CREATE TABLE IF NOT EXISTS targets (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    kcal    DOUBLE PRECISION NOT NULL DEFAULT 2200,
    protein DOUBLE PRECISION NOT NULL DEFAULT 165,
    carbs   DOUBLE PRECISION NOT NULL DEFAULT 220,
    fat     DOUBLE PRECISION NOT NULL DEFAULT 70,
    fiber   DOUBLE PRECISION NOT NULL DEFAULT 30,
    sugar   DOUBLE PRECISION NOT NULL DEFAULT 60,
    sat_fat DOUBLE PRECISION NOT NULL DEFAULT 22,
    sodium  DOUBLE PRECISION NOT NULL DEFAULT 2300,
    -- Cronometer's default behaviour: a workout raises the day's calorie
    -- budget rather than just showing up as a separate number.
    add_exercise_to_target BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS favorites (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    food_id INTEGER NOT NULL REFERENCES foods(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, food_id)
);

-- ── WorkoutWebHelper integration ─────────────────────────────────────────────
-- These are CACHES of another app's data, never the source of truth. Macros
-- reads them so a day still renders when the workout app is down or slow;
-- every row is replaceable by re-fetching over RPC.

CREATE TABLE IF NOT EXISTS workout_cache (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date        DATE NOT NULL,
    sessions    JSONB NOT NULL DEFAULT '[]'::jsonb,
    burn_kcal   DOUBLE PRECISION NOT NULL DEFAULT 0,
    burn_detail JSONB NOT NULL DEFAULT '[]'::jsonb,
    fetched_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, date)
);

CREATE TABLE IF NOT EXISTS bodyweight_cache (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date       DATE NOT NULL,
    weight     DOUBLE PRECISION NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, date)
);

-- The MET estimate is deliberately rough. When it is obviously wrong for a
-- given day, the user's number wins and we stop recomputing that date.
CREATE TABLE IF NOT EXISTS burn_overrides (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date    DATE NOT NULL,
    kcal    DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (user_id, date)
);
"""

# Forward migrations for databases created by an earlier version. Each is a
# no-op once applied; add new ones here rather than editing SCHEMA.
MIGRATIONS = """
ALTER TABLE foods ADD COLUMN IF NOT EXISTS archived BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE log_entries ADD COLUMN IF NOT EXISTS serving_id INTEGER REFERENCES food_servings(id) ON DELETE SET NULL;
"""


def init_db() -> None:
    pool.open(wait=True, timeout=30)
    with get_conn() as conn:
        conn.execute(SCHEMA)
        conn.execute(MIGRATIONS)


def close_db() -> None:
    pool.close()
