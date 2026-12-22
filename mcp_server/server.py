# ABOUTME: MCP server exposing Macros' API as agent tools, so food can be
# ABOUTME: recorded by describing it instead of tapping through the app.

import os
import sys
from datetime import date as _date
from typing import Any

import httpx
from mcp.server import MCPServer
# ToolError is the only failure the SDK relays verbatim: every other exception
# reaches the caller as "Error executing tool <name>" with the reason stripped,
# which is useless to an agent that has to read the reason and correct itself.
from mcp.server.mcpserver.exceptions import ToolError

BASE = os.getenv("MACROS_API_URL", "").rstrip("/")
TOKEN = os.getenv("ADMIN_API_TOKEN", "")

mcp = MCPServer("macros")

MEALS = ("breakfast", "lunch", "dinner", "snack")


def _call(method: str, path: str, **kw) -> Any:
    if not BASE:
        raise ToolError("MACROS_API_URL is not set — the server has no app to talk to.")
    if not TOKEN:
        raise ToolError("ADMIN_API_TOKEN is not set — the server cannot authenticate.")
    r = httpx.request(
        method,
        f"{BASE}/api{path}",
        headers={"X-Admin-Token": TOKEN, "Content-Type": "application/json"},
        timeout=30,
        **kw,
    )
    if r.status_code >= 400:
        raise ToolError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
    return r.json() if r.content else {"ok": True}


def _today(day: str | None) -> str:
    return day or _date.today().isoformat()


def _check_meal(meal: str) -> str:
    if meal not in MEALS:
        raise ToolError(f"meal must be one of {', '.join(MEALS)}")
    return meal


def _fmt_entry(e: dict) -> str:
    """One log line. Flags entries with no food row, since those cannot be rescaled
    against a food and are corrected by amount ratio or by deleting them."""
    weight = f'{e["grams"]:g}g' if e["grams"] else f'{e["amount"]:g} {e["unit"]}'
    loose = "" if e.get("food_id") else "  (no food row)"
    return (f'  [{e["id"]}] {e["meal"]:<9} {e["food_name"]} — {weight}: '
            f'{e["kcal"]:.0f} kcal, {e["protein"]:.0f}p {e["carbs"]:.0f}c {e["fat"]:.0f}f{loose}')


def _fmt_food(f: dict) -> str:
    brand = f' ({f["brand"]})' if f.get("brand") else ""
    serving = f' | serving {f["serving_grams"]:g}g' if f.get("serving_grams") else ""
    return (f'  {f["id"]}: {f["name"]}{brand} [{f["source"]}] — per 100g: '
            f'{f["kcal_100"]:.0f} kcal, {f["protein_100"]:.0f}p {f["carbs_100"]:.0f}c '
            f'{f["fat_100"]:.0f}f{serving}')


@mcp.tool()
def get_day(date: str | None = None) -> str:
    """What is logged for a day, with totals, targets and what is left.

    Defaults to today. Entry ids in the output are what edit_entry and
    delete_entry take.
    """
    d = _call("GET", f"/log?date={_today(date)}")
    t, tg, burn = d["totals"], d["targets"], d["burn"]
    head = [
        f'{d["date"]}',
        f'  {t["kcal"]:.0f} / {d["kcal_target"]:.0f} kcal  ({d["kcal_remaining"]:.0f} left)',
        f'  protein {t["protein"]:.0f}/{tg["protein"]:.0f}  '
        f'carbs {t["carbs"]:.0f}/{tg["carbs"]:.0f}  fat {t["fat"]:.0f}/{tg["fat"]:.0f}  '
        f'fiber {t["fiber"]:.0f}/{tg["fiber"]:.0f}',
    ]
    if burn["source"] != "none":
        head.append(f'  workout burn {burn["kcal"]:.0f} kcal ({burn["source"]})')
    if not d["entries"]:
        return "\n".join([*head, "  (nothing logged)"])
    rows = []
    for meal in MEALS:
        items = d["by_meal"].get(meal) or []
        if items:
            rows.append(f'\n  -- {meal} --')
            rows.extend(_fmt_entry(e) for e in items)
    return "\n".join([*head, *rows])


@mcp.tool()
def search_foods(query: str, limit: int = 15) -> str:
    """Search custom foods, the local cache, then OpenFoodFacts and USDA.

    Returns food ids for log_food. Prefer a real match over quick_log when one
    exists: a food row carries per-100g macros, so any portion is exact.
    """
    r = _call("GET", f"/foods/search?q={httpx.URL(query)}&limit={limit}")
    results = r["results"]
    if not results:
        return f"No match for {query!r}. Use quick_log to record it by description."
    return (f'{len(results)} result(s), {r["upstream_count"]} from upstream:\n'
            + "\n".join(_fmt_food(f) for f in results))


@mcp.tool()
def scan_barcode(barcode: str) -> str:
    """Look up a packaged product by its barcode (6-14 digits)."""
    try:
        r = _call("GET", f"/foods/barcode/{barcode.strip()}")
    except ToolError as exc:
        if "404" in str(exc):
            return (f"No product found for {barcode}. Create it with create_custom_food "
                    f"(pass barcode={barcode}) so the next scan hits.")
        raise
    cached = " (from cache)" if r["cached"] else ""
    return f'Found{cached}:\n{_fmt_food(r["food"])}'


