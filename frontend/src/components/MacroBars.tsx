// ABOUTME: Protein / carbs / fat progress bars against the day's targets.
// ABOUTME: Also renders the secondary nutrients when `extended` is set.

import type { Targets, MacroKey } from '../api'

interface Props {
  totals: Record<MacroKey, number>
  targets: Targets
  extended?: boolean
}

const PRIMARY: { key: MacroKey; label: string; color: string; unit: string }[] = [
  { key: 'protein', label: 'Protein', color: 'var(--protein)', unit: 'g' },
  { key: 'carbs', label: 'Carbs', color: 'var(--carbs)', unit: 'g' },
  { key: 'fat', label: 'Fat', color: 'var(--fat)', unit: 'g' },
]

const SECONDARY: { key: MacroKey; label: string; unit: string }[] = [
  { key: 'fiber', label: 'Fiber', unit: 'g' },
  { key: 'sugar', label: 'Sugar', unit: 'g' },
  { key: 'sat_fat', label: 'Sat. fat', unit: 'g' },
  { key: 'sodium', label: 'Sodium', unit: 'mg' },
]

function Bar({
  label,
  value,
  target,
  color,
  unit,
}: {
  label: string
  value: number
  target: number
  color: string
  unit: string
}) {
  const pct = target > 0 ? Math.min((value / target) * 100, 100) : 0
  const over = target > 0 && value > target
  return (
    <div className="macro">
      <div className="macro-head">
        <span className="macro-name">{label}</span>
        <span className="macro-val" style={over ? { color: 'var(--orange)' } : undefined}>
          {Math.round(value)} / {Math.round(target)} {unit}
        </span>
      </div>
      <div className="macro-bar">
        <div
          className="macro-fill"
          style={{ width: `${pct}%`, background: over ? 'var(--orange)' : color }}
        />
      </div>
    </div>
  )
}

export default function MacroBars({ totals, targets, extended }: Props) {
  return (
    <>
      {PRIMARY.map((m) => (
        <Bar
          key={m.key}
          label={m.label}
          value={totals[m.key]}
          target={targets[m.key]}
          color={m.color}
          unit={m.unit}
        />
      ))}
      {extended &&
        SECONDARY.map((m) => (
          <Bar
            key={m.key}
            label={m.label}
            value={totals[m.key]}
            target={targets[m.key]}
            color="var(--text-dim)"
            unit={m.unit}
          />
        ))}
    </>
  )
}
