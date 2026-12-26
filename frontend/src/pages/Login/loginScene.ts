import { useSyncExternalStore, type MouseEvent } from 'react'

import type { TranslationKey } from '../../locales/translations'
import { ApiError } from '../../services/apiClient'

/** Where the cable is plugged in. The values are the element ids inside the form. */
export type PlugTarget = 'login-email' | 'login-password' | 'login-submit'
export type LoginPhase = 'idle' | 'loading' | 'success'
export type TraceMode = 'live' | 'fast' | 'flat' | 'success'

/** From the accepted login to the redirect: check mark, then the card fades. */
export const SUCCESS_MS = 650
export const SUCCESS_REDUCED_MS = 250
export const FLATLINE_MS = 1000

/** A tiny event without data: animation parts learn THAT a key was pressed, never which one. */
export interface Signal {
  emit: () => void
  subscribe: (listener: () => void) => () => void
}

export function createSignal(): Signal {
  const listeners = new Set<() => void>()
  return {
    emit: () => { for (const listener of listeners) listener() },
    subscribe: (listener) => {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
  }
}

const REDUCED = '(prefers-reduced-motion: reduce)'
const subscribeReduced = (onChange: () => void) => {
  const query = window.matchMedia(REDUCED)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribeReduced, () => window.matchMedia(REDUCED).matches, () => true)
}

/**
 * The real cause of a failed sign-in. A 5xx without the backend's own error body comes from the proxy in front of it:
 * the backend was not reached. A wrong email and a wrong password are the same 401 on purpose.
 */
export function loginErrorKey(reason: unknown): TranslationKey {
  if (!(reason instanceof ApiError)) return 'loginErrorOther'
  if (reason.status === 401) return 'loginErrorCredentials'
  if (reason.status === 429) return 'loginErrorTooMany'
  if (reason.status === 0) return 'loginErrorConnection'
  if (reason.status >= 500) return reason.code === 'unexpected_response' ? 'loginErrorConnection' : 'loginErrorServer'
  return 'loginErrorOther'
}

export function emailProblem(email: string): TranslationKey | null {
  if (!email.trim()) return 'loginEmailMissing'
  return /^[^\s@]+@[^\s@]+$/.test(email.trim()) ? null : 'loginEmailInvalid'
}

/** Sign-in takes an email or a username. Which usernames exist is the server's decision. */
export function identifierProblem(value: string): TranslationKey | null {
  const typed = value.trim()
  if (!typed) return 'loginIdentifierMissing'
  return /^[^\s@]+(@[^\s@]+)?$/.test(typed) ? null : 'loginIdentifierInvalid'
}

export const passwordProblem = (password: string): TranslationKey | null => password ? null : 'loginPasswordMissing'

/**
 * For the buttons of the form: pressing one does not take the focus from the field. Otherwise the field's message would
 * appear between press and release, move the button away from under the pointer, and the click would be lost.
 */
export const keepFieldFocus = (event: MouseEvent) => event.preventDefault()

export interface Point { x: number; y: number }

/** A line through `points` with rounded corners. */
export function roundedPath(points: readonly Point[], radius: number, closed = false): string {
  const n = points.length
  const toward = (from: Point, to: Point, distance: number): Point => {
    const length = Math.hypot(to.x - from.x, to.y - from.y) || 1
    return { x: from.x + ((to.x - from.x) * distance) / length, y: from.y + ((to.y - from.y) * distance) / length }
  }
  const f = (p: Point) => `${p.x.toFixed(2)} ${p.y.toFixed(2)}`
  let d = closed ? '' : `M${f(points[0])}`
  for (let i = closed ? 0 : 1; i < (closed ? n : n - 1); i += 1) {
    const before = points[(i - 1 + n) % n], corner = points[i], after = points[(i + 1) % n]
    const r = Math.min(radius, Math.hypot(corner.x - before.x, corner.y - before.y) / 2, Math.hypot(after.x - corner.x, after.y - corner.y) / 2)
    d += `${d ? 'L' : 'M'}${f(toward(corner, before, r))}Q${f(corner)} ${f(toward(corner, after, r))}`
  }
  return closed ? `${d}Z` : `${d}L${f(points[n - 1])}`
}

export interface Box { left: number; right: number; top: number; bottom: number }

export interface CableRoute {
  points: Point[]
  /** 1: the plug points right, -1: left. */
  direction: 1 | -1
  plugLength: number
}

/**
 * The cable's way from the monitor to a field, from measured positions (all relative to the card). It runs in the
 * empty gutter beside the form and meets the field's nearest side edge from outside, so it cannot cross any text.
 * `y`: the plug's current height; `gap`: how far the plug is pulled out while it moves.
 */
export function cableRoute(port: Point, section: Box, field: Box, y: number, gap = 0): CableRoute {
  const direction = Math.abs(port.x - field.left) <= Math.abs(port.x - field.right) ? 1 : -1
  const edge = direction === 1 ? field.left : field.right
  const gutter = Math.max(12, direction === 1 ? field.left - section.left : section.right - field.right)
  const plugLength = Math.min(18, Math.max(9, gutter * 0.38))
  const lane = edge - direction * Math.min(gutter * 0.68, 40)
  const tail = { x: edge - direction * (plugLength + gap), y }
  const above = port.y <= section.top // the monitor stands above the form (tablet, phone)
  const turn = port.y + Math.max(4, (section.top - port.y) * 0.5)
  const points = above
    ? [port, { x: port.x, y: turn }, { x: lane, y: turn }, { x: lane, y }, tail]
    : [port, { x: lane, y: port.y }, { x: lane, y }, tail]
  return { points, direction, plugLength }
}

/** Eight rounded teeth, as the gear of the logo. */
export function gearPath(outer: number, root: number, teeth = 8): string {
  const points: Point[] = []
  const at = (radius: number, degrees: number) => {
    const angle = (degrees * Math.PI) / 180
    points.push({ x: radius * Math.cos(angle), y: radius * Math.sin(angle) })
  }
  for (let i = 0; i < teeth; i += 1) {
    const middle = (i * 360) / teeth
    at(root, middle - 13); at(outer, middle - 8.5); at(outer, middle + 8.5); at(root, middle + 13)
  }
  return roundedPath(points, outer * 0.09, true)
}
