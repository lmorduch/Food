# ABOUTME: FastAPI REST backend for Macros — food database, daily logging, and targets.
# ABOUTME: Also proxies the WorkoutWebHelper app over RPC for bodyweight and calories burned.

import logging
import os
import uuid
import datetime as dt
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

import foodsources
import workout as workout_rpc
from auth import (
    COOKIE_NAME,
    COOKIE_SECURE,
    FRONTEND_URL,
    email_allowed,
    exchange_code,
    get_current_user,
    login_url,
    make_jwt,
)
from database import close_db, get_conn, init_db
from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Json
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

MEALS = ("breakfast", "lunch", "dinner", "snack")
MACRO_FIELDS = ("kcal", "protein", "carbs", "fat", "fiber", "sugar", "sat_fat", "sodium")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield
    close_db()


app = FastAPI(lifespan=lifespan, title="Macros")

_local_host = os.environ.get("LOCAL_IP", "localhost")
_extra_origins = [o.strip() for o in os.environ.get("ADDITIONAL_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        f"http://{_local_host}:5173",
        *_extra_origins,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.get("/auth/login")
def auth_login():
    return RedirectResponse(login_url())


@app.get("/auth/callback")
async def auth_callback(code: str):
    user_info = await exchange_code(code)
    email = user_info.get("email", "")
    if not email_allowed(email):
        raise HTTPException(403, "This account is not allowed to use Macros")

    def _upsert() -> int:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE google_id = %s", (user_info["sub"],)
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE users SET name=%s, picture=%s, email=%s WHERE id=%s",
                    (user_info.get("name", ""), user_info.get("picture"), email, row["id"]),
                )
                return row["id"]
            created = conn.execute(
                "INSERT INTO users (google_id, email, name, picture) "
                "VALUES (%s,%s,%s,%s) RETURNING id",
                (user_info["sub"], email, user_info.get("name", ""), user_info.get("picture")),
            ).fetchone()
            conn.execute(
                "INSERT INTO targets (user_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (created["id"],),
            )
            return created["id"]

    user_id = await run_in_threadpool(_upsert)

    redirect = RedirectResponse(FRONTEND_URL)
    redirect.set_cookie(
        key=COOKIE_NAME,
        value=make_jwt(user_id),
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=30 * 24 * 60 * 60,
    )
    return redirect


@app.get("/auth/me")
def auth_me(current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        user = conn.execute(
            "SELECT id, email, name, picture FROM users WHERE id = %s",
            (current_user["user_id"],),
        ).fetchone()
    if not user:
        raise HTTPException(404, "User not found")
    return {**user, "workout_linked": workout_rpc.enabled()}


@app.post("/auth/logout")
def auth_logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _uid(current_user: dict) -> int:
    return current_user["user_id"]


def _scale(food: dict, grams: float) -> dict:
    """Macros for `grams` of a food whose values are stored per 100 g."""
    factor = grams / 100.0
    return {field: round((food[f"{field}_100"] or 0.0) * factor, 2) for field in MACRO_FIELDS}


def _resolve_grams(food: dict, amount: float, unit: str, serving_id: Optional[int], conn) -> float:
    if unit == "g":
        return amount
    if unit != "serving":
        raise HTTPException(400, "unit must be 'g' or 'serving'")

    if serving_id is not None:
        serving = conn.execute(
            "SELECT grams FROM food_servings WHERE id=%s AND food_id=%s",
            (serving_id, food["id"]),
        ).fetchone()
        if not serving:
            raise HTTPException(404, "Serving not found for this food")
        return amount * serving["grams"]

    if not food.get("serving_grams"):
        raise HTTPException(
            400, "This food has no known serving weight — log it in grams instead"
        )
    return amount * food["serving_grams"]


def _upsert_cached_food(conn, normalized: dict) -> int:
    """Persist an upstream search hit so everything downstream deals in food ids."""
    macros = normalized["macros"]
    row = conn.execute(
        """
        INSERT INTO foods (user_id, source, source_id, barcode, name, brand,
                           serving_grams, serving_label,
                           kcal_100, protein_100, carbs_100, fat_100,
                           fiber_100, sugar_100, sat_fat_100, sodium_100)
        VALUES (NULL, %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (source, source_id, COALESCE(user_id, 0)) DO UPDATE SET
            name          = EXCLUDED.name,
            brand         = EXCLUDED.brand,
            barcode       = EXCLUDED.barcode,
            serving_grams = EXCLUDED.serving_grams,
            serving_label = EXCLUDED.serving_label,
            kcal_100      = EXCLUDED.kcal_100,
            protein_100   = EXCLUDED.protein_100,
            carbs_100     = EXCLUDED.carbs_100,
            fat_100       = EXCLUDED.fat_100,
            fiber_100     = EXCLUDED.fiber_100,
            sugar_100     = EXCLUDED.sugar_100,
            sat_fat_100   = EXCLUDED.sat_fat_100,
            sodium_100    = EXCLUDED.sodium_100
        RETURNING id
        """,
        (
            normalized["source"], normalized["source_id"], normalized.get("barcode"),
            normalized["name"], normalized.get("brand"),
            normalized.get("serving_grams"), normalized.get("serving_label"),
            macros["kcal"], macros["protein"], macros["carbs"], macros["fat"],
            macros["fiber"], macros["sugar"], macros["sat_fat"], macros["sodium"],
        ),
    ).fetchone()
    return row["id"]


def _get_food(conn, food_id: int, user_id: int) -> dict:
    """A food is visible if it is a shared cache row or this user's own custom."""
    food = conn.execute(
        "SELECT * FROM foods WHERE id=%s AND (user_id IS NULL OR user_id=%s)",
        (food_id, user_id),
    ).fetchone()
    if not food:
        raise HTTPException(404, "Food not found")
    return food


def _with_servings(conn, food: dict) -> dict:
    servings = conn.execute(
        "SELECT id, label, grams FROM food_servings WHERE food_id=%s ORDER BY grams",
        (food["id"],),
    ).fetchall()
    return {**food, "servings": servings}


# ── Foods ─────────────────────────────────────────────────────────────────────

class ServingIn(BaseModel):
    label: str
    grams: float = Field(gt=0, le=5000)


class CustomFoodIn(BaseModel):
    name: str
    brand: Optional[str] = None
    barcode: Optional[str] = None
    serving_grams: Optional[float] = Field(default=None, gt=0, le=5000)
    serving_label: Optional[str] = None
    # Entered per 100 g, matching how nutrition labels are read outside the US.
    kcal: float = Field(default=0, ge=0)
    protein: float = Field(default=0, ge=0)
    carbs: float = Field(default=0, ge=0)
    fat: float = Field(default=0, ge=0)
    fiber: float = Field(default=0, ge=0)
    sugar: float = Field(default=0, ge=0)
    sat_fat: float = Field(default=0, ge=0)
    sodium: float = Field(default=0, ge=0)
    servings: list[ServingIn] = []


@app.get("/api/foods/search")
async def search_foods(
    q: str = Query(min_length=2),
    limit: int = Query(default=20, ge=1, le=50),
    current_user: dict = Depends(get_current_user),
):
    """Local matches first (custom foods and anything logged before), then upstream."""
    user_id = _uid(current_user)
    pattern = f"%{q.strip().lower()}%"

    def _local():
        with get_conn() as conn:
            return conn.execute(
                """SELECT * FROM foods
                   WHERE (user_id = %s OR user_id IS NULL)
                     AND archived = FALSE
                     AND (lower(name) LIKE %s OR lower(coalesce(brand,'')) LIKE %s)
                   ORDER BY (user_id IS NOT NULL) DESC, length(name)
                   LIMIT %s""",
                (user_id, pattern, pattern, limit),
            ).fetchall()

    local = await run_in_threadpool(_local)
    seen_ids = {row["id"] for row in local}

    remote = await foodsources.search_all(q.strip(), limit)

    def _persist():
        out = []
        with get_conn() as conn:
            for normalized in remote:
                try:
                    food_id = _upsert_cached_food(conn, normalized)
                except Exception as exc:  # one bad upstream row must not kill the search
                    log.warning("Skipping unusable food %r: %s", normalized.get("name"), exc)
                    continue
                if food_id in seen_ids:
                    continue
                seen_ids.add(food_id)
                out.append(conn.execute("SELECT * FROM foods WHERE id=%s", (food_id,)).fetchone())
        return out

    fetched = await run_in_threadpool(_persist) if remote else []
    return {"results": [*local, *fetched], "upstream_count": len(remote)}


@app.get("/api/foods/barcode/{barcode}")
async def food_by_barcode(barcode: str, current_user: dict = Depends(get_current_user)):
    """Scanned-code lookup. Checks the local cache before hitting OpenFoodFacts."""
    barcode = barcode.strip()
    if not barcode.isdigit() or not (6 <= len(barcode) <= 14):
        raise HTTPException(400, "That doesn't look like a product barcode")
    user_id = _uid(current_user)

    def _cached():
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM foods WHERE barcode=%s AND (user_id IS NULL OR user_id=%s) "
                "ORDER BY (user_id IS NOT NULL) DESC LIMIT 1",
                (barcode, user_id),
            ).fetchone()
            return _with_servings(conn, row) if row else None

    hit = await run_in_threadpool(_cached)
    if hit:
        return {"food": hit, "cached": True}

    try:
        normalized = await foodsources.off_by_barcode(barcode)
    except Exception as exc:
        log.warning("OpenFoodFacts barcode lookup failed for %s: %s", barcode, exc)
        raise HTTPException(502, "Could not reach the food database — try again")

    if not normalized:
        # A miss is normal, not an error: OFF has gaps. The client turns this
        # into "create a custom food with this barcode".
        raise HTTPException(404, "No product found for that barcode")

    def _store():
        with get_conn() as conn:
            food_id = _upsert_cached_food(conn, normalized)
            return _with_servings(conn, conn.execute(
                "SELECT * FROM foods WHERE id=%s", (food_id,)
            ).fetchone())

    return {"food": await run_in_threadpool(_store), "cached": False}


@app.get("/api/foods/recent")
def recent_foods(limit: int = Query(default=20, ge=1, le=50), current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        return conn.execute(
            """SELECT f.*, max(le.created_at) AS last_logged
               FROM log_entries le JOIN foods f ON f.id = le.food_id
               WHERE le.user_id = %s AND f.archived = FALSE
               GROUP BY f.id
               ORDER BY max(le.created_at) DESC
               LIMIT %s""",
            (_uid(current_user), limit),
        ).fetchall()


@app.get("/api/foods/favorites")
def list_favorites(current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        return conn.execute(
            """SELECT f.* FROM favorites fav JOIN foods f ON f.id = fav.food_id
               WHERE fav.user_id = %s AND f.archived = FALSE
               ORDER BY f.name""",
            (_uid(current_user),),
        ).fetchall()


@app.get("/api/foods/custom")
def list_custom_foods(current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM foods WHERE user_id=%s AND archived = FALSE ORDER BY name",
            (_uid(current_user),),
        ).fetchall()
        return [_with_servings(conn, row) for row in rows]


@app.post("/api/foods", status_code=201)
def create_custom_food(body: CustomFoodIn, current_user: dict = Depends(get_current_user)):
    if not body.name.strip():
        raise HTTPException(400, "Name is required")
    user_id = _uid(current_user)
    with get_conn() as conn:
        food = conn.execute(
            """INSERT INTO foods (user_id, source, source_id, barcode, name, brand,
                                  serving_grams, serving_label,
                                  kcal_100, protein_100, carbs_100, fat_100,
                                  fiber_100, sugar_100, sat_fat_100, sodium_100)
               VALUES (%s,'custom',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING *""",
            (
                user_id, uuid.uuid4().hex, body.barcode, body.name.strip(), body.brand,
                body.serving_grams, body.serving_label,
                body.kcal, body.protein, body.carbs, body.fat,
                body.fiber, body.sugar, body.sat_fat, body.sodium,
            ),
        ).fetchone()
        for serving in body.servings:
            conn.execute(
                "INSERT INTO food_servings (food_id, label, grams) VALUES (%s,%s,%s)",
                (food["id"], serving.label, serving.grams),
            )
        return _with_servings(conn, food)


@app.patch("/api/foods/{food_id}")
def update_custom_food(food_id: int, body: CustomFoodIn, current_user: dict = Depends(get_current_user)):
    user_id = _uid(current_user)
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM foods WHERE id=%s AND user_id=%s", (food_id, user_id)
        ).fetchone()
        if not owned:
            # Cache rows are shared between users; editing one would corrupt
            # another user's history. Custom foods only.
            raise HTTPException(403, "Only your own custom foods can be edited")

        conn.execute(
            """UPDATE foods SET name=%s, brand=%s, barcode=%s, serving_grams=%s, serving_label=%s,
                   kcal_100=%s, protein_100=%s, carbs_100=%s, fat_100=%s,
                   fiber_100=%s, sugar_100=%s, sat_fat_100=%s, sodium_100=%s
               WHERE id=%s""",
            (
                body.name.strip(), body.brand, body.barcode, body.serving_grams, body.serving_label,
                body.kcal, body.protein, body.carbs, body.fat,
                body.fiber, body.sugar, body.sat_fat, body.sodium, food_id,
            ),
        )
        conn.execute("DELETE FROM food_servings WHERE food_id=%s", (food_id,))
        for serving in body.servings:
            conn.execute(
                "INSERT INTO food_servings (food_id, label, grams) VALUES (%s,%s,%s)",
                (food_id, serving.label, serving.grams),
            )
        food = conn.execute("SELECT * FROM foods WHERE id=%s", (food_id,)).fetchone()
        return _with_servings(conn, food)


@app.delete("/api/foods/{food_id}", status_code=204)
def delete_custom_food(food_id: int, current_user: dict = Depends(get_current_user)):
    """Archive rather than delete: past log entries keep pointing at a real row."""
    with get_conn() as conn:
        updated = conn.execute(
            "UPDATE foods SET archived = TRUE WHERE id=%s AND user_id=%s",
            (food_id, _uid(current_user)),
        )
        if updated.rowcount == 0:
            raise HTTPException(403, "Only your own custom foods can be deleted")


@app.post("/api/foods/{food_id}/favorite")
def toggle_favorite(food_id: int, current_user: dict = Depends(get_current_user)):
    user_id = _uid(current_user)
    with get_conn() as conn:
        _get_food(conn, food_id, user_id)
        removed = conn.execute(
            "DELETE FROM favorites WHERE user_id=%s AND food_id=%s", (user_id, food_id)
        )
        if removed.rowcount:
            return {"favorite": False}
        conn.execute(
            "INSERT INTO favorites (user_id, food_id) VALUES (%s,%s)", (user_id, food_id)
        )
        return {"favorite": True}


@app.get("/api/foods/{food_id}")
def get_food(food_id: int, current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        return _with_servings(conn, _get_food(conn, food_id, _uid(current_user)))


# ── Daily log ─────────────────────────────────────────────────────────────────

class LogEntryIn(BaseModel):
    food_id: int
    date: date
    meal: str = "snack"
    amount: float = Field(gt=0, le=100000)
    unit: str = "g"
    serving_id: Optional[int] = None


class LogEntryPatch(BaseModel):
    amount: Optional[float] = Field(default=None, gt=0, le=100000)
    unit: Optional[str] = None
    serving_id: Optional[int] = None
    meal: Optional[str] = None
    # dt.date, not date: in `date: Optional[date] = None` Python binds the class
    # attribute `date = None` BEFORE it evaluates the annotation, so `date`
    # resolves to None and the field silently becomes Optional[NoneType] —
    # which rejects every real date with "Input should be None". A string
    # annotation does not help; it resolves in the same class namespace.
    date: Optional[dt.date] = None


class QuickLogIn(BaseModel):
    """A portion logged by description, with no row in the food database.

    Macros are for the PORTION AS EATEN, not per 100 g. That is how a photo or
    a sentence describes food ("a burrito, about 800 kcal"), and it avoids
    inventing a per-100 g figure nobody measured. grams is optional because the
    weight of a restaurant meal is usually unknown; 0 means "not weighed".
    """
    name: str
    date: date
    meal: str = "snack"
    brand: Optional[str] = None
    grams: float = Field(default=0, ge=0, le=100000)
    kcal: float = Field(default=0, ge=0)
    protein: float = Field(default=0, ge=0)
    carbs: float = Field(default=0, ge=0)
    fat: float = Field(default=0, ge=0)
    fiber: float = Field(default=0, ge=0)
    sugar: float = Field(default=0, ge=0)
    sat_fat: float = Field(default=0, ge=0)
    sodium: float = Field(default=0, ge=0)


def _write_entry(conn, user_id: int, food: dict, body, entry_id: Optional[int] = None) -> dict:
    grams = _resolve_grams(food, body.amount, body.unit, body.serving_id, conn)
    macros = _scale(food, grams)
    if body.meal not in MEALS:
        raise HTTPException(400, f"meal must be one of {', '.join(MEALS)}")

    params = (
        body.date, body.meal, food["id"], food["name"], food.get("brand"),
        body.amount, body.unit, body.serving_id, grams,
        macros["kcal"], macros["protein"], macros["carbs"], macros["fat"],
        macros["fiber"], macros["sugar"], macros["sat_fat"], macros["sodium"],
    )
    if entry_id is None:
        return conn.execute(
            """INSERT INTO log_entries (user_id, date, meal, food_id, food_name, brand,
                                        amount, unit, serving_id, grams,
                                        kcal, protein, carbs, fat, fiber, sugar, sat_fat, sodium)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (user_id, *params),
        ).fetchone()
    return conn.execute(
        """UPDATE log_entries SET date=%s, meal=%s, food_id=%s, food_name=%s, brand=%s,
               amount=%s, unit=%s, serving_id=%s, grams=%s,
               kcal=%s, protein=%s, carbs=%s, fat=%s, fiber=%s, sugar=%s, sat_fat=%s, sodium=%s
           WHERE id=%s AND user_id=%s RETURNING *""",
        (*params, entry_id, user_id),
    ).fetchone()


def _rewrite_inline_entry(conn, user_id: int, existing: dict, body) -> dict:
    """Patch an entry that has no food row behind it.

    Covers both a quick log (never had one) and an entry whose food was later
    removed. In both cases the stored snapshot is the only record of what was
    eaten, so a portion change rescales it proportionally instead of
    re-deriving it from a food that is not there.
    """
    if body.unit is not None and body.unit != existing["unit"]:
        raise HTTPException(409, "This entry has no food behind it, so its unit cannot change")
    if body.serving_id is not None:
        raise HTTPException(409, "This entry has no food behind it, so it has no servings")

    meal = body.meal or existing["meal"]
    if meal not in MEALS:
        raise HTTPException(400, f"meal must be one of {', '.join(MEALS)}")

    amount = body.amount if body.amount is not None else existing["amount"]
    # Guard against a zero stored amount, which would make the ratio undefined.
    factor = (amount / existing["amount"]) if existing["amount"] else 1.0
    scaled = {field: round(existing[field] * factor, 2) for field in MACRO_FIELDS}

    return conn.execute(
        """UPDATE log_entries SET date=%s, meal=%s, amount=%s, grams=%s,
               kcal=%s, protein=%s, carbs=%s, fat=%s, fiber=%s, sugar=%s, sat_fat=%s, sodium=%s
           WHERE id=%s AND user_id=%s RETURNING *""",
        (
            body.date or existing["date"], meal, amount,
            round(existing["grams"] * factor, 2),
            scaled["kcal"], scaled["protein"], scaled["carbs"], scaled["fat"],
            scaled["fiber"], scaled["sugar"], scaled["sat_fat"], scaled["sodium"],
            existing["id"], user_id,
        ),
    ).fetchone()


def _targets(conn, user_id: int) -> dict:
    row = conn.execute("SELECT * FROM targets WHERE user_id=%s", (user_id,)).fetchone()
    if row:
        return row
    return conn.execute(
        "INSERT INTO targets (user_id) VALUES (%s) ON CONFLICT (user_id) DO UPDATE "
        "SET user_id = EXCLUDED.user_id RETURNING *",
        (user_id,),
    ).fetchone()


def _day_burn(conn, user_id: int, day: date) -> dict:
    """Burn for a day: manual override wins, else the cached MET estimate."""
    override = conn.execute(
        "SELECT kcal FROM burn_overrides WHERE user_id=%s AND date=%s", (user_id, day)
    ).fetchone()
    cached = conn.execute(
        "SELECT burn_kcal, burn_detail, fetched_at FROM workout_cache WHERE user_id=%s AND date=%s",
        (user_id, day),
    ).fetchone()

    if override:
        return {
            "kcal": override["kcal"],
            "detail": cached["burn_detail"] if cached else [],
            "source": "manual",
            "fetched_at": cached["fetched_at"] if cached else None,
        }
    if cached:
        return {
            "kcal": cached["burn_kcal"],
            "detail": cached["burn_detail"],
            "source": "estimate",
            "fetched_at": cached["fetched_at"],
        }
    return {"kcal": 0.0, "detail": [], "source": "none", "fetched_at": None}


@app.get("/api/log")
def get_day(
    day: Optional[date] = Query(default=None, alias="date"),
    current_user: dict = Depends(get_current_user),
):
    day = day or date.today()
    user_id = _uid(current_user)
    with get_conn() as conn:
        entries = conn.execute(
            "SELECT * FROM log_entries WHERE user_id=%s AND date=%s ORDER BY created_at",
            (user_id, day),
        ).fetchall()
        targets = _targets(conn, user_id)
        burn = _day_burn(conn, user_id, day)

    totals = {field: round(sum(e[field] for e in entries), 1) for field in MACRO_FIELDS}
    by_meal = {meal: [e for e in entries if e["meal"] == meal] for meal in MEALS}

    # Exercise raises the budget rather than lowering the intake number.
    kcal_target = targets["kcal"] + (burn["kcal"] if targets["add_exercise_to_target"] else 0)

    return {
        "date": day,
        "entries": entries,
        "by_meal": by_meal,
        "totals": totals,
        "targets": targets,
        "burn": burn,
        "kcal_target": round(kcal_target, 1),
        "kcal_remaining": round(kcal_target - totals["kcal"], 1),
    }


@app.post("/api/log", status_code=201)
def add_entry(body: LogEntryIn, current_user: dict = Depends(get_current_user)):
    user_id = _uid(current_user)
    with get_conn() as conn:
        food = _get_food(conn, body.food_id, user_id)
        return _write_entry(conn, user_id, food, body)


@app.post("/api/log/quick", status_code=201)
def quick_log(body: QuickLogIn, current_user: dict = Depends(get_current_user)):
    """Log a portion by description, without creating a food row for it.

    For the things a food database is no help with: a restaurant burrito, a
    friend's cooking, a photo of a plate. food_id stays NULL and the macro
    columns carry the whole entry — which is already what they do for every
    other row, since every log entry is a snapshot.

    Deliberately not a custom food: saving one of these per meal would fill the
    Foods list with things never eaten twice. Use POST /api/foods for a staple.
    """
    if not body.name.strip():
        raise HTTPException(400, "Name is required")
    if body.meal not in MEALS:
        raise HTTPException(400, f"meal must be one of {', '.join(MEALS)}")

    with get_conn() as conn:
        return conn.execute(
            """INSERT INTO log_entries (user_id, date, meal, food_id, food_name, brand,
                                        amount, unit, serving_id, grams,
                                        kcal, protein, carbs, fat, fiber, sugar, sat_fat, sodium)
               VALUES (%s,%s,%s,NULL,%s,%s,1,'serving',NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING *""",
            (
                _uid(current_user), body.date, body.meal, body.name.strip(), body.brand,
                body.grams,
                body.kcal, body.protein, body.carbs, body.fat,
                body.fiber, body.sugar, body.sat_fat, body.sodium,
            ),
        ).fetchone()


@app.patch("/api/log/{entry_id}")
def update_entry(entry_id: int, body: LogEntryPatch, current_user: dict = Depends(get_current_user)):
    user_id = _uid(current_user)
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM log_entries WHERE id=%s AND user_id=%s", (entry_id, user_id)
        ).fetchone()
        if not existing:
            raise HTTPException(404, "Entry not found")
        if existing["food_id"] is None:
            return _rewrite_inline_entry(conn, user_id, existing, body)

        merged = LogEntryIn(
            food_id=existing["food_id"],
            date=body.date or existing["date"],
            meal=body.meal or existing["meal"],
            amount=body.amount if body.amount is not None else existing["amount"],
            unit=body.unit or existing["unit"],
            serving_id=body.serving_id if body.serving_id is not None else existing["serving_id"],
        )
        food = _get_food(conn, merged.food_id, user_id)
        return _write_entry(conn, user_id, food, merged, entry_id=entry_id)


@app.delete("/api/log/{entry_id}", status_code=204)
def delete_entry(entry_id: int, current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        deleted = conn.execute(
            "DELETE FROM log_entries WHERE id=%s AND user_id=%s", (entry_id, _uid(current_user))
        )
        if deleted.rowcount == 0:
            raise HTTPException(404, "Entry not found")


@app.post("/api/log/copy")
def copy_day(
    from_date: date = Body(...),
    to_date: date = Body(...),
    meal: Optional[str] = Body(default=None),
    current_user: dict = Depends(get_current_user),
):
    """Re-log a previous day. Snapshots are copied verbatim — no re-derivation."""
    user_id = _uid(current_user)
    with get_conn() as conn:
        copied = conn.execute(
            """INSERT INTO log_entries (user_id, date, meal, food_id, food_name, brand,
                                        amount, unit, serving_id, grams,
                                        kcal, protein, carbs, fat, fiber, sugar, sat_fat, sodium)
               SELECT user_id, %s, meal, food_id, food_name, brand,
                      amount, unit, serving_id, grams,
                      kcal, protein, carbs, fat, fiber, sugar, sat_fat, sodium
               FROM log_entries
               WHERE user_id=%s AND date=%s AND (%s::text IS NULL OR meal = %s)""",
            (to_date, user_id, from_date, meal, meal),
        )
        return {"copied": copied.rowcount}


# ── Targets ───────────────────────────────────────────────────────────────────

class TargetsIn(BaseModel):
    kcal: float = Field(ge=0, le=20000)
    protein: float = Field(ge=0, le=2000)
    carbs: float = Field(ge=0, le=2000)
    fat: float = Field(ge=0, le=2000)
    fiber: float = Field(default=30, ge=0, le=500)
    sugar: float = Field(default=60, ge=0, le=2000)
    sat_fat: float = Field(default=22, ge=0, le=500)
    sodium: float = Field(default=2300, ge=0, le=50000)
    add_exercise_to_target: bool = True


@app.get("/api/targets")
def get_targets(current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        return _targets(conn, _uid(current_user))


@app.put("/api/targets")
def put_targets(body: TargetsIn, current_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        return conn.execute(
            """INSERT INTO targets (user_id, kcal, protein, carbs, fat, fiber, sugar,
                                    sat_fat, sodium, add_exercise_to_target)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (user_id) DO UPDATE SET
                   kcal=EXCLUDED.kcal, protein=EXCLUDED.protein, carbs=EXCLUDED.carbs,
                   fat=EXCLUDED.fat, fiber=EXCLUDED.fiber, sugar=EXCLUDED.sugar,
                   sat_fat=EXCLUDED.sat_fat, sodium=EXCLUDED.sodium,
                   add_exercise_to_target=EXCLUDED.add_exercise_to_target
               RETURNING *""",
            (
                _uid(current_user), body.kcal, body.protein, body.carbs, body.fat,
                body.fiber, body.sugar, body.sat_fat, body.sodium, body.add_exercise_to_target,
            ),
        ).fetchone()


# ── Stats ─────────────────────────────────────────────────────────────────────

@app.get("/api/stats")
def stats(days: int = Query(default=30, ge=1, le=365), current_user: dict = Depends(get_current_user)):
    user_id = _uid(current_user)
    since = date.today() - timedelta(days=days - 1)
    with get_conn() as conn:
        daily = conn.execute(
            """SELECT date,
                      round(sum(kcal)::numeric, 1)    AS kcal,
                      round(sum(protein)::numeric, 1) AS protein,
                      round(sum(carbs)::numeric, 1)   AS carbs,
                      round(sum(fat)::numeric, 1)     AS fat
               FROM log_entries WHERE user_id=%s AND date >= %s
               GROUP BY date ORDER BY date""",
            (user_id, since),
        ).fetchall()
        weights = conn.execute(
            "SELECT date, weight FROM bodyweight_cache WHERE user_id=%s AND date >= %s ORDER BY date",
            (user_id, since),
        ).fetchall()
        burns = conn.execute(
            "SELECT date, burn_kcal FROM workout_cache WHERE user_id=%s AND date >= %s ORDER BY date",
            (user_id, since),
        ).fetchall()
        targets = _targets(conn, user_id)
    return {"daily": daily, "bodyweight": weights, "burn": burns, "targets": targets}


# ── WorkoutWebHelper integration ──────────────────────────────────────────────

@app.get("/api/workout/status")
def workout_status(current_user: dict = Depends(get_current_user)):
    return {"enabled": workout_rpc.enabled(), "url": workout_rpc.WORKOUT_API_URL or None}


@app.post("/api/workout/sync")
async def workout_sync(
    days: int = Query(default=30, ge=1, le=120),
    current_user: dict = Depends(get_current_user),
):
    """Pull bodyweight + sessions over RPC and recompute the burn estimates.

    Never raises on upstream failure — the cached values simply stay put, which
    is the whole reason the cache exists.
    """
    if not workout_rpc.enabled():
        raise HTTPException(503, "Workout integration is not configured")
    user_id = _uid(current_user)

    try:
        bodyweight = await workout_rpc.fetch_bodyweight()
        sessions = await workout_rpc.fetch_sessions()
    except Exception as exc:
        log.warning("Workout sync failed: %s", exc)
        raise HTTPException(502, "Could not reach the workout app")

    cutoff = date.today() - timedelta(days=days - 1)

    def _store():
        by_day: dict[date, list] = {}
        for session in sessions:
            try:
                day = date.fromisoformat(str(session["date"])[:10])
            except (ValueError, KeyError, TypeError):
                continue
            if day < cutoff:
                continue
            by_day.setdefault(day, []).append(session)

        with get_conn() as conn:
            for entry in bodyweight:
                try:
                    day = date.fromisoformat(str(entry["date"])[:10])
                except (ValueError, KeyError, TypeError):
                    continue
                conn.execute(
                    """INSERT INTO bodyweight_cache (user_id, date, weight)
                       VALUES (%s,%s,%s)
                       ON CONFLICT (user_id, date) DO UPDATE
                       SET weight = EXCLUDED.weight, fetched_at = now()""",
                    (user_id, day, entry["weight"]),
                )

            for day, day_sessions in by_day.items():
                weight_lb = workout_rpc.bodyweight_on(day, bodyweight)
                detail = [
                    workout_rpc.estimate_session_burn(s, weight_lb) for s in day_sessions
                ]
                total = round(sum(d["kcal"] for d in detail), 1)
                conn.execute(
                    """INSERT INTO workout_cache (user_id, date, sessions, burn_kcal, burn_detail)
                       VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (user_id, date) DO UPDATE
                       SET sessions = EXCLUDED.sessions,
                           burn_kcal = EXCLUDED.burn_kcal,
                           burn_detail = EXCLUDED.burn_detail,
                           fetched_at = now()""",
                    (user_id, day, Json(day_sessions), total, Json(detail)),
                )
        return len(by_day)

    synced_days = await run_in_threadpool(_store)
    return {"ok": True, "days": synced_days, "weigh_ins": len(bodyweight)}


@app.get("/api/bodyweight")
def get_bodyweight(
    days: int = Query(default=180, ge=1, le=3650),
    current_user: dict = Depends(get_current_user),
):
    since = date.today() - timedelta(days=days - 1)
    with get_conn() as conn:
        return conn.execute(
            "SELECT date, weight FROM bodyweight_cache WHERE user_id=%s AND date >= %s ORDER BY date",
            (_uid(current_user), since),
        ).fetchall()


@app.post("/api/bodyweight", status_code=201)
async def log_bodyweight(
    weight: float = Body(..., gt=0, le=1500),
    day: Optional[date] = Body(default=None, alias="date"),
    current_user: dict = Depends(get_current_user),
):
    """Write through to WorkoutWebHelper, which owns bodyweight for both apps.

    The local row is only a cache, so it is written after the remote call
    succeeds — otherwise the two apps would silently disagree.
    """
    day = day or date.today()
    if not workout_rpc.enabled():
        raise HTTPException(503, "Workout integration is not configured")
    try:
        await workout_rpc.push_bodyweight(day, weight)
    except Exception as exc:
        log.warning("Bodyweight push failed: %s", exc)
        raise HTTPException(502, "Could not save to the workout app")

    def _cache():
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO bodyweight_cache (user_id, date, weight) VALUES (%s,%s,%s)
                   ON CONFLICT (user_id, date) DO UPDATE
                   SET weight = EXCLUDED.weight, fetched_at = now()""",
                (_uid(current_user), day, weight),
            )

    await run_in_threadpool(_cache)
    return {"date": day, "weight": weight}


@app.put("/api/burn")
def override_burn(
    day: date = Body(..., alias="date"),
    kcal: Optional[float] = Body(default=None, ge=0, le=20000),
    current_user: dict = Depends(get_current_user),
):
    """Set or clear a manual burn figure for a day (null kcal clears it)."""
    user_id = _uid(current_user)
    with get_conn() as conn:
        if kcal is None:
            conn.execute(
                "DELETE FROM burn_overrides WHERE user_id=%s AND date=%s", (user_id, day)
            )
        else:
            conn.execute(
                """INSERT INTO burn_overrides (user_id, date, kcal) VALUES (%s,%s,%s)
                   ON CONFLICT (user_id, date) DO UPDATE SET kcal = EXCLUDED.kcal""",
                (user_id, day, kcal),
            )
        return _day_burn(conn, user_id, day)


# ── Health + SPA ──────────────────────────────────────────────────────────────

@app.get("/health", include_in_schema=False)
def health():
    return {"ok": True}


_FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"
_INDEX = _FRONTEND_DIST / "index.html"

if (_FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="spa-assets")


@app.get("/", include_in_schema=False)
def serve_root():
    if _INDEX.exists():
        return FileResponse(str(_INDEX))
    return {"error": "Frontend not built. Run `npm run build` in frontend/."}


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str, request: Request):
    """Client-side routes fall through to index.html; unknown API paths 404."""
    if full_path.startswith(("api/", "auth/")):
        raise HTTPException(404, "Not found")
    if _INDEX.exists():
        return FileResponse(str(_INDEX))
    raise HTTPException(404, "Not found")
