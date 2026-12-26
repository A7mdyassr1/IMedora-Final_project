import { useMemo, useState, type ReactNode } from 'react'

import { useAiAssistant } from '../hooks/useAiAssistant'
import { AssistantContext, type AssistantDevice } from './assistantStore'

/** One conversation for the whole signed-in app: the floating panel and the assistant page show the same state. */
export default function AssistantProvider({ children }: { children: ReactNode }) {
  const [device, setDevice] = useState<AssistantDevice | null>(null)
  const [draft, setDraft] = useState('')
  const chat = useAiAssistant(device?.id)
  const state = useMemo(() => ({ ...chat, device, setDevice, draft, setDraft }), [chat, device, draft])
  return <AssistantContext.Provider value={state}>{children}</AssistantContext.Provider>
}
