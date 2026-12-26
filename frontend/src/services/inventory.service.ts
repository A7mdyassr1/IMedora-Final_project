import type {
  CountEntry, DevicePartsCost, InventoryItem, InventoryService, Movement, PartDetails, PartInput, PurchaseList, ReceiptInput,
  ReceiptResult, StockCount, StockCreate, StockFilters, StockRow, StockSettings, StockSummary,
} from '../types/inventory.types'
import type { Page } from '../types/maintenance.types'
import { apiGet, apiGetAll, apiSend, apiUpload, type QueryValue } from './apiClient'
import { emitDomainEvent } from './domainEvents'

export const inventoryService: InventoryService = {
  async listInventory(caller) {
    const rows = await apiGetAll<Pick<StockRow, 'hospital' | 'part' | 'quantity_on_hand' | 'reorder_threshold' | 'is_low_stock'>>('/inventory', { hospital_id: caller.hospital_id })
    return rows.map<InventoryItem>((row) => ({
      organization_id: caller.organization_id,
      hospital_id: row.hospital.id,
      hospital_name: row.hospital.name,
      part: row.part,
      quantity_on_hand: row.quantity_on_hand,
      reorder_threshold: row.reorder_threshold,
      status: row.quantity_on_hand === 0 ? 'out_of_stock' : row.is_low_stock ? 'low_stock' : 'available',
    }))
  },
}
export type { InventoryItem, InventoryService, InventoryStockStatus } from '../types/inventory.types'

const part = (id: string) => `/parts/${encodeURIComponent(id)}`
const row = (id: string) => `/inventory/${encodeURIComponent(id)}`
const count = (id: string) => `/stock-counts/${encodeURIComponent(id)}`

async function changed<T>(request: Promise<T>): Promise<T> {
  const result = await request
  emitDomainEvent('inventory')
  return result
}

/** Parts, stock, movements, purchase list and stock counts. */
export const stockService = {
  parts: (params: { q?: string; category?: string; manufacturer_id?: string; is_active?: boolean; page: number; page_size: number }) => apiGet<Page<PartDetails>>('/parts', params),
  part: (id: string) => apiGet<PartDetails>(part(id)),
  createPart: (input: PartInput) => changed(apiSend<PartDetails>('POST', '/parts', input)),
  updatePart: (id: string, input: PartInput) => changed(apiSend<PartDetails>('PATCH', part(id), input)),
  addPhoto: (id: string, file: File) => changed(apiUpload<PartDetails>(`${part(id)}/photos`, file)),
  replacePhoto: (id: string, photo: string, file: File) => changed(apiUpload<PartDetails>(`${part(id)}/photos/${photo}`, file, {}, 'PUT')),
  mainPhoto: (id: string, photo: string) => changed(apiSend<PartDetails>('POST', `${part(id)}/photos/${photo}/main`)),
  deletePhoto: (id: string, photo: string) => changed(apiSend<PartDetails>('DELETE', `${part(id)}/photos/${photo}`)),

  list: (params: StockFilters & { page: number; page_size: number; sort?: string; order?: string }) => apiGet<Page<StockRow>>('/inventory', { ...params }),
  all: (params: StockFilters) => apiGetAll<StockRow>('/inventory', { ...params }),
  summary: (params: StockFilters) => apiGet<StockSummary>('/inventory/summary', { ...params }),
  purchaseList: (params: StockFilters) => apiGet<PurchaseList>('/inventory/purchase-list', { ...params }),
  create: (input: StockCreate) => changed(apiSend<StockRow>('POST', '/inventory', input)),
  settings: (id: string, input: StockSettings) => changed(apiSend<StockRow>('PATCH', row(id), input)),
  receive: (id: string, input: ReceiptInput) => changed(apiSend<ReceiptResult>('POST', `${row(id)}/receipts`, input)),
  openingCost: (id: string, unit_cost: string, reason: string) => changed(apiSend<StockRow>('POST', `${row(id)}/opening-cost`, { unit_cost, reason })),
  adjust: (id: string, kind: 'correction' | 'loss', quantity_change: number, reason: string) => changed(apiSend<StockRow>('POST', `${row(id)}/adjustments`, { kind, quantity_change, reason })),
  transfer: (inventory_id: string, to_hospital_id: string, quantity: number, reason: string) => changed(apiSend<StockRow[]>('POST', '/inventory/transfers', { inventory_id, to_hospital_id, quantity, reason })),
  movements: (params: Record<string, QueryValue>) => apiGet<Page<Movement>>('/stock-movements', params),

  counts: (params: { hospital_id?: string; status?: string; page: number; page_size: number }) => apiGet<Page<StockCount>>('/stock-counts', params),
  count: (id: string) => apiGet<StockCount>(count(id)),
  startCount: (hospital_id: string, note: string, lines: CountEntry[]) => changed(apiSend<StockCount>('POST', '/stock-counts', { hospital_id, note, lines })),
  saveCount: (id: string, note: string, lines: CountEntry[]) => changed(apiSend<StockCount>('PUT', `${count(id)}/lines`, { note, lines })),
  approveCount: (id: string) => changed(apiSend<StockCount>('POST', `${count(id)}/approve`)),
  cancelCount: (id: string) => changed(apiSend<StockCount>('POST', `${count(id)}/cancel`)),
  deviceCost: (deviceId: string) => apiGet<DevicePartsCost>(`/devices/${encodeURIComponent(deviceId)}/parts-cost`),
}
