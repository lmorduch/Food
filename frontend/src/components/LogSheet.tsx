// ABOUTME: Portion picker — choose amount, unit, and meal, then log the food.
// ABOUTME: Shows a live macro preview computed the same way the backend does.

import { useMemo, useState } from 'react'
import type { Food, LogEntry, Meal } from '../api'
import { MEALS, addEntry, updateEntry } from '../api'

interface Props {
  food: Food
  date: string
  defaultMeal?: Meal
  /** Present when editing an existing entry rather than adding a new one. */
  entry?: LogEntry
  onSaved: () => void
  onClose: () => void
}

type UnitChoice = { key: string; label: string; grams: number | null }

export default function LogSheet({ food, date, defaultMeal, entry, onSaved, onClose }: Props) {
  const servings = food.servings ?? []

  const unitChoices = useMemo<UnitChoice[]>(() => {
    const choices: UnitChoice[] = [{ key: 'g', label: 'grams', grams: 1 }]
    if (food.serving_grams) {
      choices.push({
        key: 'serving',
        label: food.serving_label ? `serving (${food.serving_label})` : 'serving',
        grams: food.serving_grams,
      })
    }
    for (const s of servings) {
      choices.push({ key: `serving:${s.id}`, label: s.label, grams: s.grams })
    }
    return choices
  }, [food, servings])

  const initialUnit = entry
    ? entry.serving_id
      ? `serving:${entry.serving_id}`
      : entry.unit
    : food.serving_grams
      ? 'serving'
      : 'g'

  const [unitKey, setUnitKey] = useState(
    unitChoices.some((c) => c.key === initialUnit) ? initialUnit : 'g',
  )
  const [amount, setAmount] = useState(String(entry?.amount ?? (initialUnit === 'g' ? 100 : 1)))
  const [meal, setMeal] = useState<Meal>(entry?.meal ?? defaultMeal ?? 'snack')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const choice = unitChoices.find((c) => c.key === unitKey) ?? unitChoices[0]
  const parsed = Number(amount)
  const validAmount = Number.isFinite(parsed) && parsed > 0
  const grams = validAmount && choice.grams ? parsed * choice.grams : 0

  const preview = {
    kcal: (food.kcal_100 * grams) / 100,
    protein: (food.protein_100 * grams) / 100,
    carbs: (food.carbs_100 * grams) / 100,
    fat: (food.fat_100 * grams) / 100,
  }

  async function save() {
    if (!validAmount) return
    setSaving(true)
    setError(null)
    const [unit, servingId] = unitKey.startsWith('serving:')
      ? ['serving' as const, Number(unitKey.split(':')[1])]
      : [unitKey as 'g' | 'serving', null]
    try {
      if (entry) {
        await updateEntry(entry.id, { amount: parsed, unit, serving_id: servingId, meal, date })
      } else {
        await addEntry({ food_id: food.id, date, meal, amount: parsed, unit, serving_id: servingId })
      }
      onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save')
      setSaving(false)
    }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <div style={{ minWidth: 0 }}>
            <div className="sheet-title">{food.name}</div>
            <div className="sheet-sub">
              {food.brand ? `${food.brand} · ` : ''}
              {Math.round(food.kcal_100)} kcal / 100 g
            </div>
          </div>
          <button className="btn-ghost btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="field-row">
          <div className="field">
            <label>Amount</label>
            <input
              type="number"
              inputMode="decimal"
              min="0"
              step="any"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              autoFocus
            />
          </div>
          <div className="field">
            <label>Unit</label>
            <select value={unitKey} onChange={(e) => setUnitKey(e.target.value)}>
              {unitChoices.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="field">
          <label>Meal</label>
          <div className="chips">
            {MEALS.map((m) => (
              <button
                key={m}
                className={`chip${meal === m ? ' active' : ''}`}
                onClick={() => setMeal(m)}
              >
                {m}
              </button>
            ))}
          </div>
        </div>

        <div className="preview">
          <div className="preview-item">
            <div className="preview-val">{Math.round(preview.kcal)}</div>
            <div className="preview-label">kcal</div>
          </div>
          <div className="preview-item">
            <div className="preview-val">{preview.protein.toFixed(1)}</div>
            <div className="preview-label">protein</div>
          </div>
          <div className="preview-item">
            <div className="preview-val">{preview.carbs.toFixed(1)}</div>
            <div className="preview-label">carbs</div>
          </div>
          <div className="preview-item">
            <div className="preview-val">{preview.fat.toFixed(1)}</div>
            <div className="preview-label">fat</div>
          </div>
        </div>

        {grams > 0 && (
          <p className="muted" style={{ fontSize: '0.78rem', marginBottom: 12 }}>
            {Math.round(grams)} g total
          </p>
        )}
        {error && <p className="error" style={{ marginBottom: 10 }}>{error}</p>}

        <button className="btn-primary" onClick={save} disabled={!validAmount || saving}>
          {saving ? 'Saving…' : entry ? 'Save changes' : 'Add to log'}
        </button>
      </div>
    </div>
  )
}
