import { createContext, useContext, useEffect } from 'react'

import type { useAiAssistant } from '../hooks/useAiAssistant'

/** The device whose page is open; a question asked there is about it. */
export interface AssistantDevice { id: string; name: string }

export interface AssistantState extends ReturnType<typeof useAiAssistant> {
  device: AssistantDevice | null
  setDevice: (device: AssistantDevice | null) => void
  /** The question being typed: kept while the panel is closed. */
  draft: string
  setDraft: (draft: string) => void
}

export const AssistantContext = createContext<AssistantState | null>(null)

export function useAssistant(): AssistantState {
  const state = useContext(AssistantContext)
  if (!state) throw new Error('useAssistant must be used inside AssistantProvider')
  return state
}

/** Called by a device page: until it is left (or the user removes the chip), questions are about this device. */
export function useAssistantDevice(id: string | undefined, name: string | undefined) {
  const { setDevice } = useAssistant()
  useEffect(() => {
    if (!id || !name) return
    setDevice({ id, name })
    return () => setDevice(null)
  }, [id, name, setDevice])
}
