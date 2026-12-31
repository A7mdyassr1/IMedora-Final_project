import { useEffect, useRef, type RefObject } from 'react'

import { cableRoute, roundedPath, type Box, type PlugTarget, type Signal } from './loginScene'

const OPEN_DELAY = 0.45, OPEN_TIME = 0.75 // seconds: the screen turns on first, all done after 1.2 s
const STIFFNESS = 190, DAMPING = 19 // a soft spring
const PULSE_TIME = 0.3
const PULSES = [0, 1, 2, 3]

interface Props {
  cardRef: RefObject<HTMLElement | null>
  sectionRef: RefObject<HTMLElement | null>
  portRef: RefObject<HTMLElement | null>
  target: PlugTarget
  /** Changes when the form or the reading direction changes, so the positions are measured again. */
  layout: string
  keystroke: Signal
  beat: Signal
  reduced: boolean
}

/** Drawn over the card, in pixels, from the measured positions of the monitor and the field. */
export default function ConnectorCable({ cardRef, sectionRef, portRef, target, layout, keystroke, beat, reduced }: Props) {
  const groupRef = useRef<SVGGElement>(null)
  const targetRef = useRef(target)
  const retargetRef = useRef<() => void>(() => {})

  useEffect(() => {
    targetRef.current = target
    retargetRef.current()
  }, [target, layout])

  useEffect(() => {
    const card = cardRef.current, section = sectionRef.current, port = portRef.current, group = groupRef.current
    if (!card || !section || !port || !group) return
    const lines = [...group.querySelectorAll<SVGPathElement>('path[data-line]')]
    const plug = group.querySelector<SVGGElement>('[data-plug]')
    const body = group.querySelector<SVGGElement>('[data-plug-body]')
    const pulses = [...group.querySelectorAll<SVGCircleElement>('circle[data-pulse]')]
    if (!plug || !body || !lines.length) return

    let from = { x: 0, y: 0 }, area: Box | null = null, field: Box | null = null
    let y = NaN, speed = 0
    let clock = reduced ? OPEN_DELAY + OPEN_TIME : 0
    const travelling = new Map<number, number>() // pulse circle -> progress 0..1
    let frame = 0, last = 0

    const measure = () => {
      const origin = card.getBoundingClientRect()
      const box = (element: Element): Box => {
        const r = element.getBoundingClientRect()
        return { left: r.left - origin.left, right: r.right - origin.left, top: r.top - origin.top, bottom: r.bottom - origin.top }
      }
      const element = document.getElementById(targetRef.current)
      if (!element) return false
      const socket = box(port)
      from = { x: (socket.left + socket.right) / 2, y: (socket.top + socket.bottom) / 2 }
      area = box(section)
      field = box(element)
      return true
    }
    const goal = () => field ? (field.top + field.bottom) / 2 : 0
    const settled = () => Math.abs(goal() - y) < 0.3 && Math.abs(speed) < 4

    const paint = () => {
      if (!area || !field) return
      const opened = Math.min(1, Math.max(0, (clock - OPEN_DELAY) / OPEN_TIME))
      const reach = 1 - (1 - opened) ** 3
      const gap = Math.min(7, Math.abs(goal() - y) * 0.25)
      const route = cableRoute(from, area, field, y, gap)
      const d = roundedPath(route.points, 20)
      for (const line of lines) {
        line.setAttribute('d', d)
        line.style.strokeDasharray = reach < 1 ? `${reach} 2` : 'none'
      }
      const length = lines[0].getTotalLength()
      const end = lines[0].getPointAtLength(length * reach)
      const before = lines[0].getPointAtLength(Math.max(0, length * reach - 2))
      const angle = reach < 1 ? (Math.atan2(end.y - before.y, end.x - before.x) * 180) / Math.PI : route.direction === 1 ? 0 : 180
      plug.setAttribute('transform', `translate(${end.x.toFixed(2)} ${end.y.toFixed(2)}) rotate(${angle.toFixed(1)})`)
      body.setAttribute('transform', `scale(${(route.plugLength / 18).toFixed(3)})`)
      group.style.visibility = opened > 0 ? 'visible' : 'hidden'
      group.dataset.connected = String(reach === 1 && settled())
      pulses.forEach((circle, index) => {
        const progress = travelling.get(index)
        circle.style.opacity = progress === undefined ? '0' : '1'
        if (progress === undefined) return
        const point = lines[0].getPointAtLength(length * (1 - progress))
        circle.setAttribute('cx', String(point.x))
        circle.setAttribute('cy', String(point.y))
      })
    }

    const step = (now: number) => {
      const elapsed = Math.min(32, now - (last || now)) / 1000
      last = now
      clock += elapsed
      speed += ((goal() - y) * STIFFNESS - speed * DAMPING) * elapsed
      y += speed * elapsed
      for (const [index, progress] of travelling) {
        const next = progress + elapsed / PULSE_TIME
        if (next < 1) travelling.set(index, next)
        else { travelling.delete(index); beat.emit() }
      }
      const done = clock >= OPEN_DELAY + OPEN_TIME && settled() && travelling.size === 0
      if (done) { y = goal(); speed = 0 }
      paint()
      frame = done ? 0 : requestAnimationFrame(step)
    }
    const run = () => {
      if (frame || reduced || document.hidden) return
      last = 0
      frame = requestAnimationFrame(step)
    }
    const place = () => { // no travel: first position, a resize, or reduced motion
      if (!measure()) return
      y = goal()
      speed = 0
      paint()
    }

    const onLayout = () => { // a moving plug keeps moving, towards the new position
      if (frame) measure()
      else place()
    }

    const observer = new ResizeObserver(onLayout)
    for (const element of [card, section, port, ...section.children]) observer.observe(element)
    window.addEventListener('resize', onLayout)
    document.fonts?.addEventListener('loadingdone', onLayout)
    retargetRef.current = () => {
      if (reduced || Number.isNaN(y)) { place(); return }
      if (measure()) run()
    }
    const unsubscribe = keystroke.subscribe(() => {
      if (reduced) return
      const free = PULSES.find((index) => !travelling.has(index))
      if (free === undefined || clock < OPEN_DELAY + OPEN_TIME) { beat.emit(); return } // the heartbeat still counts the key
      travelling.set(free, 0)
      run()
    })
    const onVisibility = () => {
      if (document.hidden) { cancelAnimationFrame(frame); frame = 0 } else run()
    }
    document.addEventListener('visibilitychange', onVisibility)
    place()
    run()
    return () => {
      cancelAnimationFrame(frame)
      frame = 0
      retargetRef.current = () => {}
      observer.disconnect()
      unsubscribe()
      window.removeEventListener('resize', onLayout)
      document.fonts?.removeEventListener('loadingdone', onLayout)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [beat, cardRef, keystroke, portRef, reduced, sectionRef])

  return (
    <svg className="login-cable" aria-hidden="true" focusable="false">
      <g ref={groupRef} style={{ visibility: 'hidden' }}>
        <path data-line="edge" pathLength={1} className="cable-edge" />
        <path data-line="core" pathLength={1} className="cable-core" />
        {PULSES.map((index) => <circle key={index} data-pulse="" r="3.4" className="cable-pulse" />)}
        <g data-plug="">
          <g data-plug-body="">
            <rect x="-3" y="-5" width="8" height="10" rx="3" className="plug-sleeve" />
            <rect x="3" y="-8" width="15" height="16" rx="4.5" className="plug-body" />
            <circle cx="11" cy="0" r="3.2" className="plug-light" />
          </g>
        </g>
      </g>
    </svg>
  )
}
