import type { InventoryItem, InventoryPart, InventoryService } from '../types/inventory.types'
import { apiGetAll } from './apiClient'

interface StockRow {
  hospital: { id: string; name: string; code: string }
  part: InventoryPart
  quantity_on_hand: number
  reorder_threshold: number | null
  is_low_stock: boolean
}

export const inventoryService: InventoryService = {
  async listInventory(caller) {
    const rows = await apiGetAll<StockRow>('/inventory', { hospital_id: caller.hospital_id })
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
  listParts: () => apiGetAll<InventoryPart>('/parts'),
}
export type { InventoryItem, InventoryPart, InventoryService, InventoryStockStatus } from '../types/inventory.types'
