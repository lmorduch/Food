# Macros

An ad-free Cronometer replacement. Food database with macros, daily calorie and
macro tracking, custom foods, and barcode scanning.

> The repo is `Food`; the app is branded **Macros**. Same thing.

FastAPI + React/TS + Postgres, deployed as a single Railway service.

---

## Features

- **Food database** — OpenFoodFacts (packaged/branded products) and USDA
  FoodData Central (whole foods), merged and de-duplicated by barcode.
- **Daily tracking** — calories plus protein / carbs / fat / fiber / sugar /
  saturated fat / sodium, grouped by meal, against editable targets.
- **Custom foods** — your own entries with per-100 g macros and named portions.
- **Barcode scanning** — camera scan in the browser, with manual entry fallback.
- **Workout integration** — pulls bodyweight and a rough calories-burned
  estimate from the WorkoutWebHelper app over HTTP RPC.

## Architecture notes

**Macros are always stored per 100 g.** Every portion the user picks is one
multiply away, so there is no unit branching anywhere downstream.

**Log entries snapshot their macros at log time.** Editing a custom food does
not silently rewrite last month's totals — a mistake most trackers make.

**Upstream search results are cached into the local `foods` table on the way
through,** so the rest of the app only ever deals in local food ids, and
recents/favourites work without re-querying anyone.

**The apps are independent and talk over HTTP RPC — they do not share a
database.** Macros is an ordinary API client of WorkoutWebHelper, authenticating
with that app's `X-Admin-Token` header. Workout data is cached locally so a day
still renders when the workout app is down; those caches are never the source of
truth and can be dropped and re-synced at any time.

## Local development

```bash
cd backend && python -m venv venv && ./venv/Scripts/pip install -r requirements.txt
cp .env.example .env    # then fill it in
./venv/Scripts/uvicorn main:app --reload
```

```bash
cd frontend && npm install && npm run dev
```

Vite proxies `/api` to `http://localhost:8000`.

## Deploy

Railway, single service, Dockerfile-based. Postgres lives in its own service —
add the reference variable so this one can reach it:

```
DATABASE_URL=${{Postgres.DATABASE_URL}}
```

The schema is created and migrated at startup; there is no separate migration
step.

OAuth redirect URIs must be registered in Google Cloud Console for `localhost`,
the local-network host, and the Railway domain.

## Environment

See `backend/.env.example`. The ones that are easy to get wrong:

| Variable | Notes |
|---|---|
| `DATABASE_URL` | Railway does not auto-inject it — set the reference variable. |
| `ALLOWED_EMAILS` | Empty means **any** Google account can sign in. |
| `USDA_API_KEY` | `DEMO_KEY` is shared and heavily rate limited; get a free key. |
| `OFF_USER_AGENT` | OpenFoodFacts blocks generic user agents. |
| `WORKOUT_API_URL` / `WORKOUT_ADMIN_TOKEN` | Blank disables the workout integration; the app runs fine without it. |

## Verification status

Verified live against the real upstreams: OpenFoodFacts barcode lookup and text
search, USDA search, the macro normalisers (chicken breast 112, cooked white
rice 97, almonds 603 kcal/100 g), and FastAPI route registration.

**Not yet run against a live Postgres** — no local Postgres or Docker was
available in the build environment, so the schema and queries are reviewed but
not executed. First deploy is the real test.
