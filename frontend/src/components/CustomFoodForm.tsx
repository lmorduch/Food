// ABOUTME: Create or edit a custom food.
// ABOUTME: Macros are entered per 100 g, which is how the backend stores them.

import { useState } from 'react'
import type { CustomFoodInput, Food } from '../api'
import { createFood, updateFood } from '../api'

interface Props {
  food?: Food
  /** Prefills the barcode when a scan found nothing in the database. */
  barcode?: string
  onSaved: (food: Food) => void
  onClose: () => void
}

const NUMERIC: { key: keyof CustomFoodInput; label: string }[] = [
  { key: 'kcal', label: 'Calories' },
  { key: 'protein', label: 'Protein (g)' },
  { key: 'carbs', label: 'Carbs (g)' },
  { key: 'fat', label: 'Fat (g)' },
  { key: 'fiber', label: 'Fiber (g)' },
  { key: 'sugar', label: 'Sugar (g)' },
  { key: 'sat_fat', label: 'Sat. fat (g)' },
  { key: 'sodium', label: 'Sodium (mg)' },
]

export default function CustomFoodForm({ food, barcode, onSaved, onClose }: Props) {
  const [name, setName] = useState(food?.name ?? '')
  const [brand, setBrand] = useState(food?.brand ?? '')
  const [code, setCode] = useState(food?.barcode ?? barcode ?? '')
  const [servingGrams, setServingGrams] = useState(
    food?.serving_grams != null ? String(food.serving_grams) : '',
  )
  const [servingLabel, setServingLabel] = useState(food?.serving_label ?? '')
  const [values, setValues] = useState<Record<string, string>>({
    kcal: String(food?.kcal_100 ?? ''),
    protein: String(food?.protein_100 ?? ''),
    carbs: String(food?.carbs_100 ?? ''),
    fat: String(food?.fat_100 ?? ''),
    fiber: String(food?.fiber_100 ?? ''),
    sugar: String(food?.sugar_100 ?? ''),
    sat_fat: String(food?.sat_fat_100 ?? ''),
    sodium: String(food?.sodium_100 ?? ''),
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const num = (key: string) => {
    const parsed = Number(values[key])
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0
  }

  async function save() {
    if (!name.trim()) {
      setError('Name is required')
      return
    }
    setSaving(true)
    setError(null)
    const parsedServing = Number(servingGrams)
    const body: CustomFoodInput = {
      name: name.trim(),
      brand: brand.trim() || null,
      barcode: code.trim() || null,
      serving_grams: Number.isFinite(parsedServing) && parsedServing > 0 ? parsedServing : null,
      serving_label: servingLabel.trim() || null,
      kcal: num('kcal'),
      protein: num('protein'),
      carbs: num('carbs'),
      fat: num('fat'),
      fiber: num('fiber'),
      sugar: num('sugar'),
      sat_fat: num('sat_fat'),
      sodium: num('sodium'),
      servings: [],
    }
    try {
      const saved = food ? await updateFood(food.id, body) : await createFood(body)
      onSaved(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save')
      setSaving(false)
    }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <div>
            <div className="sheet-title">{food ? 'Edit food' : 'New custom food'}</div>
            <div className="sheet-sub">Enter the values per 100 g</div>
          </div>
          <button className="btn-ghost btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="field">
          <label>Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        </div>
        <div className="field-row">
          <div className="field">
            <label>Brand</label>
            <input value={brand} onChange={(e) => setBrand(e.target.value)} />
          </div>
          <div className="field">
            <label>Barcode</label>
            <input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" />
          </div>
        </div>

        <div className="field-row">
          <div className="field">
            <label>Serving weight (g)</label>
            <input
              type="number"
              inputMode="decimal"
              value={servingGrams}
              onChange={(e) => setServingGrams(e.target.value)}
              placeholder="optional"
            />
          </div>
          <div className="field">
            <label>Serving name</label>
            <input
              value={servingLabel}
              onChange={(e) => setServingLabel(e.target.value)}
              placeholder="e.g. 1 scoop"
            />
          </div>
        </div>

        <div className="card-title" style={{ marginTop: 8 }}>
          Per 100 g
        </div>
        <div className="field-row" style={{ flexWrap: 'wrap' }}>
          {NUMERIC.map((f) => (
            <div className="field" key={String(f.key)} style={{ flex: '1 1 44%' }}>
              <label>{f.label}</label>
              <input
                type="number"
                inputMode="decimal"
                min="0"
                step="any"
                value={values[f.key as string]}
                onChange={(e) => setValues({ ...values, [f.key as string]: e.target.value })}
              />
            </div>
          ))}
        </div>

        {error && <p className="error" style={{ marginBottom: 10 }}>{error}</p>}
        <button className="btn-primary" onClick={save} disabled={saving}>
          {saving ? 'Saving…' : food ? 'Save changes' : 'Create food'}
        </button>
      </div>
    </div>
  )
}
