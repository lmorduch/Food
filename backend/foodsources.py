# ABOUTME: Clients for the two upstream food databases — OpenFoodFacts and USDA FoodData Central.
# ABOUTME: Everything is normalised to one shape: macros per 100 g, so callers never branch on source.

import asyncio
import logging
import os
import re

import httpx

log = logging.getLogger(__name__)

# OpenFoodFacts blocks generic user agents and asks for a contact address.
# Set OFF_USER_AGENT in .env to add one — this repo is public, so no address
# is baked into the committed default.
USER_AGENT = os.getenv("OFF_USER_AGENT", "Macros/1.0 (personal nutrition tracker)")

# DEMO_KEY works but is aggressively rate limited (and shared with the world).
# Get a free key at https://fdc.nal.usda.gov/api-key-signup.html
USDA_API_KEY = os.getenv("USDA_API_KEY", "DEMO_KEY")

# OpenFoodFacts has frequent partial outages — during development .org returned
# 502 on every endpoint while .net served correctly. Each host is tried in turn
# so a single-host outage degrades search instead of breaking it.
OFF_HOSTS = [
    h.strip().rstrip("/")
    for h in os.getenv(
        "OFF_HOSTS", "https://world.openfoodfacts.org,https://world.openfoodfacts.net"
    ).split(",")
    if h.strip()
]
OFF_SEARCH_PATH = "/cgi/search.pl"
OFF_PRODUCT_PATH = "/api/v2/product/{barcode}.json"
USDA_SEARCH = "https://api.nal.usda.gov/fdc/v1/foods/search"

OFF_FIELDS = (
    "code,product_name,product_name_en,brands,quantity,serving_size,"
    "serving_quantity,nutriments"
)

# FoodData Central nutrient IDs. Note these are `nutrientId`, NOT
# `nutrientNumber` — the latter is the INFOODS tag ("203" for protein, "307"
# for sodium) and keying on it silently matches nothing.
USDA_NUTRIENTS = {
    1003: "protein",
    1005: "carbs",      # Carbohydrate, by difference
    1004: "fat",        # Total lipid
    1079: "fiber",
    2000: "sugar",      # Total sugars
    1258: "sat_fat",
    1093: "sodium",     # mg
}

# Energy is the awkward one. Branded foods carry 1008; Foundation foods carry
# only the Atwater variants, so keying on 1008 alone silently yields 0 kcal for
# every whole food. Listed in preference order.
USDA_ENERGY_IDS = (
    1008,  # Energy (kcal)
    2048,  # Energy (Atwater Specific Factors) — per-food coefficients
    2047,  # Energy (Atwater General Factors) — the 4/4/9 approximation
)
USDA_ENERGY_KJ_ID = 1062

MACRO_KEYS = ("kcal", "protein", "carbs", "fat", "fiber", "sugar", "sat_fat", "sodium")

_TIMEOUT = httpx.Timeout(12.0, connect=5.0)


def _blank_macros() -> dict:
    return {k: 0.0 for k in MACRO_KEYS}


def _num(value) -> float | None:
    """Upstream nutrient fields arrive as floats, numeric strings, or junk."""
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    # Guard against the occasional absurd value in crowd-sourced data.
    if n != n or n < 0 or n > 1e6:
        return None
    return n


def _parse_serving_grams(serving_quantity, serving_size: str | None) -> float | None:
    """Grams in one serving, from the structured field or the free-text one."""
    n = _num(serving_quantity)
    if n and 0 < n <= 5000:
        return n
    if not serving_size:
        return None
    # e.g. "30 g", "1 container (170g)", "240 ml"
    match = re.search(r"([\d.]+)\s*(g|ml)\b", serving_size, re.IGNORECASE)
    if match:
        n = _num(match.group(1))
        if n and 0 < n <= 5000:
            return n
    return None


# ── OpenFoodFacts ─────────────────────────────────────────────────────────────

def normalize_off(product: dict) -> dict | None:
    """OFF product JSON -> normalised food, or None if the macros are unusable."""
    nutriments = product.get("nutriments") or {}
    name = (
        product.get("product_name")
        or product.get("product_name_en")
        or ""
    ).strip()
    if not name:
        return None

    macros = _blank_macros()

    kcal = _num(nutriments.get("energy-kcal_100g"))
    if kcal is None:
        kj = _num(nutriments.get("energy_100g")) or _num(nutriments.get("energy-kj_100g"))
        kcal = kj / 4.184 if kj else None
    macros["kcal"] = kcal or 0.0

    macros["protein"] = _num(nutriments.get("proteins_100g")) or 0.0
    macros["carbs"] = _num(nutriments.get("carbohydrates_100g")) or 0.0
    macros["fat"] = _num(nutriments.get("fat_100g")) or 0.0
    macros["fiber"] = _num(nutriments.get("fiber_100g")) or 0.0
    macros["sugar"] = _num(nutriments.get("sugars_100g")) or 0.0
    macros["sat_fat"] = _num(nutriments.get("saturated-fat_100g")) or 0.0

    # OFF reports sodium in grams; salt is sodium x 2.5 when only salt is given.
    sodium_g = _num(nutriments.get("sodium_100g"))
    if sodium_g is None:
        salt_g = _num(nutriments.get("salt_100g"))
        sodium_g = salt_g / 2.5 if salt_g else None
    macros["sodium"] = (sodium_g or 0.0) * 1000

    # A record with no energy AND no protein/carbs/fat is a stub, not a food.
    if macros["kcal"] == 0 and not any(
        macros[k] for k in ("protein", "carbs", "fat")
    ):
        return None

    serving_grams = _parse_serving_grams(
        product.get("serving_quantity"), product.get("serving_size")
    )
    brand = (product.get("brands") or "").split(",")[0].strip() or None

    return {
        "source": "off",
        "source_id": str(product.get("code") or ""),
        "barcode": str(product.get("code") or "") or None,
        "name": name,
        "brand": brand,
        "serving_grams": serving_grams,
        "serving_label": (product.get("serving_size") or "").strip() or None,
        "macros": macros,
    }


