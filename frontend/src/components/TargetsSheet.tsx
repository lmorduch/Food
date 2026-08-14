// ABOUTME: Daily target editor, plus the exercise-calories toggle.
// ABOUTME: Also exposes the manual workout re-sync.

import { useState } from 'react'
import type { Targets } from '../api'
import { putTargets, syncWorkout } from '../api'

interface Props {
  targets: Targets
  workoutLinked: boolean
  onSaved: (t: Targets) => void
  onClose: () => void
  onToast: (msg: string, isError?: boolean) => void
}

const FIELDS: { key: keyof Targets; label: string }[] = [
  { key: 'kcal', label: 'Calories' },
  { key: 'protein', label: 'Protein (g)' },
  { key: 'carbs', label: 'Carbs (g)' },
  { key: 'fat', label: 'Fat (g)' },
  { key: 'fiber', label: 'Fiber (g)' },
  { key: 'sugar', label: 'Sugar (g)' },
  { key: 'sat_fat', label: 'Sat. fat (g)' },
  { key: 'sodium', label: 'Sodium (mg)' },
]

export default function TargetsSheet({ targets, workoutLinked, onSaved, onClose, onToast }: Props) {
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(FIELDS.map((f) => [f.key, String(targets[f.key])])),
  )
  const [addExercise, setAddExercise] = useState(targets.add_exercise_to_target)
  const [saving, setSaving] = useState(false)
  const [syncing, setSyncing] = useState(false)

  async function save() {
    setSaving(true)
    try {
      const body = {
        ...Object.fromEntries(FIELDS.map((f) => [f.key, Number(values[f.key as string]) || 0])),
        add_exercise_to_target: addExercise,
      } as Omit<Targets, 'user_id'>
      onSaved(await putTargets(body))
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not save targets', true)
      setSaving(false)
    }
  }

  async function resync() {
    setSyncing(true)
    try {
      const result = await syncWorkout()
      onToast(`Synced ${result.days} workout days, ${result.weigh_ins} weigh-ins`)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Sync failed', true)
    }
    setSyncing(false)
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <div>
            <div className="sheet-title">Daily targets</div>
            <div className="sheet-sub">What the rings and bars are measured against</div>
          </div>
          <button className="btn-ghost btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="field-row" style={{ flexWrap: 'wrap' }}>
          {FIELDS.map((f) => (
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

        <button
          className="row-between"
          onClick={() => setAddExercise(!addExercise)}
          style={{
            width: '100%',
            background: 'var(--surface2)',
            padding: '13px 14px',
            textAlign: 'left',
            margin: '4px 0 14px',
          }}
        >
          <span>
            <div style={{ fontSize: '0.9rem' }}>Add exercise calories</div>
            <div className="muted" style={{ fontSize: '0.75rem', marginTop: 2 }}>
              A workout raises the day's budget
            </div>
          </span>
          <span style={{ color: addExercise ? 'var(--accent)' : 'var(--text-dim)', fontSize: '1.3rem' }}>
            {addExercise ? '●' : '○'}
          </span>
        </button>

        {workoutLinked && (
          <button className="btn-ghost" onClick={resync} disabled={syncing} style={{ width: '100%', marginBottom: 10 }}>
            {syncing ? 'Syncing…' : 'Re-sync workout data'}
          </button>
        )}

        <button className="btn-primary" onClick={save} disabled={saving}>
          {saving ? 'Saving…' : 'Save targets'}
        </button>
      </div>
    </div>
  )
}
