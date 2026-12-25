import { useEffect, useSyncExternalStore } from 'react'

// Whether the assistant page is waiting for an answer, for the robot on the floating button outside that page.
let thinking = false
const listeners = new Set<() => void>()
const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
const set = (value: boolean) => {
  thinking = value
  for (const listener of listeners) listener()
}

export const useAssistantThinking = () => useSyncExternalStore(subscribe, () => thinking, () => false)

/** Called by the assistant page with its real loading state; ends with the answer, an error or leaving the page. */
export function useReportThinking(sending: boolean) {
  useEffect(() => {
    if (!sending) return
    set(true)
    return () => set(false)
  }, [sending])
}
