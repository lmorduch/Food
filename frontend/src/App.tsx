// ABOUTME: App shell — auth gate, bottom nav, and the shared day/sheet state.
// ABOUTME: The day is fetched here so every screen renders from one source.

import { Suspense, lazy, useCallback, useEffect, useState } from 'react'
import type { Day, Food, LogEntry, Me, Meal, Targets } from './api'
import { getDay, getMe, logout, syncWorkout } from './api'
import { todayStr } from './lib/date'
import Today from './screens/Today'
import AddFood from './screens/AddFood'
import Foods from './screens/Foods'
import LogSheet from './components/LogSheet'
import TargetsSheet from './components/TargetsSheet'

// recharts is the single biggest dependency and only the Trends tab needs it.
const Trends = lazy(() => import('./screens/Trends'))

type Screen = 'today' | 'add' | 'foods' | 'trends'

const NAV: { key: Screen; label: string; icon: string }[] = [
  { key: 'today', label: 'Today', icon: '◉' },
  { key: 'add', label: 'Add', icon: '＋' },
  { key: 'foods', label: 'Foods', icon: '☰' },
  { key: 'trends', label: 'Trends', icon: '📈' },
]

export default function App() {
  const [me, setMe] = useState<Me | null>(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [screen, setScreen] = useState<Screen>('today')
  const [date, setDate] = useState(todayStr())
  const [day, setDay] = useState<Day | null>(null)
  const [dayError, setDayError] = useState<string | null>(null)

  const [picked, setPicked] = useState<Food | null>(null)
  const [pickedMeal, setPickedMeal] = useState<Meal>('snack')
  const [editingEntry, setEditingEntry] = useState<LogEntry | null>(null)
  const [showTargets, setShowTargets] = useState(false)
  const [seedBarcode, setSeedBarcode] = useState<string | undefined>()
  const [toast, setToast] = useState<{ msg: string; error?: boolean } | null>(null)

  const showToast = useCallback((msg: string, error?: boolean) => {
    setToast({ msg, error })
    setTimeout(() => setToast(null), 2800)
  }, [])

  useEffect(() => {
    getMe()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setAuthChecked(true))
  }, [])

  const refreshDay = useCallback(() => {
    if (!me) return
    getDay(date)
      .then((d) => {
        setDay(d)
        setDayError(null)
      })
      .catch((err) => setDayError(err instanceof Error ? err.message : 'Could not load the day'))
  }, [date, me])

  useEffect(refreshDay, [refreshDay])

  // One sync on load keeps the burn estimate current without a manual step.
  // Failures are silent: the workout app being down must not block logging food.
  useEffect(() => {
    if (me?.workout_linked) {
      syncWorkout().then(refreshDay).catch(() => undefined)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me?.workout_linked])

  const handlePick = useCallback((food: Food) => setPicked(food), [])

  const handleUnknownBarcode = useCallback((barcode: string) => {
    setSeedBarcode(barcode)
    setScreen('foods')
  }, [])

  if (!authChecked) {
    return <div className="center-screen">Loading…</div>
  }

  if (!me) {
    return (
      <div className="center-screen">
        <h1 style={{ fontSize: '1.8rem' }}>Macros</h1>
        <p className="muted">Calorie and macro tracking, without the ads.</p>
        <a href="/auth/login" className="btn-primary" style={{ textDecoration: 'none', maxWidth: 260 }}>
          <span style={{ display: 'block', textAlign: 'center', padding: '13px 24px' }}>
            Sign in with Google
          </span>
        </a>
      </div>
    )
  }

  return (
    <div className="app">
      <div className="topbar">
        <h1>
          {screen === 'today' && 'Macros'}
          {screen === 'add' && 'Add food'}
          {screen === 'foods' && 'My foods'}
          {screen === 'trends' && 'Trends'}
        </h1>
        <div className="row">
          {screen === 'today' && (
            <button className="btn-ghost btn-sm" onClick={() => setShowTargets(true)}>
              Targets
            </button>
          )}
          <button
            className="btn-ghost btn-sm"
            onClick={async () => {
              await logout().catch(() => undefined)
              setMe(null)
            }}
          >
            Sign out
          </button>
        </div>
      </div>

      {dayError && <p className="error" style={{ marginBottom: 12 }}>{dayError}</p>}

      {screen === 'today' &&
        (day ? (
          <Today
            day={day}
            date={date}
            onDateChange={setDate}
            onRefresh={refreshDay}
            onAddToMeal={(meal) => {
              setPickedMeal(meal)
              setScreen('add')
            }}
            onEditEntry={setEditingEntry}
            onToast={showToast}
          />
        ) : (
          !dayError && <p className="empty">Loading…</p>
        ))}

      {screen === 'add' && (
        <AddFood
          onPick={handlePick}
          onUnknownBarcode={handleUnknownBarcode}
          onToast={showToast}
        />
      )}

      {screen === 'foods' && (
        <Foods
          onPick={handlePick}
          onToast={showToast}
          seedBarcode={seedBarcode}
          onSeedConsumed={() => setSeedBarcode(undefined)}
        />
      )}

      {screen === 'trends' && (
        <Suspense fallback={<p className="empty">Loading charts…</p>}>
          <Trends workoutLinked={me.workout_linked} onToast={showToast} />
        </Suspense>
      )}

      {picked && (
        <LogSheet
          food={picked}
          date={date}
          defaultMeal={pickedMeal}
          onSaved={() => {
            setPicked(null)
            refreshDay()
            setScreen('today')
            showToast('Logged')
          }}
          onClose={() => setPicked(null)}
        />
      )}

      {editingEntry && day && (
        <LogSheet
          // The entry stores a snapshot, but editing needs the food's per-100 g
          // values, so rebuild a minimal Food from the entry's own numbers.
          food={{
            id: editingEntry.food_id!,
            user_id: null,
            source: 'custom',
            source_id: '',
            barcode: null,
            name: editingEntry.food_name,
            brand: editingEntry.brand,
            serving_grams: null,
            serving_label: null,
            kcal_100: (editingEntry.kcal / editingEntry.grams) * 100,
            protein_100: (editingEntry.protein / editingEntry.grams) * 100,
            carbs_100: (editingEntry.carbs / editingEntry.grams) * 100,
            fat_100: (editingEntry.fat / editingEntry.grams) * 100,
            fiber_100: (editingEntry.fiber / editingEntry.grams) * 100,
            sugar_100: (editingEntry.sugar / editingEntry.grams) * 100,
            sat_fat_100: (editingEntry.sat_fat / editingEntry.grams) * 100,
            sodium_100: (editingEntry.sodium / editingEntry.grams) * 100,
            archived: false,
          }}
          date={date}
          entry={editingEntry}
          onSaved={() => {
            setEditingEntry(null)
            refreshDay()
            showToast('Updated')
          }}
          onClose={() => setEditingEntry(null)}
        />
      )}

      {showTargets && day && (
        <TargetsSheet
          targets={day.targets}
          workoutLinked={me.workout_linked}
          onSaved={(t: Targets) => {
            setShowTargets(false)
            setDay({ ...day, targets: t })
            refreshDay()
          }}
          onClose={() => setShowTargets(false)}
          onToast={showToast}
        />
      )}

      {toast && <div className={`toast${toast.error ? ' error' : ''}`}>{toast.msg}</div>}

      <nav className="nav">
        {NAV.map((item) => (
          <button
            key={item.key}
            className={screen === item.key ? 'active' : ''}
            onClick={() => setScreen(item.key)}
          >
            <span className="nav-icon">{item.icon}</span>
            {item.label}
          </button>
        ))}
      </nav>
    </div>
  )
}
