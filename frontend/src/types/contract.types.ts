export type ContractType = 'full_service' | 'preventive_only' | 'labour_only' | 'warranty'
export type ContractStatus = 'draft' | 'upcoming' | 'active' | 'expiring_soon' | 'expired' | 'cancelled'

export interface CompanyRef { id: string; name_ar: string; name_en: string | null; logo_version: string | null }
export interface CompanyContact extends CompanyRef { phone: string | null; email: string | null; contact_person: string | null }
export interface MaintenanceCompany extends CompanyContact {
  address: string | null; commercial_register: string | null; tax_number: string | null; specialities: string | null
  notes: string | null; is_active: boolean; created_at: string; updated_at: string
}
export type CompanyInput = Partial<Omit<MaintenanceCompany, 'id' | 'logo_version' | 'created_at' | 'updated_at'>>

export interface MaintenanceContract {
  id: string; contract_number: string; title: string; hospital: { id: string; name: string }; company: CompanyContact
  contract_type: ContractType; status: ContractStatus; start_date: string; end_date: string; days_remaining: number | null
  device_count: number
  /** Money is an exact decimal string. Null for technicians (commercial_hidden). */
  value: string | null; currency: string | null; payment_terms: string | null; penalties: string | null; notes: string | null
  commercial_hidden: boolean
  preventive_visits_per_year: number | null; response_time_hours: number | null; repair_time_hours: number | null
  parts_included: boolean; exclusions: string | null; renewal_notice_days: number; protocol_language: 'ar' | 'en'
  signed_date: string | null; first_party_name: string | null; first_party_title: string | null
  second_party_name: string | null; second_party_title: string | null
  cancelled_at: string | null; cancel_reason: string | null; created_at: string; updated_at: string
}
export interface ContractTerms {
  contract_number?: string; title?: string; company_id?: string; contract_type?: ContractType; start_date?: string; end_date?: string
  value?: string | null; currency?: string; payment_terms?: string | null; preventive_visits_per_year?: number | null
  response_time_hours?: number | null; repair_time_hours?: number | null; parts_included?: boolean; exclusions?: string | null
  penalties?: string | null; renewal_notice_days?: number; notes?: string | null; protocol_language?: 'ar' | 'en'
}
export interface Signatures { signed_date: string; first_party_name: string; first_party_title: string; second_party_name: string; second_party_title: string }
export interface AmendmentInput extends Signatures { description: string; changes: ContractTerms; add_device_ids: string[]; remove_device_ids: string[] }
export interface ContractAmendment extends Signatures {
  id: string; number: number; description: string; created_at: string
  changes: { fields: Record<string, { from: string | number | boolean | null; to: string | number | boolean | null }>; devices_added: { device_code: string; name: string }[]; devices_removed: { device_code: string; name: string }[] }
}
export interface ContractSummary { total: number; by_status: Record<ContractStatus, number>; value_in_force: Record<string, string> | null }
export interface CoveredDevice {
  id: string; device_code: string; name: string; serial_number: string | null; manufacturer_name: string; model_name: string
  department_name: string; hospital_name: string; is_archived: boolean
}
interface TimeAgainstAgreement { agreed_hours: number | null; measured: number; average_hours: number | null; within: number | null }
export interface ContractPerformance {
  period_from: string; period_to: string; preventive_visits_per_year: number | null; visits_agreed_total: number | null
  visits_expected_to_date: number | null; preventive_visits_done: number; records_total: number; faults: number; faults_visited: number
  response: TimeAgainstAgreement; repair: TimeAgainstAgreement
}
export interface HistoryEvent {
  at: string; event: 'created' | 'updated' | 'signed' | 'cancelled' | 'amended' | 'devices_added' | 'devices_removed' | 'document_added'
  by: string | null; fields: string[]; devices: string[]; amendment_number: number | null; document: string | null
}
export interface ContractDocument {
  id: string; kind: 'final_protocol' | 'amendment' | 'signed_scan' | 'other'; amendment_number: number | null; file_name: string | null
  mime_type: string | null; file_size_bytes: number | null; uploaded_by: string; created_at: string
}
export interface Clause { title: string; text: string }
export interface ClauseSet { ar: Clause[]; en: Clause[] }
export interface ClausesResponse { clauses: ClauseSet; source: 'default' | 'organization' | 'contract'; placeholders: string[]; editable: boolean }
export interface ProtocolState { ready: boolean; missing: { field: string; label_ar: string; label_en: string }[] }
export interface DeviceCoverage {
  contract_id: string; contract_number: string; title: string; contract_type: ContractType; status: ContractStatus; start_date: string
  end_date: string; days_remaining: number; response_time_hours: number | null; repair_time_hours: number | null; parts_included: boolean; company: CompanyContact
}
export interface ContractFilters {
  search?: string; hospital_id?: string; company_id?: string; contract_type?: string; status?: string[]; device_id?: string; ends_from?: string; ends_to?: string
}
