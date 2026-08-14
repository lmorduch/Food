// ABOUTME: Calorie and bodyweight trends over time.
// ABOUTME: Bodyweight writes through to WorkoutWebHelper, which owns that data.

import { useEffect, useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Stats } from '../api'
import { getStats, logBodyweight } from '../api'
import { todayStr } from '../lib/date'

interface Props {
  workoutLinked: boolean
  onToast: (msg: string, isError?: boolean) => void
}

const RANGES = [7, 30, 90]

function shortDate(value: string): string {
  const [, m, d] = value.split('-').map(Number)
  return `${m}/${d}`
}

export default function Trends({ workoutLinked, onToast }: Props) {
  const [days, setDays] = useState(30)
  const [stats, setStats] = useState<Stats | null>(null)
  const [weight, setWeight] = useState('')
  const [saving, setSaving] = useState(false)

  const load = (range: number) => {
    getStats(range)
      .then(setStats)
      .catch((err) => onToast(err instanceof Error ? err.message : 'Could not load stats', true))
  }

  useEffect(() => load(days), [days])

  async function saveWeight() {
    const parsed = Number(weight)
    if (!Number.isFinite(parsed) || parsed <= 0) return
    setSaving(true)
    try {
      await logBodyweight(parsed, todayStr())
      setWeight('')
      onToast('Weight saved to the workout app')
      load(days)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not save weight', true)
    }
    setSaving(false)
  }

  const avgKcal =
    stats && stats.daily.length > 0
      ? Math.round(stats.daily.reduce((sum, d) => sum + d.kcal, 0) / stats.daily.length)
      : 0

  const tooltipStyle = {
    background: 'var(--surface2)',
    border: '1px solid var(--border2)',
    borderRadius: 8,
    fontSize: '0.8rem',
  }

  return (
    <>
      <div className="tabs">
        {RANGES.map((r) => (
          <button key={r} className={days === r ? 'active' : ''} onClick={() => setDays(r)}>
            {r} days
          </button>
        ))}
      </div>

      <div className="card">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <div className="card-title" style={{ margin: 0 }}>
            Calories
          </div>
          <span className="muted" style={{ fontSize: '0.8rem' }}>
            avg {avgKcal}
          </span>
        </div>
        {stats && stats.daily.length > 0 ? (
          <ResponsiveContainer width="100%" height={190}>
            <LineChart data={stats.daily} margin={{ top: 4, right: 6, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="date"
                tickFormatter={shortDate}
                tick={{ fill: 'var(--text-dim)', fontSize: 11 }}
                stroke="var(--border2)"
              />
              <YAxis tick={{ fill: 'var(--text-dim)', fontSize: 11 }} stroke="var(--border2)" />
              <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: 'var(--text-muted)' }} />
              {stats.targets && (
                <ReferenceLine
                  y={stats.targets.kcal}
                  stroke="var(--text-dim)"
                  strokeDasharray="4 4"
                />
              )}
              <Line
                type="monotone"
                dataKey="kcal"
                stroke="var(--accent)"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="empty">No days logged in this range yet</p>
        )}
      </div>

      <div className="card">
        <div className="card-title">Protein</div>
        {stats && stats.daily.length > 0 ? (
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={stats.daily} margin={{ top: 4, right: 6, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="date"
                tickFormatter={shortDate}
                tick={{ fill: 'var(--text-dim)', fontSize: 11 }}
                stroke="var(--border2)"
              />
              <YAxis tick={{ fill: 'var(--text-dim)', fontSize: 11 }} stroke="var(--border2)" />
              <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: 'var(--text-muted)' }} />
              {stats.targets && (
                <ReferenceLine
                  y={stats.targets.protein}
                  stroke="var(--text-dim)"
                  strokeDasharray="4 4"
                />
              )}
              <Line
                type="monotone"
                dataKey="protein"
                stroke="var(--protein)"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="empty">Nothing to plot yet</p>
        )}
      </div>

      <div className="card">
        <div className="card-title">Bodyweight</div>
        {stats && stats.bodyweight.length > 0 ? (
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={stats.bodyweight} margin={{ top: 4, right: 6, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis
                dataKey="date"
                tickFormatter={shortDate}
                tick={{ fill: 'var(--text-dim)', fontSize: 11 }}
                stroke="var(--border2)"
              />
              <YAxis
                domain={['dataMin - 2', 'dataMax + 2']}
                tick={{ fill: 'var(--text-dim)', fontSize: 11 }}
                stroke="var(--border2)"
              />
              <Tooltip contentStyle={tooltipStyle} labelStyle={{ color: 'var(--text-muted)' }} />
              <Line
                type="monotone"
                dataKey="weight"
                stroke="var(--green)"
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <p className="empty">
            {workoutLinked
              ? 'No weigh-ins synced yet'
              : 'Connect the workout app to track bodyweight'}
          </p>
        )}

        {workoutLinked && (
          <div className="field-row" style={{ marginTop: 12 }}>
            <input
              type="number"
              inputMode="decimal"
              step="any"
              min="0"
              placeholder="Today's weight"
              value={weight}
              onChange={(e) => setWeight(e.target.value)}
            />
            <button
              className="btn-ghost"
              onClick={saveWeight}
              disabled={saving || !weight.trim()}
              style={{ flex: '0 0 auto' }}
            >
              {saving ? 'Saving…' : 'Log'}
            </button>
          </div>
        )}
      </div>
    </>
  )
}
