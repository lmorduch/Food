# Macros MCP server

Exposes the Macros API as agent tools, authenticated with `X-Admin-Token` so no
browser session is needed. The point is to record food by describing it —
"I ate a burrito from the taqueria" — instead of tapping through the app.

## Env

- `MACROS_API_URL` — the deployed Railway domain, e.g. `https://macros-production.up.railway.app`.
- `ADMIN_API_TOKEN` — must match the value set on that Railway service.

The backend ignores the header entirely unless both `ADMIN_API_TOKEN` and
`ADMIN_API_USER_ID` are set on the server, so it fails closed.

## Run

    pip install "mcp[cli]" httpx
    MACROS_API_URL=... ADMIN_API_TOKEN=... python mcp_server/server.py

## Tools

| Tool | What it does |
|------|--------------|
| `get_day` | What is logged for a day, with totals, targets and what is left. Entry ids come from here. |
| `search_foods` | Custom foods, then the local cache, then OpenFoodFacts and USDA. |
| `scan_barcode` | A packaged product by barcode. A miss returns guidance, not an error. |
| `log_food` | A portion of a food that exists, in grams or servings. |
| `quick_log` | A portion by description, with no food row. |
| `edit_entry` | Correct a portion, meal or day. |
| `delete_entry` | Remove an entry. |
| `create_custom_food` | Save a staple, macros per 100 g. |
| `get_stats` | Daily kcal and macros, with bodyweight and workout burn. |

## quick_log vs create_custom_food

`quick_log` takes macros **for the portion as eaten**; `create_custom_food`
takes them **per 100 g**, as a nutrition label gives them.

Use `quick_log` for a one-off — a restaurant meal, a photo of a plate. It
writes a log entry with `food_id` NULL and leaves the Foods list alone, so a
month of estimates does not bury the staples. Use `create_custom_food` for
something eaten repeatedly, so later portions scale exactly.

Prefer `search_foods` over either when a real match exists: a food row carries
per-100 g macros, so any portion is exact rather than estimated.

## Corrections

An entry from `quick_log` has no food behind it, so `edit_entry` rescales its
stored macros proportionally — "half that" is `amount=0.5` against the
original `1`. An entry backed by a food re-derives from the food instead.
Either way `delete_entry` undoes a mistake outright.

## Notes

Logging tools are not gated behind `dry_run`, unlike the workout server's
structural edits: a log entry is additive and `delete_entry` reverses it, and
a confirmation step would defeat the point of the thing.

Failures are raised as `ToolError`, which the MCP SDK relays verbatim. Any
other exception type reaches the caller as a bare "Error executing tool
<name>" with the reason stripped out.
