// ABOUTME: Camera barcode scanner with a manual-entry fallback.
// ABOUTME: Uses the native BarcodeDetector where present, ZXing everywhere else.

import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { BrowserMultiFormatReader } from '@zxing/browser'
import type { IScannerControls } from '@zxing/browser'
import { BarcodeFormat, DecodeHintType } from '@zxing/library'

// BarcodeDetector is not in TypeScript's DOM lib yet.
interface DetectedBarcode {
  rawValue: string
}
interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>
}
declare global {
  interface Window {
    BarcodeDetector?: {
      new (options?: { formats?: string[] }): BarcodeDetectorLike
    }
  }
}

const NATIVE_FORMATS = ['ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128']

const ZXING_HINTS = new Map([
  [
    DecodeHintType.POSSIBLE_FORMATS,
    [
      BarcodeFormat.EAN_13,
      BarcodeFormat.EAN_8,
      BarcodeFormat.UPC_A,
      BarcodeFormat.UPC_E,
      BarcodeFormat.CODE_128,
    ],
  ],
])

interface Props {
  onDetected: (barcode: string) => void
  onClose: () => void
}

export default function BarcodeScanner({ onDetected, onClose }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [manual, setManual] = useState('')
  const [engine, setEngine] = useState<'native' | 'zxing' | null>(null)

  // Both engines can emit the same code on consecutive frames before teardown
  // finishes, so the first hit latches and the rest are ignored.
  const doneRef = useRef(false)

  // onDetected is used inside an effect that must not re-run on every render,
  // so it is held in a ref rather than listed as a dependency.
  const onDetectedRef = useRef(onDetected)
  useEffect(() => {
    onDetectedRef.current = onDetected
  }, [onDetected])

  useEffect(() => {
    let stream: MediaStream | null = null
    let raf = 0
    let controls: IScannerControls | null = null
    let cancelled = false

    const finish = (code: string) => {
      if (doneRef.current) return
      doneRef.current = true
      onDetectedRef.current(code)
    }

    async function startNative(video: HTMLVideoElement) {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' } },
      })
      if (cancelled) return
      video.srcObject = stream
      try {
        await video.play()
      } catch {
        // Autoplay rejection is not fatal — the stream still renders.
      }

      const detector = new window.BarcodeDetector!({ formats: NATIVE_FORMATS })
      const tick = async () => {
        if (cancelled || doneRef.current) return
        try {
          const found = await detector.detect(video)
          if (found.length > 0 && found[0].rawValue) {
            finish(found[0].rawValue)
            return
          }
        } catch {
          // Transient per-frame decode failures are expected.
        }
        raf = requestAnimationFrame(tick)
      }
      raf = requestAnimationFrame(tick)
    }

    async function startZxing(video: HTMLVideoElement) {
      // ZXing opens and owns the camera here — do not hand it a stream we
      // opened ourselves, or teardown leaves the camera light on.
      const reader = new BrowserMultiFormatReader(ZXING_HINTS)
      controls = await reader.decodeFromVideoDevice(undefined, video, (result) => {
        if (result) finish(result.getText())
      })
      if (cancelled) controls.stop()
    }

    async function start() {
      const video = videoRef.current
      if (!video) return
      if (!navigator.mediaDevices?.getUserMedia) {
        setError('This browser has no camera access. Enter the barcode manually.')
        return
      }
      const useNative = Boolean(window.BarcodeDetector)
      setEngine(useNative ? 'native' : 'zxing')
      try {
        await (useNative ? startNative(video) : startZxing(video))
      } catch {
        setError('Camera unavailable — check permissions, or type the barcode below.')
      }
    }

    void start()

    return () => {
      cancelled = true
      cancelAnimationFrame(raf)
      controls?.stop()
      stream?.getTracks().forEach((track) => track.stop())
    }
  }, [])

  const submitManual = useCallback(
    (e: FormEvent) => {
      e.preventDefault()
      const code = manual.trim()
      if (code) onDetected(code)
    },
    [manual, onDetected],
  )

  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <div>
            <div className="sheet-title">Scan a barcode</div>
            <div className="sheet-sub">
              {error
                ? 'Manual entry'
                : engine === 'native'
                  ? 'Point the camera at the product barcode'
                  : engine === 'zxing'
                    ? 'Hold steady — decoding in software'
                    : 'Starting camera…'}
            </div>
          </div>
          <button className="btn-ghost btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        <video
          ref={videoRef}
          className="scanner-video"
          muted
          playsInline
          style={error ? { display: 'none' } : undefined}
        />
        {error && (
          <p className="error" style={{ marginBottom: 14 }}>
            {error}
          </p>
        )}

        <p className="scanner-hint">
          The camera needs HTTPS or localhost — on the Railway domain it just works.
        </p>

        <form onSubmit={submitManual}>
          <div className="field">
            <label>Or type the number under the barcode</label>
            <input
              value={manual}
              onChange={(e) => setManual(e.target.value)}
              inputMode="numeric"
              placeholder="e.g. 3017620422003"
            />
          </div>
          <button className="btn-primary" type="submit" disabled={!manual.trim()}>
            Look up
          </button>
        </form>
      </div>
    </div>
  )
}
