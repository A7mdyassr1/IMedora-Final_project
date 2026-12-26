import { useEffect, useRef, type RefObject } from 'react'

import EcgTrace from './EcgTrace'
import { gearPath, type Signal, type TraceMode } from './loginScene'

const GEAR = gearPath(27, 21)

interface Props {
  mode: TraceMode
  status: string
  keystroke: Signal
  beat: Signal
  reduced: boolean
  /** The socket the cable leaves from. */
  portRef: RefObject<HTMLSpanElement | null>
}

/** The medical monitor. Decorative: LoginPage announces the states that matter to screen readers. */
export default function MonitorScene({ mode, status, keystroke, beat, reduced, portRef }: Props) {
  const gearRef = useRef<SVGGElement>(null)

  useEffect(() => {
    if (reduced) return
    let angle = 0
    return keystroke.subscribe(() => {
      angle += 9
      if (gearRef.current) gearRef.current.style.transform = `rotate(${angle}deg)`
    })
  }, [keystroke, reduced])

  return (
    <div className="monitor" aria-hidden="true">
      <svg className="monitor-body" viewBox="0 0 400 262">
        <path d="M150 236h100l12 20H138z" fill="#c3d6d6" />
        <rect x="112" y="252" width="176" height="9" rx="4.5" fill="#dfeaea" />
        <rect x="2" y="2" width="396" height="236" rx="26" fill="#f4f8f9" stroke="#c3d6d6" strokeWidth="2" />
        <rect x="18" y="18" width="290" height="204" rx="15" fill="#0d2730" />
        <g transform="translate(353 120)">
          <circle r="35" fill="#e3edee" />
          <g ref={gearRef} className="monitor-gear">
            <path d={GEAR} fill="#198478" />
            <circle r="13.5" fill="#f4f8f9" />
            <path d="M-2.8-8.4h5.6v5.6h5.6v5.6H2.8v5.6h-5.6V2.8h-5.6v-5.6h5.6z" fill="#198478" stroke="#198478" strokeWidth="1.6" strokeLinejoin="round" />
          </g>
        </g>
      </svg>
      <div className="monitor-screen">
        <EcgTrace mode={mode} beat={beat} reduced={reduced} />
        <span className="monitor-status">{status}</span>
      </div>
      <span ref={portRef} className="monitor-port" />
    </div>
  )
}
