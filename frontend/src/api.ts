// ABOUTME: Typed client for the Macros backend.
// ABOUTME: Mirrors the row shapes the FastAPI layer returns straight from Postgres.

export type Meal = 'breakfast' | 'lunch' | 'dinner' | 'snack'
export const MEALS: Meal[] = ['breakfast', 'lunch', 'dinner', 'snack']

export type MacroKey = 'kcal' | 'protein' | 'carbs' | 'fat' | 'fiber' | 'sugar' | 'sat_fat' | 'sodium'

export interface Serving {
  id: number
  label: string
  grams: number
}

export interface Food {
  id: number
  user_id: number | null
  source: 'off' | 'usda' | 'custom'
  source_id: string
  barcode: string | null
  name: string
  brand: string | null
  serving_grams: number | null
  serving_label: string | null
  kcal_100: number
  protein_100: number
  carbs_100: number
  fat_100: number
  fiber_100: number
  sugar_100: number
  sat_fat_100: number
  sodium_100: number
  archived: boolean
  servings?: Serving[]
}

export interface LogEntry {
  id: number
  date: string
  meal: Meal
  food_id: number | null
  food_name: string
  brand: string | null
  amount: number
  unit: 'g' | 'serving'
  serving_id: number | null
  grams: number
  kcal: number
  protein: number
  carbs: number
  fat: number
  fiber: number
  sugar: number
  sat_fat: number
  sodium: number
}

export interface Targets {
  user_id: number
  kcal: number
  protein: number
  carbs: number
  fat: number
  fiber: number
  sugar: number
  sat_fat: number
  sodium: number
  add_exercise_to_target: boolean
}

export interface BurnDetail {
  session_id: number | null
  label: string
  activity: string
  kcal: number
  minutes: number
  met: number
  basis: 'duration' | 'distance' | 'assumed' | 'unknown'
}

export interface Burn {
  kcal: number
  detail: BurnDetail[]
  source: 'manual' | 'estimate' | 'none'
  fetched_at: string | null
}

export interface Day {
  date: string
  entries: LogEntry[]
  by_meal: Record<Meal, LogEntry[]>
  totals: Record<MacroKey, number>
  targets: Targets
  burn: Burn
  kcal_target: number
  kcal_remaining: number
}

export interface Stats {
  daily: { date: string; kcal: number; protein: number; carbs: number; fat: number }[]
  bodyweight: { date: string; weight: number }[]
  burn: { date: string; burn_kcal: number }[]
  targets: Targets
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function unwrap<T>(resp: Response): Promise<T> {
  if (resp.status === 204) return undefined as T
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`
    try {
      const body = await resp.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : detail
    } catch {
      // Non-JSON error body; the status-based message stands.
    }
    throw new ApiError(detail, resp.status)
  }
  return resp.json() as Promise<T>
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

// ── Auth ────────────────────────────────────────────────────────────────────

export interface Me {
  id: number
  email: string
  name: string
  picture: string | null
  workout_linked: boolean
}

export async function getMe(): Promise<Me> {
  return unwrap(await fetch('/auth/me'))
}

export async function logout(): Promise<{ ok: boolean }> {
  return unwrap(await fetch('/auth/logout', { method: 'POST' }))
}

// ── Foods ───────────────────────────────────────────────────────────────────

export async function searchFoods(q: string): Promise<{ results: Food[]; upstream_count: number }> {
  return unwrap(await fetch(`/api/foods/search?q=${encodeURIComponent(q)}`))
}

export async function foodByBarcode(barcode: string): Promise<{ food: Food; cached: boolean }> {
  return unwrap(await fetch(`/api/foods/barcode/${encodeURIComponent(barcode)}`))
}

export async function recentFoods(): Promise<Food[]> {
  return unwrap(await fetch('/api/foods/recent'))
}

export async function favoriteFoods(): Promise<Food[]> {
  return unwrap(await fetch('/api/foods/favorites'))
}

export async function customFoods(): Promise<Food[]> {
  return unwrap(await fetch('/api/foods/custom'))
}

export interface CustomFoodInput {
  name: string
  brand?: string | null
  barcode?: string | null
  serving_grams?: number | null
  serving_label?: string | null
  kcal: number
  protein: number
  carbs: number
  fat: number
  fiber: number
  sugar: number
  sat_fat: number
  sodium: number
  servings: { label: string; grams: number }[]
}

export async function createFood(body: CustomFoodInput): Promise<Food> {
  return unwrap(await fetch('/api/foods', json('POST', body)))
}

export async function updateFood(id: number, body: CustomFoodInput): Promise<Food> {
  return unwrap(await fetch(`/api/foods/${id}`, json('PATCH', body)))
}

export async function deleteFood(id: number): Promise<void> {
  return unwrap(await fetch(`/api/foods/${id}`, { method: 'DELETE' }))
}

export async function toggleFavorite(id: number): Promise<{ favorite: boolean }> {
  return unwrap(await fetch(`/api/foods/${id}/favorite`, { method: 'POST' }))
}

// ── Log ─────────────────────────────────────────────────────────────────────

export async function getDay(date: string): Promise<Day> {
  return unwrap(await fetch(`/api/log?date=${date}`))
}

export interface LogInput {
  food_id: number
  date: string
  meal: Meal
  amount: number
  unit: 'g' | 'serving'
  serving_id?: number | null
}

export async function addEntry(body: LogInput): Promise<LogEntry> {
  return unwrap(await fetch('/api/log', json('POST', body)))
}

export async function updateEntry(id: number, body: Partial<LogInput>): Promise<LogEntry> {
  return unwrap(await fetch(`/api/log/${id}`, json('PATCH', body)))
}

export async function deleteEntry(id: number): Promise<void> {
  return unwrap(await fetch(`/api/log/${id}`, { method: 'DELETE' }))
}

export async function copyDay(from_date: string, to_date: string, meal?: Meal): Promise<{ copied: number }> {
  return unwrap(await fetch('/api/log/copy', json('POST', { from_date, to_date, meal: meal ?? null })))
}

// ── Targets + stats ─────────────────────────────────────────────────────────

export async function getTargets(): Promise<Targets> {
  return unwrap(await fetch('/api/targets'))
}

export async function putTargets(body: Omit<Targets, 'user_id'>): Promise<Targets> {
  return unwrap(await fetch('/api/targets', json('PUT', body)))
}

export async function getStats(days = 30): Promise<Stats> {
  return unwrap(await fetch(`/api/stats?days=${days}`))
}

// ── Workout integration ─────────────────────────────────────────────────────

export async function syncWorkout(): Promise<{ ok: boolean; days: number; weigh_ins: number }> {
  return unwrap(await fetch('/api/workout/sync', { method: 'POST' }))
}

export async function getBodyweight(): Promise<{ date: string; weight: number }[]> {
  return unwrap(await fetch('/api/bodyweight'))
}

export async function logBodyweight(weight: number, date: string): Promise<void> {
  return unwrap(await fetch('/api/bodyweight', json('POST', { weight, date })))
}

export async function overrideBurn(date: string, kcal: number | null): Promise<Burn> {
  return unwrap(await fetch('/api/burn', json('PUT', { date, kcal })))
}
