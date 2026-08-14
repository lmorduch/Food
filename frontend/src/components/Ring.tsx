// ABOUTME: Calorie progress ring.
// ABOUTME: Turns orange once the day's budget is exceeded.

interface Props {
  consumed: number
  target: number
}

const SIZE = 116
const STROKE = 11
const RADIUS = (SIZE - STROKE) / 2
const CIRCUMFERENCE = 2 * Math.PI * RADIUS

export default function Ring({ consumed, target }: Props) {
  const ratio = target > 0 ? consumed / target : 0
  const over = ratio > 1
  // The ring caps at a full turn; the number below it tells the real story.
  const offset = CIRCUMFERENCE * (1 - Math.min(ratio, 1))
  const remaining = Math.round(target - consumed)

  return (
    <div className="ring" style={{ position: 'relative', width: SIZE, height: SIZE }}>
      <svg width={SIZE} height={SIZE} style={{ transform: 'rotate(-90deg)' }}>
        <circle
          className="ring-track"
          cx={SIZE / 2}
          cy={SIZE / 2}
          r={RADIUS}
          fill="none"
          strokeWidth={STROKE}
        />
        <circle
          className="ring-fill"
          cx={SIZE / 2}
          cy={SIZE / 2}
          r={RADIUS}
          fill="none"
          strokeWidth={STROKE}
          strokeLinecap="round"
          stroke={over ? 'var(--orange)' : 'var(--accent)'}
          strokeDasharray={CIRCUMFERENCE}
          strokeDashoffset={offset}
        />
      </svg>
      <div
        className="ring-center"
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <div className="ring-value" style={over ? { color: 'var(--orange)' } : undefined}>
          {Math.abs(remaining)}
        </div>
        <div className="ring-label">{over ? 'over' : 'left'}</div>
      </div>
    </div>
  )
}
