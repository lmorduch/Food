// ABOUTME: The daily view — calorie ring, macro bars, workout burn, and meals.
// ABOUTME: Every mutation refetches the day so totals never drift from the server.

import { useState } from 'react'
import type { Day, LogEntry, Meal } from '../api'
import { MEALS, deleteEntry } from '../api'
import { addDays, fullDate, prettyDate, todayStr } from '../lib/date'
import Ring from '../components/Ring'
import MacroBars from '../components/MacroBars'

interface Props {
  day: Day
  date: string
  onDateChange: (d: string) => void
  onRefresh: () => void
  onAddToMeal: (meal: Meal) => void
  onEditEntry: (entry: LogEntry) => void
  onToast: (msg: string, isError?: boolean) => void
}

export default function Today({
  day,
  date,
  onDateChange,
  onRefresh,
  onAddToMeal,
  onEditEntry,
  onToast,
}: Props) {
  const [showAllMacros, setShowAllMacros] = useState(false)

  async function remove(entry: LogEntry) {
    try {
      await deleteEntry(entry.id)
      onRefresh()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not delete', true)
    }
  }

  const isFuture = date > todayStr()

  return (
    <>
      <div className="card">
        <div className="datenav">
          <button onClick={() => onDateChange(addDays(date, -1))} aria-label="Previous day">
            ‹
          </button>
          <button
            onClick={() => onDateChange(todayStr())}
            style={{ flex: 1, padding: '4px' }}
            title={fullDate(date)}
          >
            <div className="date-label">{prettyDate(date)}</div>
            <div className="date-sub">{fullDate(date)}</div>
          </button>
          <button
            onClick={() => onDateChange(addDays(date, 1))}
            aria-label="Next day"
            disabled={isFuture}
          >
            ›
          </button>
        </div>
      </div>

      <div className="card">
        <div className="ring-wrap">
          <Ring consumed={day.totals.kcal} target={day.kcal_target} />
          <div className="kcal-breakdown">
            <div className="row-between">
              <span>Eaten</span>
              <strong>{Math.round(day.totals.kcal)}</strong>
            </div>
            <div className="row-between">
              <span>Target</span>
              <strong>{Math.round(day.targets.kcal)}</strong>
            </div>
            {day.burn.kcal > 0 && (
              <div className="row-between">
                <span>Exercise</span>
                <strong style={{ color: 'var(--green)' }}>
                  {day.targets.add_exercise_to_target ? '+' : ''}
                  {Math.round(day.burn.kcal)}
                </strong>
              </div>
            )}
            <div className="row-between" style={{ borderTop: '1px solid var(--border)', paddingTop: 7 }}>
              <span>{day.kcal_remaining >= 0 ? 'Remaining' : 'Over'}</span>
              <strong className={day.kcal_remaining < 0 ? 'over' : undefined}>
                {Math.abs(Math.round(day.kcal_remaining))}
              </strong>
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="row-between" style={{ marginBottom: 12 }}>
          <div className="card-title" style={{ margin: 0 }}>
            Macros
          </div>
          <button
            className="icon-btn"
            style={{ fontSize: '0.75rem' }}
            onClick={() => setShowAllMacros(!showAllMacros)}
          >
            {showAllMacros ? 'Less' : 'More'}
          </button>
        </div>
        <MacroBars totals={day.totals} targets={day.targets} extended={showAllMacros} />
      </div>

      {day.burn.detail.length > 0 && (
        <div className="card">
          <div className="card-title">
            Workout {day.burn.source === 'manual' && '· manual override'}
          </div>
          {day.burn.detail.map((b, i) => (
            <div className="burn-row" key={b.session_id ?? i}>
              <span className="burn-label">
                {b.label}
                {b.basis === 'assumed' && <span className="burn-basis">est. duration</span>}
                {b.basis === 'distance' && <span className="burn-basis">from distance</span>}
              </span>
              <span>
                {Math.round(b.minutes)} min · {Math.round(b.kcal)} kcal
              </span>
            </div>
          ))}
          <p className="muted" style={{ fontSize: '0.72rem', marginTop: 8 }}>
            Rough MET estimate from your workout log — not a measurement.
          </p>
        </div>
      )}

      {MEALS.map((meal) => {
        const entries = day.by_meal[meal] ?? []
        const kcal = entries.reduce((sum, e) => sum + e.kcal, 0)
        return (
          <div className="card" key={meal}>
            <div className="meal-head">
              <span className="meal-name">{meal}</span>
              <span className="meal-kcal">{Math.round(kcal)} kcal</span>
            </div>
            {entries.map((entry) => (
              <div className="entry" key={entry.id}>
                <button
                  className="entry-main"
                  onClick={() => onEditEntry(entry)}
                  style={{ textAlign: 'left', padding: 0 }}
                >
                  <div className="entry-name">{entry.food_name}</div>
                  <div className="entry-sub">
                    {entry.brand ? `${entry.brand} · ` : ''}
                    {Math.round(entry.grams)} g · P {Math.round(entry.protein)} C{' '}
                    {Math.round(entry.carbs)} F {Math.round(entry.fat)}
                  </div>
                </button>
                <span className="entry-kcal">{Math.round(entry.kcal)}</span>
                <div className="entry-actions">
                  <button className="icon-btn" onClick={() => remove(entry)} aria-label="Delete">
                    ×
                  </button>
                </div>
              </div>
            ))}
            <button className="add-meal-btn" onClick={() => onAddToMeal(meal)}>
              + Add food
            </button>
          </div>
        )
      })}
    </>
  )
}
