// ABOUTME: Custom food management — the foods you entered yourself.
// ABOUTME: Deleting archives rather than removes, so old log entries stay intact.

import { useEffect, useState } from 'react'
import type { Food } from '../api'
import { customFoods, deleteFood } from '../api'
import CustomFoodForm from '../components/CustomFoodForm'

interface Props {
  onPick: (food: Food) => void
  onToast: (msg: string, isError?: boolean) => void
  /** Set when a barcode scan came back empty and should seed a new food. */
  seedBarcode?: string
  onSeedConsumed: () => void
}

export default function Foods({ onPick, onToast, seedBarcode, onSeedConsumed }: Props) {
  const [foods, setFoods] = useState<Food[]>([])
  const [editing, setEditing] = useState<Food | null>(null)
  const [creating, setCreating] = useState(false)
  const [loading, setLoading] = useState(true)

  const load = () => {
    customFoods()
      .then(setFoods)
      .catch((err) => onToast(err instanceof Error ? err.message : 'Could not load', true))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  useEffect(() => {
    if (seedBarcode) setCreating(true)
  }, [seedBarcode])

  async function remove(food: Food) {
    try {
      await deleteFood(food.id)
      onToast(`Removed ${food.name}`)
      load()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not delete', true)
    }
  }

  function closeForm() {
    setCreating(false)
    setEditing(null)
    if (seedBarcode) onSeedConsumed()
  }

  return (
    <>
      <button className="btn-primary" onClick={() => setCreating(true)} style={{ marginBottom: 14 }}>
        + New custom food
      </button>

      {loading && <p className="empty">Loading…</p>}
      {!loading && foods.length === 0 && (
        <p className="empty">No custom foods yet. Add one for anything the databases miss.</p>
      )}

      {foods.map((food) => (
        <div className="result" key={food.id}>
          <button
            style={{ minWidth: 0, flex: 1, textAlign: 'left', padding: 0 }}
            onClick={() => onPick(food)}
          >
            <div className="result-name">{food.name}</div>
            <div className="result-sub">
              {food.brand ? `${food.brand} · ` : ''}
              {Math.round(food.kcal_100)} kcal · P {Math.round(food.protein_100)} C{' '}
              {Math.round(food.carbs_100)} F {Math.round(food.fat_100)} per 100 g
            </div>
          </button>
          <div className="entry-actions">
            <button className="icon-btn" onClick={() => setEditing(food)} aria-label="Edit">
              ✎
            </button>
            <button className="icon-btn" onClick={() => remove(food)} aria-label="Delete">
              ×
            </button>
          </div>
        </div>
      ))}

      {(creating || editing) && (
        <CustomFoodForm
          food={editing ?? undefined}
          barcode={creating ? seedBarcode : undefined}
          onSaved={() => {
            closeForm()
            load()
            onToast('Saved')
          }}
          onClose={closeForm}
        />
      )}
    </>
  )
}