async def _off_get(path: str, params: dict) -> dict:
    """GET `path` from the first OpenFoodFacts host that answers.

    A 404 is a real answer (product genuinely absent) and is returned as-is;
    only transport errors and 5xx move on to the next host.
    """
    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        for host in OFF_HOSTS:
            try:
                resp = await client.get(f"{host}{path}", params=params)
            except httpx.HTTPError as exc:
                last_error = exc
                log.warning("OpenFoodFacts host %s unreachable: %s", host, exc)
                continue
            if resp.status_code == 404:
                return {}
            if resp.status_code >= 500:
                last_error = httpx.HTTPStatusError(
                    f"{resp.status_code} from {host}", request=resp.request, response=resp
                )
                log.warning("OpenFoodFacts host %s returned %s", host, resp.status_code)
                continue
            resp.raise_for_status()
            return resp.json()
    raise last_error or RuntimeError("No OpenFoodFacts host configured")


async def off_by_barcode(barcode: str) -> dict | None:
    body = await _off_get(OFF_PRODUCT_PATH.format(barcode=barcode), {"fields": OFF_FIELDS})
    if body.get("status") != 1 or not body.get("product"):
        return None
    return normalize_off(body["product"])


async def off_search(query: str, limit: int = 20) -> list[dict]:
    body = await _off_get(
        OFF_SEARCH_PATH,
        {
            "search_terms": query,
            "search_simple": 1,
            "action": "process",
            "json": 1,
            "page_size": limit,
            "fields": OFF_FIELDS,
        },
    )
    out = []
    for product in body.get("products") or []:
        food = normalize_off(product)
        if food and food["source_id"]:
            out.append(food)
    return out


# ── USDA FoodData Central ─────────────────────────────────────────────────────

def normalize_usda(item: dict) -> dict | None:
    name = (item.get("description") or "").strip()
    if not name:
        return None

    macros = _blank_macros()
    energy: dict[int, float] = {}
    for nutrient in item.get("foodNutrients") or []:
        try:
            nutrient_id = int(nutrient.get("nutrientId") or nutrient.get("id") or 0)
        except (TypeError, ValueError):
            continue
        value = _num(nutrient.get("value"))
        if value is None:
            continue
        unit = (nutrient.get("unitName") or "").upper()

        if nutrient_id in USDA_ENERGY_IDS and unit in ("KCAL", ""):
            energy[nutrient_id] = value
        elif nutrient_id == USDA_ENERGY_KJ_ID and unit == "KJ":
            energy[USDA_ENERGY_KJ_ID] = value / 4.184
        else:
            key = USDA_NUTRIENTS.get(nutrient_id)
            if key:
                macros[key] = value

    for candidate in (*USDA_ENERGY_IDS, USDA_ENERGY_KJ_ID):
        if candidate in energy:
            macros["kcal"] = energy[candidate]
            break
    else:
        # No energy row at all — reconstruct it from the macros (Atwater 4/4/9)
        # rather than logging the food as zero calories.
        macros["kcal"] = round(
            macros["protein"] * 4 + macros["carbs"] * 4 + macros["fat"] * 9, 1
        )

    if macros["kcal"] == 0 and not any(macros[k] for k in ("protein", "carbs", "fat")):
        return None

    serving_grams = None
    if (item.get("servingSizeUnit") or "").lower() in ("g", "ml", "gram"):
        serving_grams = _num(item.get("servingSize"))
    serving_label = (item.get("householdServingFullText") or "").strip() or None

    brand = (item.get("brandName") or item.get("brandOwner") or "").strip() or None
    barcode = (item.get("gtinUpc") or "").strip() or None

    return {
        "source": "usda",
        "source_id": str(item.get("fdcId")),
        "barcode": barcode,
        "name": name,
        "brand": brand,
        "serving_grams": serving_grams,
        "serving_label": serving_label,
        "macros": macros,
    }


async def usda_search(query: str, limit: int = 20) -> list[dict]:
    params = {
        "query": query,
        "api_key": USDA_API_KEY,
        "pageSize": limit,
        # Foundation/SR Legacy first: curated whole foods beat crowd-sourced
        # branded entries when someone types "chicken breast".
        "dataType": "Foundation,SR Legacy,Branded",
    }
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.get(USDA_SEARCH, params=params)
        resp.raise_for_status()
        body = resp.json()

    out = []
    for item in body.get("foods") or []:
        food = normalize_usda(item)
        if food and food["source_id"]:
            out.append(food)
    return out


# ── Combined ──────────────────────────────────────────────────────────────────

async def search_all(query: str, limit: int = 20) -> list[dict]:
    """Query both upstreams concurrently; a failure in one must not sink the other."""
    usda, off = await asyncio.gather(
        usda_search(query, limit),
        off_search(query, limit),
        return_exceptions=True,
    )

    results: list[dict] = []
    for label, chunk in (("usda", usda), ("off", off)):
        if isinstance(chunk, Exception):
            log.warning("%s search failed for %r: %s", label, query, chunk)
            continue
        results.extend(chunk)

    # Same product can appear in both databases; barcode is the reliable key.
    seen_barcodes: set[str] = set()
    deduped = []
    for food in results:
        barcode = food.get("barcode")
        if barcode:
            if barcode in seen_barcodes:
                continue
            seen_barcodes.add(barcode)
        deduped.append(food)
    return deduped
