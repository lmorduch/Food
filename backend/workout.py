# ABOUTME: RPC client for the WorkoutWebHelper app, plus the calories-burned estimator.
# ABOUTME: Macros never touches the workout database — it is an ordinary API consumer.

import logging
import os
from datetime import date

import httpx

log = logging.getLogger(__name__)

# Base URL of the deployed workout app, e.g. https://workout.up.railway.app
WORKOUT_API_URL = os.getenv("WORKOUT_API_URL", "").rstrip("/")
# Must equal ADMIN_API_TOKEN on the WorkoutWebHelper service. That app maps the
# token to a single ADMIN_API_USER_ID, so this integration is deliberately
# single-identity: it syncs Lucas's workout data, not "the current Macros user's".
WORKOUT_ADMIN_TOKEN = os.getenv("WORKOUT_ADMIN_TOKEN", "")

LB_PER_KG = 2.20462262
DEFAULT_BODYWEIGHT_LB = float(os.getenv("DEFAULT_BODYWEIGHT_LB", "180"))

_TIMEOUT = httpx.Timeout(8.0, connect=4.0)

# Compendium-of-Physical-Activities MET values, rounded. These are estimates of
# an estimate — good enough to rank a hard session above an easy one, not good
# enough to budget a cut around.
CARDIO_METS = {
    "run": 9.8,
    "walk": 3.5,
    "hike": 6.0,
    "cycle": 7.5,
    "row": 7.0,
    "swim": 7.0,
    "elliptical": 5.0,
    "stairs": 9.0,
    "other": 5.0,
}
# Resistance training: 3.5 general / 6.0 vigorous. Lifting with real rest
# periods sits in between.
STRENGTH_MET = float(os.getenv("STRENGTH_MET", "5.0"))

# Used only when a cardio entry has a distance but no duration.
MINUTES_PER_MILE = {"run": 10.0, "walk": 20.0, "hike": 24.0, "cycle": 4.0}
KM_PER_MILE = 1.609344

# A strength session with no usable timing at all.
ASSUMED_STRENGTH_MINUTES = 45.0

# A measured duration is only worth trusting inside a plausible band. The
# workout app reports the span between logged sets when a session was never
# explicitly finished, so an abandoned one reads as either a few seconds (one
# set logged) or most of a day (a set in the morning, another at night). The
# MET equation turns both into confident nonsense: real synced data produced a
# 300-minute "Legs + Delts" at 2362 kcal and a 0.2-minute squat day at 1.3.
#
# Outside the band the two directions are treated differently on purpose:
#   too short -> report nothing. There is no evidence a session happened, and
#               assuming 45 minutes would invent one.
#   too long  -> assume. There are sets spanning hours, so he did train; only
#               the timing is junk.
# Erring low is the safe direction, because an overstated burn raises the
# day's calorie budget.
MIN_PLAUSIBLE_MINUTES = 5.0
STRENGTH_MAX_PLAUSIBLE_MINUTES = 150.0
# Cardio keeps a plain ceiling instead: an all-day ride is genuinely possible.
MAX_CARDIO_MINUTES = 300.0


def enabled() -> bool:
    return bool(WORKOUT_API_URL and WORKOUT_ADMIN_TOKEN)


async def _request(method: str, path: str, **kwargs) -> httpx.Response:
    if not enabled():
        raise RuntimeError("Workout integration is not configured")
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        resp = await client.request(
            method,
            f"{WORKOUT_API_URL}{path}",
            headers={"X-Admin-Token": WORKOUT_ADMIN_TOKEN},
            **kwargs,
        )
        resp.raise_for_status()
        return resp


async def fetch_bodyweight() -> list[dict]:
    """[{date, weight}] ascending. Weight is in the workout app's units (lb)."""
    resp = await _request("GET", "/api/bodyweight")
    return resp.json()


async def push_bodyweight(day: date, weight: float) -> None:
    """WorkoutWebHelper stays the system of record for bodyweight."""
    await _request(
        "POST", "/api/bodyweight", json={"date": day.isoformat(), "weight": weight}
    )


async def fetch_sessions() -> list[dict]:
    """Most recent 40 sessions, as the workout app's /api/sessions returns them."""
    resp = await _request("GET", "/api/sessions")
    return resp.json()


# ── Burn estimation ───────────────────────────────────────────────────────────

def _minutes_from_distance(activity: str, distance, unit: str | None) -> float | None:
    if not distance:
        return None
    pace = MINUTES_PER_MILE.get(activity)
    if not pace:
        return None
    miles = float(distance)
    if (unit or "mi").lower() in ("km", "k"):
        miles = miles / KM_PER_MILE
    return miles * pace


def estimate_session_burn(session: dict, bodyweight_lb: float) -> dict:
    """Rough kcal for one workout session.

    kcal = MET x 3.5 x kg / 200 x minutes  — the standard MET equation. It
    ignores intensity, HR, and body composition, so treat the output as a
    ballpark that is roughly right rather than precisely wrong.
    """
    kg = bodyweight_lb / LB_PER_KG
    cardio = session.get("cardio") or {}
    is_cardio = session.get("kind") == "cardio"

    minutes = None
    basis = "duration"
    # Distinguishes "no timing at all" from "timing we threw out as too short".
    # The first may be assumed; the second may not.
    rejected_short = False

    duration_seconds = session.get("duration_seconds") or cardio.get("duration_seconds")
    if duration_seconds:
        measured = float(duration_seconds) / 60.0
        if measured < MIN_PLAUSIBLE_MINUTES:
            rejected_short = True
        else:
            minutes = measured

    if is_cardio:
        activity = (cardio.get("activity") or "other").strip().lower()
        met = CARDIO_METS.get(activity, CARDIO_METS["other"])
        if minutes is None and not rejected_short:
            minutes = _minutes_from_distance(
                activity, cardio.get("distance"), cardio.get("distance_unit")
            )
            basis = "distance"
        label = cardio.get("activity") or "Cardio"
    else:
        met = STRENGTH_MET
        activity = "strength"
        label = session.get("day_focus") or session.get("day_name_label") or "Lifting"
        if minutes is not None and minutes > STRENGTH_MAX_PLAUSIBLE_MINUTES:
            minutes = None
        if minutes is None and not rejected_short:
            minutes = ASSUMED_STRENGTH_MINUTES
            basis = "assumed"

    if not minutes or minutes <= 0:
        return {
            "session_id": session.get("id"),
            "label": label,
            "activity": activity,
            "kcal": 0.0,
            "minutes": 0.0,
            "met": met,
            "basis": "unknown",
        }

    # Strength is already inside the band by here; this is cardio's ceiling.
    minutes = min(minutes, MAX_CARDIO_MINUTES)
    kcal = met * 3.5 * kg / 200.0 * minutes

    return {
        "session_id": session.get("id"),
        "label": label,
        "activity": activity,
        "kcal": round(kcal, 1),
        "minutes": round(minutes, 1),
        "met": met,
        "basis": basis,
    }


def bodyweight_on(day: date, bodyweight_log: list[dict]) -> float:
    """Most recent weigh-in on or before `day`, else the earliest, else default.

    Using the latest weigh-in for a historical day would quietly rewrite old
    estimates every time the user steps on a scale.
    """
    on_or_before = [
        entry for entry in bodyweight_log if str(entry.get("date", "")) <= day.isoformat()
    ]
    if on_or_before:
        return float(on_or_before[-1]["weight"])
    if bodyweight_log:
        return float(bodyweight_log[0]["weight"])
    return DEFAULT_BODYWEIGHT_LB
