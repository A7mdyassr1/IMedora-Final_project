import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import {
  attachmentService,
  type AttachmentCallerContext,
  type AttachmentListFilters,
  type AttachmentParentOption,
  type AttachmentParentType,
  type AttachmentRecord,
} from '../../../services/attachment.service'

export function useAttachmentCaller(): AttachmentCallerContext | null {
  const { user } = useAuth()
  return useMemo<AttachmentCallerContext | null>(
    () =>
      user
        ? {
            user_id: user.id,
            full_name: user.full_name,
            organization_id: user.organization_id,
            hospital_id: user.hospital_id,
            department_id: user.department_id,
            role: user.role,
          }
        : null,
    [user],
  )
}

export function useAttachments(filters: AttachmentListFilters = {}) {
  const caller = useAttachmentCaller()
  const { text } = useLanguage()
  const parentType = filters.parent_type ?? 'all'
  const parentId = filters.parent_id ?? ''
  const mimeType = filters.mime_type ?? 'all'
  const query = filters.q ?? ''
  const page = filters.page ?? 1
  const pageSize = filters.page_size ?? 50

  const [state, setState] = useState<{
    key: string
    items: AttachmentRecord[]
    total: number
    hasError: boolean
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.role ?? ''}:${caller?.hospital_id ?? ''}:${parentType}:${parentId}:${mimeType}:${query}:${page}:${pageSize}:${reloadTick}`
  const loading = Boolean(caller) && state?.key !== requestKey
  const items = state?.key === requestKey ? state.items : []
  const total = state?.key === requestKey ? state.total : 0
  const error = state?.key === requestKey && state.hasError
    ? text('تعذر تحميل المرفقات. يرجى المحاولة مرة أخرى.', 'Could not load attachments. Please try again.')
    : null

  const reload = useCallback(() => {
    setReloadTick((tick) => tick + 1)
  }, [])

  useEffect(() => {
    return subscribeDomainEvents(['attachments', 'devices', 'tickets', 'maintenance'], reload)
  }, [reload])

  useEffect(() => {
    if (!caller) return
    let active = true

    attachmentService
      .listAttachments(
        {
          parent_type: parentType,
          parent_id: parentId || undefined,
          mime_type: mimeType,
          q: query,
          page,
          page_size: pageSize,
        },
        caller,
      )
      .then((result) => {
        if (!active) return
        setState({
          key: requestKey,
          items: result.items,
          total: result.total,
          hasError: false,
        })
      })
      .catch(() => {
        if (!active) return
        setState({
          key: requestKey,
          items: [],
          total: 0,
          hasError: true,
        })
      })

    return () => {
      active = false
    }
  }, [caller, parentType, parentId, mimeType, query, page, pageSize, requestKey])

  return {
    caller,
    items,
    total,
    loading,
    error,
    reload,
  }
}

export function useAttachmentParents(parentType: AttachmentParentType, reloadToken = 0) {
  const caller = useAttachmentCaller()
  const { text } = useLanguage()
  const [state, setState] = useState<{
    key: string
    options: AttachmentParentOption[]
    hasError: boolean
  } | null>(null)
  const [retryTick, setRetryTick] = useState(0)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.role ?? ''}:${caller?.hospital_id ?? ''}:${parentType}:${reloadToken}:${retryTick}`
  const loading = Boolean(caller) && state?.key !== requestKey
  const options = state?.key === requestKey ? state.options : []
  const error = state?.key === requestKey && state.hasError
    ? text('تعذر تحميل قائمة العناصر المرتبطة.', 'Could not load linked items list.')
    : null

  const retry = useCallback(() => setRetryTick((tick) => tick + 1), [])

  useEffect(() => {
    if (!caller) return
    let active = true

    attachmentService
      .listParentOptions(parentType, caller)
      .then((result) => {
        if (!active) return
        setState({ key: requestKey, options: result, hasError: false })
      })
      .catch(() => {
        if (!active) return
        setState({
          key: requestKey,
          options: [],
          hasError: true,
        })
      })

    return () => {
      active = false
    }
  }, [caller, parentType, requestKey])

  return { options, loading, error, retry }
}
