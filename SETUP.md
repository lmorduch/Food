# Deploying Macros

The Railway project, the Postgres service and the app service already exist.
This is what is left, in the order it has to happen, plus why the order matters.

Nothing here contains a secret. Real values live in Railway → Macros →
Variables, and in your local untracked `.env`. This repo is public: do not
commit a token, a key, or an email address to it.

Below, `<domain>` means the app service's Railway domain, which is on the
service's Settings → Networking page.

---

## 1. Lock down who can sign in

```
ALLOWED_EMAILS=<your address>[,another@example.com]
```

**An empty value lets any Google account sign in.** Set it before OAuth, not
after: until step 2 nobody can sign in at all, which is the only reason the
gap is safe right now.

## 2. Google OAuth

Create an OAuth client in the Google Cloud Console and set:

```
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

Register this exact redirect URI on the client:

```
https://<domain>/auth/callback
```

It is built in `backend/auth.py` as `f"{BACKEND_URL}/auth/callback"`, so it
follows `BACKEND_URL`. If you ever move the app to a custom domain, update
`BACKEND_URL` and `FRONTEND_URL` and register the new URI, or login breaks
with `redirect_uri_mismatch`.

## 3. Sign in once — this step is not optional

**The user row is created only by the OAuth callback** (`backend/main.py`,
the `INSERT INTO users` in the auth exchange). Nothing else creates one.

`ADMIN_API_USER_ID` is the user that token-authenticated callers act as. Until
you have signed in, that user does not exist, so every user-scoped endpoint
returns 500 on a foreign-key violation — `/api/log`, `/api/targets`,
`/api/stats` and most MCP tools. Endpoints that touch no user row
(`/health`, `/api/foods/custom`, barcode and search) work before this.

After signing in, check that the id matches:

```sql
SELECT id, email FROM users ORDER BY id;
```

It is `1` for the first account. If it is not, set `ADMIN_API_USER_ID` to
whatever it actually is.

Do **not** insert a user row by hand to skip this. The callback looks accounts
up by `google_id`; a hand-made row has the wrong one, so your real sign-in
creates a *second* user and your data ends up split across two ids.

## 4. A real USDA key

```
USDA_API_KEY=
```

Free at <https://fdc.nal.usda.gov/api-key-signup.html>. `DEMO_KEY` works but is
shared and heavily rate limited, so search fails intermittently under it.

## 5. Optional: the workout integration

```
WORKOUT_API_URL=https://<workout-domain>
WORKOUT_ADMIN_TOKEN=
```

`WORKOUT_ADMIN_TOKEN` must equal `ADMIN_API_TOKEN` on the WorkoutWebHelper
service, which also needs its own `ADMIN_API_USER_ID` set. Leave both blank and
the integration is simply off: `/api/workout/status` reports `enabled: false`,
bodyweight write-through returns 503, and every day renders with no burn.

---

## Already set

`DATABASE_URL` (as the reference `${{Postgres.DATABASE_URL}}` — Railway does
not inject Postgres vars into other services), `JWT_SECRET`, `ADMIN_API_TOKEN`,
`ADMIN_API_USER_ID`, `BACKEND_URL`, `FRONTEND_URL`, `OFF_HOSTS`,
`OFF_USER_AGENT`, `DEFAULT_BODYWEIGHT_LB`, `STRENGTH_MET`.

`OFF_USER_AGENT` carries no contact address. OpenFoodFacts asks that clients
include one; add it there if you want to be a good citizen of their API.

## Deploy

The service tracks a branch of this repo and builds on push — there is no
`railway up` step. `railway.toml` sets the health check to `/health`, which is
deliberately unauthenticated: Railway needs a 2xx, and an auth-gated route
returns 401 and reads as unhealthy.

The Dockerfile builds the frontend and has FastAPI serve it from
`frontend/dist`, so it is one service, not two. The frontend calls the API on
its own origin, so it needs no build-time configuration.

---

## MCP server

`mcp_server/` exposes the API as agent tools so food can be logged by
describing it. See `mcp_server/README.md` for the tools themselves.

```json
{
  "mcpServers": {
    "macros": {
      "command": "python",
      "args": ["/absolute/path/to/Food/mcp_server/server.py"],
      "env": {
        "MACROS_API_URL": "https://<domain>",
        "ADMIN_API_TOKEN": "<the value from Railway>"
      }
    }
  }
}
```

Needs `pip install "mcp[cli]" httpx`. The token must match `ADMIN_API_TOKEN` on
the service, and the service must also have `ADMIN_API_USER_ID` set — the
backend ignores the header entirely unless both are present, so it fails
closed.

Step 3 gates this: before you have signed in once, `get_day` and anything that
logs will 500, while `search_foods` and `scan_barcode` already work.
