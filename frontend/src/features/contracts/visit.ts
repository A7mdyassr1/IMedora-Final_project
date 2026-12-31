import type { CompanyVisit } from './components/Coverage'

/** What is sent with the maintenance record. */
export function visitInput(visit: CompanyVisit): CompanyVisit {
  if (!visit.contract_id && !visit.company_id) return {}
  const technician = visit.external_technician?.trim()
  return { ...(visit.contract_id ? { contract_id: visit.contract_id } : { company_id: visit.company_id }), ...(technician ? { external_technician: technician } : {}) }
}
