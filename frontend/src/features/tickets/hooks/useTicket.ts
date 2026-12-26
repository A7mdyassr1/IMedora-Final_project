import { useCallback, useEffect, useState } from 'react'

import { ticketService } from '../../../services/ticket.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import type { TicketCallerContext, TicketDetail } from '../../../types/ticket.types'

export function useTicket(ticketId: string | undefined, caller: TicketCallerContext | null) {
  const [result, setResult] = useState<{ key: string; ticket: TicketDetail | null; error: 'unavailable' | 'error' | null } | null>(null)
  const [retryKey, setRetryKey] = useState(0)
  const requestKey = `${ticketId ?? ''}:${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${retryKey}`

  useEffect(() => {
    return subscribeDomainEvents(['tickets', 'maintenance', 'attachments', 'devices'], () => {
      setRetryKey((key) => key + 1)
    })
  }, [])

  useEffect(() => {
    let active = true
    if (!caller || !ticketId) {
      return () => { active = false }
    }
    ticketService.getTicket(ticketId, caller)
      .then((result) => {
        if (!active) return
        setResult({ key: requestKey, ticket: result, error: null })
      })
      .catch((reason: unknown) => {
        if (!active) return
        setResult({ key: requestKey, ticket: null, error: reason instanceof Error && /not found/i.test(reason.message) ? 'unavailable' : 'error' })
      })
    return () => { active = false }
  }, [ticketId, caller, requestKey, retryKey])

  const retry = useCallback(() => {
    setRetryKey((key) => key + 1)
  }, [])

  const updateTicket = useCallback((ticket: TicketDetail) => {
    setResult({ key: requestKey, ticket, error: null })
  }, [requestKey])

  const current = result?.key === requestKey ? result : null
  const unavailable = !caller || !ticketId
  return {
    ticket: current?.ticket ?? null,
    loading: !unavailable && !current,
    error: unavailable ? 'unavailable' as const : current?.error ?? null,
    retry,
    updateTicket,
  }
}