@mcp.tool()
def log_food(food_id: int, amount: float, unit: str = "g", meal: str = "snack",
             date: str | None = None, serving_id: int | None = None) -> str:
    """Log a portion of a food that exists in the database.

    unit is 'g' or 'serving'. With 'serving', pass serving_id from the food's
    servings, or leave it out to use the food's default serving weight.
    Additive and reversible — delete_entry undoes it.
    """
    payload = {"food_id": food_id, "date": _today(date), "meal": _check_meal(meal),
               "amount": amount, "unit": unit}
    if serving_id is not None:
        payload["serving_id"] = serving_id
    e = _call("POST", "/log", json=payload)
    return f'Logged:\n{_fmt_entry(e)}'


@mcp.tool()
def quick_log(name: str, kcal: float, protein: float = 0, carbs: float = 0, fat: float = 0,
              meal: str = "snack", date: str | None = None, grams: float = 0,
              brand: str | None = None, fiber: float = 0, sugar: float = 0,
              sat_fat: float = 0, sodium: float = 0) -> str:
    """Log a portion by description, with no food row — for a restaurant meal,
    a photo of a plate, someone else's cooking.

    Macros are for THE PORTION AS EATEN, not per 100g. grams is optional; leave
    it 0 when the weight is genuinely unknown rather than guessing it.

    Say the estimate back to the user: these numbers are an estimate and they
    are the only record of that meal, so they should get the chance to correct
    them with edit_entry.
    """
    e = _call("POST", "/log/quick", json={
        "name": name, "date": _today(date), "meal": _check_meal(meal), "brand": brand,
        "grams": grams, "kcal": kcal, "protein": protein, "carbs": carbs, "fat": fat,
        "fiber": fiber, "sugar": sugar, "sat_fat": sat_fat, "sodium": sodium,
    })
    return f'Logged (estimate):\n{_fmt_entry(e)}'


@mcp.tool()
def edit_entry(entry_id: int, amount: float | None = None, meal: str | None = None,
               date: str | None = None) -> str:
    """Correct a logged entry's portion, meal or day.

    For an entry backed by a food, the macros are re-derived from that food.
    For one with no food row, they are rescaled proportionally — so 'half that'
    is amount=0.5 against the original amount of 1.
    """
    payload: dict[str, Any] = {}
    if amount is not None:
        payload["amount"] = amount
    if meal is not None:
        payload["meal"] = _check_meal(meal)
    if date is not None:
        payload["date"] = date
    if not payload:
        raise ToolError("Nothing to change — pass amount, meal or date.")
    e = _call("PATCH", f"/log/{entry_id}", json=payload)
    return f'Updated:\n{_fmt_entry(e)}'


@mcp.tool()
def delete_entry(entry_id: int) -> str:
    """Remove a logged entry. Ids come from get_day."""
    _call("DELETE", f"/log/{entry_id}")
    return f"Deleted entry {entry_id}."


@mcp.tool()
def create_custom_food(name: str, kcal: float, protein: float = 0, carbs: float = 0,
                       fat: float = 0, brand: str | None = None, barcode: str | None = None,
                       serving_grams: float | None = None, serving_label: str | None = None,
                       fiber: float = 0, sugar: float = 0, sat_fat: float = 0,
                       sodium: float = 0) -> str:
    """Save a food to the database. Macros are PER 100 g, as nutrition labels give them.

    Worth doing for a staple eaten repeatedly, so later portions scale exactly.
    For a one-off, use quick_log instead and leave the Foods list alone.
    """
    f = _call("POST", "/foods", json={
        "name": name, "brand": brand, "barcode": barcode,
        "serving_grams": serving_grams, "serving_label": serving_label,
        "kcal": kcal, "protein": protein, "carbs": carbs, "fat": fat,
        "fiber": fiber, "sugar": sugar, "sat_fat": sat_fat, "sodium": sodium, "servings": [],
    })
    return f'Created:\n{_fmt_food(f)}'


@mcp.tool()
def get_stats(days: int = 14) -> str:
    """Daily kcal and macros over the last N days, with bodyweight and workout burn."""
    s = _call("GET", f"/stats?days={days}")
    if not s["daily"]:
        return f"Nothing logged in the last {days} days."
    weights = {w["date"]: w["weight"] for w in s["bodyweight"]}
    burns = {b["date"]: b["burn_kcal"] for b in s["burn"]}
    tg = s["targets"]
    rows = [f'target {tg["kcal"]:.0f} kcal / {tg["protein"]:.0f}p']
    for d in s["daily"]:
        extra = ""
        if d["date"] in weights:
            extra += f'  {weights[d["date"]]:g}lb'
        if burns.get(d["date"]):
            extra += f'  burn {burns[d["date"]]:.0f}'
        rows.append(f'  {d["date"]}  {float(d["kcal"]):>6.0f} kcal  '
                    f'{float(d["protein"]):>4.0f}p {float(d["carbs"]):>4.0f}c '
                    f'{float(d["fat"]):>3.0f}f{extra}')
    return "\n".join(rows)


if __name__ == "__main__":
    if not BASE or not TOKEN:
        print("MACROS_API_URL and ADMIN_API_TOKEN must both be set", file=sys.stderr)
    mcp.run()
