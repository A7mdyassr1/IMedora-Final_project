import { useCallback, useEffect, useState } from 'react'

import { ticketService } from '../../../services/ticket.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import type { Ticket, TicketCallerContext } from '../../../types/ticket.types'
import { useLanguage } from '../../../locales/languageStore'

interface TicketsState {
  tickets: Ticket[]
  status: 'loading' | 'loaded' | 'error'
}

export function useTickets(caller: TicketCallerContext | null) {
  const { text } = useLanguage()
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [status, setStatus] = useState<TicketsState['status']>('loading')
  const [hasError, setHasError] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    return subscribeDomainEvents(['tickets', 'devices', 'maintenance'], () => {
      setReloadKey((key) => key + 1)
    })
  }, [])

  useEffect(() => {
    let active = true
    if (!caller) return () => { active = false }

    ticketService.listTickets({ hospital_id: caller.hospital_id, page: 1, page_size: 100 }, caller)
      .then((result) => {
        if (!active) return
        setTickets(result.items)
        setHasError(false)
        setStatus('loaded')
      })
      .catch(() => {
        if (!active) return
        setHasError(true)
        setStatus('error')
      })

    return () => { active = false }
  }, [caller, reloadKey])

  const retry = useCallback(() => {
    setHasError(false)
    setStatus('loading')
    setReloadKey((key) => key + 1)
  }, [])

  return {
    tickets,
    loading: status === 'loading',
    error: hasError ? text('تعذّر تحميل البلاغات. حاول مرة أخرى.', 'Could not load tickets. Please try again.') : null,
    retry,
  }
}
