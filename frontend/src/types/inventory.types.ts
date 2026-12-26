import type { MaintenanceCallerContext, PartSummary } from './maintenance.types'

/** The stock statuses, as the backend calculates them (StockStatus in backend/app/core/enums.py). */
export const INVENTORY_STATUSES = ['available', 'low_stock', 'out_of_stock'] as const
export type InventoryStockStatus = (typeof INVENTORY_STATUSES)[number]
export type PartCategory = 'battery' | 'cable' | 'consumable' | 'display' | 'electronic' | 'filter' | 'mechanical' | 'power' | 'sensor' | 'tubing' | 'other'

export interface InventoryItem {
  organization_id: string
  hospital_id: string
  hospital_name: string
  part: PartSummary
  quantity_on_hand: number
  reorder_threshold: number | null
  status: InventoryStockStatus
}


export interface InventoryService {
  listInventory(caller: MaintenanceCallerContext): Promise<InventoryItem[]>
}

interface NameRef { id: string; name: string }
export interface HospitalRef extends NameRef { code: string }

export interface PartDetails extends PartSummary {
  category: PartCategory; name_en: string | null; main_photo_id: string | null; is_active: boolean
  manufacturer: NameRef | null
  device_models: (NameRef & { manufacturer: NameRef })[]
  /** The main photo comes first. */
  photos: { id: string; is_main: boolean }[]
  description: string | null; created_at: string; updated_at: string
}
export interface PartInput {
  name?: string; name_en?: string | null; part_number?: string; unit?: string; category?: PartCategory
  manufacturer_id?: string | null; device_model_ids?: string[]; description?: string | null; is_active?: boolean
}

/** One part at one hospital. Money is an exact decimal string; null = no price, or hidden from the reader (prices_hidden). */
export interface StockRow {
  id: string; hospital: HospitalRef; part: PartSummary; quantity_on_hand: number; reorder_threshold: number | null
  is_low_stock: boolean; status: InventoryStockStatus; target_quantity: number | null
  store: string | null; shelf: string | null; bin: string | null
  currency: string; average_cost: string | null; value: string | null; target_price: string | null; prices_hidden: boolean
  created_at: string; updated_at: string
}
export interface StockFilters {
  hospital_id?: string; part_id?: string; q?: string; category?: string; manufacturer_id?: string; status?: string; place?: string; unpriced?: boolean
}
export interface StockSummary {
  parts: number; available: number; low_stock: number; out_of_stock: number; units: number; currency: string
  total_value: string | null; unpriced: number | null; used_value_this_month: string | null; prices_hidden: boolean
}
export interface StockSettings {
  reorder_threshold?: number | null; target_quantity?: number | null; target_price?: string | null
  store?: string | null; shelf?: string | null; bin?: string | null
}
export interface StockCreate extends StockSettings { part_id: string; hospital_id: string; quantity_on_hand: number; unit_cost?: string | null; reason?: string | null }
export interface ReceiptInput { quantity: number; unit_price: string; supplier_id: string; received_on: string; invoice_number: string; note: string }
export interface ReceiptResult {
  inventory: StockRow; previous_average_cost: string | null
  price_warning: { target_price: string; unit_price: string; difference: string; percent: string } | null
}

export type MovementKind = 'opening' | 'opening_cost' | 'restock' | 'usage' | 'usage_change' | 'usage_return' | 'loss' | 'correction' | 'transfer_out' | 'transfer_in'
export interface Movement {
  id: string; at: string; kind: MovementKind; inventory_id: string; part: PartSummary; hospital: HospitalRef
  quantity_change: number; quantity_before: number; quantity_after: number; reason: string | null
  supplier: { id: string; name_ar: string; name_en: string | null } | null; invoice_number: string | null; received_on: string | null
  maintenance_record_id: string | null; transfer_id: string | null; other_hospital: HospitalRef | null; stock_count_id: string | null
  by: { id: string; name: string; role: string } | null
  currency: string; unit_cost: string | null; value: string | null; average_cost_after: string | null; prices_hidden: boolean
}

export interface PurchaseLine {
  inventory: StockRow; suggested_quantity: number | null; expected_price: string | null
  price_source: 'target' | 'last_purchase' | null; line_total: string | null
}
export interface PurchaseList { items: PurchaseLine[]; currency: string; total: string | null; without_price: number; without_target: number; prices_hidden: boolean }

export interface CountLine {
  inventory_id: string; part: PartSummary; store: string | null; shelf: string | null; bin: string | null
  system_quantity: number; counted_quantity: number; difference: number; unit_cost: string | null; difference_value: string | null
  changed_since: boolean
}
export interface StockCount {
  id: string; hospital: HospitalRef; status: 'draft' | 'approved' | 'cancelled'; note: string | null
  created_by: { name: string } | null; created_at: string; approved_by: { name: string } | null; approved_at: string | null
  lines_total: number; lines_different: number; currency: string
  surplus_value: string; shortage_value: string; net_value: string; unpriced_differences: number
  lines: CountLine[] | null
}
export interface CountEntry { inventory_id: string; counted_quantity: number }
export interface DevicePartsCost { device_id: string; currency: string; total: string; lines: number; lines_without_price: number }
