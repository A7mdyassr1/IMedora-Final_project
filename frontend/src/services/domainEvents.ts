export type DomainTopic =
  | 'devices'
  | 'tickets'
  | 'maintenance'
  | 'inventory'
  | 'risk'
  | 'qa'
  | 'attachments'
  | 'notifications'
  | 'contracts'

type DomainListener = (topic: DomainTopic) => void

const listeners = new Set<DomainListener>()

export function subscribeDomainEvents(
  topics: readonly DomainTopic[],
  callback: () => void,
): () => void {
  const topicSet = new Set(topics)
  const listener: DomainListener = (topic) => {
    if (topicSet.has(topic)) {
      callback()
    }
  }
  listeners.add(listener)

  return () => { listeners.delete(listener) }
}

export function emitDomainEvent(...topics: DomainTopic[]): void {
  for (const topic of topics) {
    for (const listener of listeners) {
      listener(topic)
    }
  }
}
