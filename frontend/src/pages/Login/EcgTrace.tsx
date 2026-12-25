import { useEffect, useRef } from 'react'

import type { Signal, TraceMode } from './loginScene'

const TRACE = '#5bd6c4'
const FLAT = '#e58fa0' // the pink of the logo dot, lighter for the dark screen
const SPEED = 92 // pixels per second
const GAP = 22 // empty pixels ahead of the writing point
const CHECK_MS = 360

const wave = (x: number, centre: number, width: number) => Math.exp(-(((x - centre) / width) ** 2) / 2)
/** One heartbeat (P, QRS, T) over 0.5 s; height 1 = the R peak. A drawing, not a measurement. */
const heartbeat = (x: number) => x < 0 || x > 0.5 ? 0
  : 0.13 * wave(x, 0.08, 0.018) - 0.14 * wave(x, 0.172, 0.009) + wave(x, 0.2, 0.011)
    - 0.28 * wave(x, 0.231, 0.01) + 0.24 * wave(x, 0.36, 0.03)

interface Props {
  mode: TraceMode
  /** Emits once per keystroke that reached the monitor. */
  beat: Signal
  reduced: boolean
}

export default function EcgTrace({ mode, beat, reduced }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const modeRef = useRef(mode)
  const redrawRef = useRef<() => void>(() => {})

  useEffect(() => {
    modeRef.current = mode
    redrawRef.current()
  }, [mode])

  useEffect(() => {
    const canvas = canvasRef.current
    const context = canvas?.getContext('2d')
    if (!canvas || !context) return

    let width = 0, height = 0
    let samples = new Float32Array(0)
    let head = 0, fraction = 0 // writing point, and the part of a pixel not written yet
    let time = 0, beatAt = -0.55, beatPace = 1, waiting = 0
    let checkStart = 0
    let frame = 0, last = 0

    const nextSample = () => {
      time += 1 / SPEED
      const current = modeRef.current
      const since = time - beatAt
      if (current !== 'flat') {
        const rest = current === 'fast' ? 0.46 : 1.35
        if (waiting > 0 && since > 0.5 / beatPace) { waiting -= 1; beatAt = time; beatPace = 1.9 }
        else if (since > rest) { beatAt = time; beatPace = current === 'fast' ? 1.6 : 1 }
      }
      return current === 'flat' ? 0 : heartbeat((time - beatAt) * beatPace)
    }

    const line = (from: number, to: number, alpha: number) => {
      if (to - from < 2) return
      context.globalAlpha = alpha
      context.beginPath()
      for (let x = from; x < to; x += 1) {
        const y = height * 0.62 - samples[x] * height * 0.46
        if (x === from) context.moveTo(x, y)
        else context.lineTo(x, y)
      }
      context.stroke()
      context.globalAlpha = 1
    }

    const drawCheck = (progress: number) => {
      const size = Math.min(width * 0.5, height * 0.62), x = width / 2, y = height / 2
      const points = [[x - size * 0.42, y + size * 0.02], [x - size * 0.12, y + size * 0.32], [x + size * 0.44, y - size * 0.32]]
      const first = Math.min(1, progress / 0.35), second = Math.max(0, (progress - 0.35) / 0.65)
      context.lineWidth = 4
      context.beginPath()
      context.moveTo(points[0][0], points[0][1])
      context.lineTo(points[0][0] + (points[1][0] - points[0][0]) * first, points[0][1] + (points[1][1] - points[0][1]) * first)
      if (second > 0) context.lineTo(points[1][0] + (points[2][0] - points[1][0]) * second, points[1][1] + (points[2][1] - points[1][1]) * second)
      context.stroke()
    }

    const draw = (now: number) => {
      context.clearRect(0, 0, width, height)
      const current = modeRef.current
      context.strokeStyle = context.fillStyle = current === 'flat' ? FLAT : TRACE
      context.lineWidth = 2
      context.lineJoin = context.lineCap = 'round'
      if (current === 'success') {
        checkStart ||= now
        drawCheck(reduced ? 1 : Math.min(1, (now - checkStart) / CHECK_MS))
        return
      }
      checkStart = 0
      if (reduced) { line(0, width, 1); return }
      line(0, head, 1)
      line(Math.min(width, head + GAP), width, 0.45)
      if (head > 0) {
        context.beginPath()
        context.arc(head, height * 0.62 - samples[head - 1] * height * 0.46, 3, 0, Math.PI * 2)
        context.fill()
      }
    }

    const step = (now: number) => {
      const elapsed = Math.min(50, now - (last || now)) / 1000
      last = now
      fraction += elapsed * SPEED
      for (; fraction >= 1 && width > 0; fraction -= 1) {
        samples[head] = nextSample()
        head = (head + 1) % width
      }
      if (modeRef.current === 'flat') { // the beats already on the screen sink into the line
        const keep = Math.exp(-elapsed / 0.09)
        for (let x = 0; x < width; x += 1) samples[x] *= keep
      }
      draw(now)
      frame = requestAnimationFrame(step)
    }
    const stop = () => { cancelAnimationFrame(frame); frame = 0 }
    const start = () => {
      if (reduced || frame || document.hidden) return
      last = 0
      frame = requestAnimationFrame(step)
    }
    const drawStill = () => {
      if (!reduced) return
      for (let x = 0; x < width; x += 1) samples[x] = modeRef.current === 'flat' ? 0 : heartbeat((x % 64) / SPEED - 0.08)
      draw(0)
    }

    const resize = () => {
      const w = Math.round(canvas.clientWidth), h = Math.round(canvas.clientHeight)
      if (!w || !h || (w === width && h === height)) return
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      width = w; height = h
      canvas.width = w * ratio; canvas.height = h * ratio
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
      samples = new Float32Array(w)
      head = 0
      drawStill()
    }

    const observer = new ResizeObserver(resize)
    observer.observe(canvas)
    resize()
    redrawRef.current = drawStill
    const unsubscribe = beat.subscribe(() => { waiting = Math.min(waiting + 1, 4) })
    const onVisibility = () => { if (document.hidden) stop(); else start() }
    document.addEventListener('visibilitychange', onVisibility)
    start()
    return () => {
      stop()
      redrawRef.current = () => {}
      observer.disconnect()
      unsubscribe()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [beat, reduced])

  return <canvas ref={canvasRef} className="monitor-trace" aria-hidden="true" />
}
