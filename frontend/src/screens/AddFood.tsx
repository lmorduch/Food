// ABOUTME: Food search, barcode scanning, and quick access to recents/favourites.
// ABOUTME: Search is debounced because every keystroke would otherwise hit two upstream APIs.

import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'
import type { Food } from '../api'
import { ApiError, favoriteFoods, foodByBarcode, recentFoods, searchFoods } from '../api'

// ZXing is ~150 kB and only needed once the user actually opens the scanner.
const BarcodeScanner = lazy(() => import('../components/BarcodeScanner'))

type Tab = 'search' | 'recent' | 'favorites'

interface Props {
  onPick: (food: Food) => void
  /** Called when a scan finds nothing, so the barcode can seed a custom food. */
  onUnknownBarcode: (barcode: string) => void
  onToast: (msg: string, isError?: boolean) => void
}

export default function AddFood({ onPick, onUnknownBarcode, onToast }: Props) {
  const [query, setQuery] = useState('')
  const [tab, setTab] = useState<Tab>('recent')
  const [results, setResults] = useState<Food[]>([])
  const [recent, setRecent] = useState<Food[]>([])
  const [favorites, setFavorites] = useState<Food[]>([])
  const [loading, setLoading] = useState(false)
  const [scanning, setScanning] = useState(false)

  // Only the newest search may write results — slow upstreams otherwise let an
  // earlier query's response land after a later one.
  const requestId = useRef(0)

  useEffect(() => {
    recentFoods().then(setRecent).catch(() => undefined)
    favoriteFoods().then(setFavorites).catch(() => undefined)
  }, [])

  useEffect(() => {
    const q = query.trim()
    if (q.length < 2) {
      setResults([])
      setLoading(false)
      return
    }
    setLoading(true)
    setTab('search')
    const id = ++requestId.current
    const timer = setTimeout(async () => {
      try {
        const data = await searchFoods(q)
        if (id === requestId.current) setResults(data.results)
      } catch (err) {
        if (id === requestId.current) {
          onToast(err instanceof Error ? err.message : 'Search failed', true)
        }
      } finally {
        if (id === requestId.current) setLoading(false)
      }
    }, 350)
    return () => clearTimeout(timer)
  }, [query, onToast])

  const handleBarcode = useCallback(
    async (barcode: string) => {
      setScanning(false)
      try {
        const { food } = await foodByBarcode(barcode)
        onPick(food)
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          onToast('Not in the database — add it as a custom food')
          onUnknownBarcode(barcode)
        } else {
          onToast(err instanceof Error ? err.message : 'Lookup failed', true)
        }
      }
    },
    [onPick, onUnknownBarcode, onToast],
  )

  const shown = tab === 'search' ? results : tab === 'recent' ? recent : favorites

  return (
    <>
      <div className="search-bar">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search foods…"
          type="search"
          autoComplete="off"
        />
        <button className="scan-btn" onClick={() => setScanning(true)} aria-label="Scan barcode">
          ▤
        </button>
      </div>

      <div className="tabs">
        <button className={tab === 'recent' ? 'active' : ''} onClick={() => setTab('recent')}>
          Recent
        </button>
        <button className={tab === 'favorites' ? 'active' : ''} onClick={() => setTab('favorites')}>
          Favorites
        </button>
        <button
          className={tab === 'search' ? 'active' : ''}
          onClick={() => setTab('search')}
          disabled={results.length === 0 && !loading}
        >
          Results
        </button>
      </div>

      {loading && <p className="empty">Searching…</p>}

      {!loading && shown.length === 0 && (
        <p className="empty">
          {tab === 'search'
            ? query.trim().length < 2
              ? 'Type at least two characters'
              : 'Nothing found — try a different term or add a custom food'
            : tab === 'recent'
              ? 'Foods you log will show up here'
              : 'Star a food to keep it here'}
        </p>
      )}

      {shown.map((food) => (
        <button className="result" key={food.id} onClick={() => onPick(food)}>
          <span style={{ minWidth: 0 }}>
            <div className="result-name">
              {food.name}
              {food.source === 'custom' && <span className="source-tag custom">custom</span>}
              {food.source === 'usda' && <span className="source-tag">usda</span>}
              {food.source === 'off' && <span className="source-tag">off</span>}
            </div>
            <div className="result-sub">
              {food.brand ? `${food.brand} · ` : ''}
              {Math.round(food.kcal_100)} kcal · P {Math.round(food.protein_100)} C{' '}
              {Math.round(food.carbs_100)} F {Math.round(food.fat_100)} per 100 g
            </div>
          </span>
        </button>
      ))}

      {scanning && (
        <Suspense fallback={<div className="overlay"><div className="sheet">Loading scanner…</div></div>}>
          <BarcodeScanner onDetected={handleBarcode} onClose={() => setScanning(false)} />
        </Suspense>
      )}
    </>
  )
}
