import { useCallback, useEffect, useMemo, useState } from 'react'

import { useAuth } from '../../auth/context/AuthContext'
import { inventoryService } from '../../../services/inventory.service'
import { subscribeDomainEvents } from '../../../services/domainEvents'
import type { InventoryItem, InventoryPart } from '../../../types/inventory.types'
import type { MaintenanceCallerContext } from '../../../types/maintenance.types'
import { useLanguage } from '../../../locales/languageStore'
import { canReadMaintenance } from '../../../utils/maintenancePermissions'

interface RequestResult<T> {
  key: string
  data: T
  hasError: boolean
}

function useInventoryRequest<T>(load: (caller: MaintenanceCallerContext) => Promise<T>, emptyValue: T) {
  const { user } = useAuth()
  const { text } = useLanguage()
  const [retryKey, setRetryKey] = useState(0)
  const [result, setResult] = useState<RequestResult<T> | null>(null)
  const caller = useMemo<MaintenanceCallerContext | null>(() => user && canReadMaintenance(user.role) ? ({
    user_id: user.id,
    full_name: user.full_name,
    organization_id: user.organization_id,
    hospital_id: user.hospital_id,
    role: user.role,
  }) : null, [user])
  const requestKey = `${caller?.user_id ?? ''}:${caller?.organization_id ?? ''}:${caller?.hospital_id ?? ''}:${caller?.role ?? ''}:${retryKey}`

  useEffect(() => {
    return subscribeDomainEvents(['inventory', 'maintenance'], () => {
      setRetryKey((current) => current + 1)
    })
  }, [])

  useEffect(() => {
    if (!caller) return
    let active = true
    load(caller)
      .then((data) => { if (active) setResult({ key: requestKey, data, hasError: false }) })
      .catch(() => { if (active) setResult({ key: requestKey, data: emptyValue, hasError: true }) })
    return () => { active = false }
  }, [caller, emptyValue, load, requestKey])

  const matchesRequest = result?.key === requestKey
  return {
    data: matchesRequest ? result.data : emptyValue,
    loading: Boolean(caller) && !matchesRequest,
    error: matchesRequest && result.hasError ? text('تعذر تحميل البيانات ضمن نطاق مستشفاك. تحقق من الصلاحية ثم أعد المحاولة.', 'Could not load data within your hospital scope. Check permissions and try again.') : null,
    retry: useCallback(() => setRetryKey((current) => current + 1), []),
  }
}

const EMPTY_INVENTORY: InventoryItem[] = []
const EMPTY_PARTS: InventoryPart[] = []

export function useInventoryItems() {
  const load = useCallback((caller: MaintenanceCallerContext) => inventoryService.listInventory(caller), [])
  return useInventoryRequest(load, EMPTY_INVENTORY)
}

export function useInventoryParts() {
  const load = useCallback((caller: MaintenanceCallerContext) => inventoryService.listParts(caller), [])
  return useInventoryRequest(load, EMPTY_PARTS)
}
