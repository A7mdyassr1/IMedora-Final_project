import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { qualityAssuranceService } from '../../../services/qualityAssurance.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import type { QACallerContext, QADueItem, QARecord, QASummary } from '../../../types/qualityAssurance.types'
import { useLanguage } from '../../../locales/languageStore'

export function useQACaller() {
  const { user } = useAuth()
  const caller = useMemo<QACallerContext | null>(() => user ? ({
    user_id: user.id,
    full_name: user.full_name,
    organization_id: user.organization_id,
    hospital_id: user.hospital_id,
    role: user.role,
  }) : null, [user])
  return {
    caller,
    canRead: Boolean(caller && ['admin', 'biomedical_engineer', 'technician'].includes(caller.role)),
    canWrite: Boolean(caller && ['admin', 'biomedical_engineer'].includes(caller.role)),
  }
}

interface QADataState {
  key: string
  records: QARecord[]
  summary: QASummary
  due: QADueItem[]
  hasError: boolean
}

const emptySummary: QASummary = {
  total: 0,
  by_status: { pending: 0, pass: 0, fail: 0 },
  by_type: { inspection: 0, calibration: 0, compliance: 0 },
  hospital_id: null,
  include_archived: false,
}

export function useQAData() {
  const { text } = useLanguage()
  const { caller, canRead } = useQACaller()
  const [retryKey, setRetryKey] = useState(0)
  const [state, setState] = useState<QADataState | null>(null)
  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${retryKey}`

  useEffect(() => {
    return subscribeDomainEvents(['qa', 'devices'], () => {
      setRetryKey((current) => current + 1)
    })
  }, [])
useEffect(() => {
  if (!caller || !canRead) return

  const activeCaller = caller
  let active = true

  async function load() {
    try {
      const pageSize = 100

      const firstPage = await qualityAssuranceService.listRecords(
        { page: 1, page_size: pageSize },
        activeCaller,
      )

      const [remainingPages, summary, duePage] = await Promise.all([
        Promise.all(
          Array.from(
            { length: Math.ceil(firstPage.total / pageSize) - 1 },
            (_, index) =>
              qualityAssuranceService.listRecords(
                { page: index + 2, page_size: pageSize },
                activeCaller,
              ),
          ),
        ),
        qualityAssuranceService.getSummary(null, false, activeCaller),
        qualityAssuranceService.listDue(
          { page: 1, page_size: pageSize },
          activeCaller,
        ),
      ])

      if (active) {
        setState({
          key: requestKey,
          records: [
            ...firstPage.items,
            ...remainingPages.flatMap((page) => page.items),
          ],
          summary,
          due: duePage.items,
          hasError: false,
        })
      }
      } catch {
        if (active) setState({ key: requestKey, records: [], summary: emptySummary, due: [], hasError: true })
      }
    }
    void load()
    return () => { active = false }
  }, [caller, canRead, requestKey])

  const matches = state?.key === requestKey
  return {
    records: matches ? state.records : [],
    summary: matches ? state.summary : emptySummary,
    due: matches ? state.due : [],
    loading: Boolean(caller && canRead) && !matches,
    error: matches && state.hasError ? text('تعذر تحميل سجلات ضمان الجودة ضمن نطاق صلاحيتك.', 'Could not load quality assurance records within your scope.') : null,
    retry: useCallback(() => setRetryKey((current) => current + 1), []),
  }
}
