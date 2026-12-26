import { useCallback, useEffect, useRef, useState } from 'react'

import { subscribeDomainEvents, type DomainTopic } from '../services/domainEvents'

/** Loads data for `key` (null = nothing to load). The previous data stays visible while it reloads. */
export function useLoad<T>(key: string | null, load: () => Promise<T>, topics?: readonly DomainTopic[]) {
  const [state, setState] = useState<{ key: string | null; data: T | null; error: unknown }>({ key: null, data: null, error: null })
  const [attempt, setAttempt] = useState(0)
  const loader = useRef(load)
  useEffect(() => { loader.current = load })
  const reload = useCallback(() => setAttempt((n) => n + 1), [])
  const topicKey = topics?.join()
  useEffect(() => topicKey ? subscribeDomainEvents(topicKey.split(',') as DomainTopic[], reload) : undefined, [topicKey, reload])

  const current = key === null ? null : `${attempt}|${key}`
  useEffect(() => {
    if (current === null) return
    let active = true
    loader.current()
      .then((data) => { if (active) setState({ key: current, data, error: null }) })
      .catch((error: unknown) => { if (active) setState((old) => ({ key: current, data: old.data, error })) })
    return () => { active = false }
  }, [current])

  return { data: key === null ? null : state.data, loading: current !== null && state.key !== current, error: state.key === current ? state.error : null, reload }
}
