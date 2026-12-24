import type { MaintenanceCallerContext, PartSummary } from './maintenance.types'

export type InventoryStockStatus = 'available' | 'low_stock' | 'out_of_stock'

export interface InventoryItem {
  organization_id: string
  hospital_id: string
  hospital_name: string
  part: PartSummary
  quantity_on_hand: number
  reorder_threshold: number | null
  status: InventoryStockStatus
}

export type InventoryPart = PartSummary

export interface InventoryService {
  listInventory(caller: MaintenanceCallerContext): Promise<InventoryItem[]>
  listParts(caller: MaintenanceCallerContext): Promise<InventoryPart[]>
}
