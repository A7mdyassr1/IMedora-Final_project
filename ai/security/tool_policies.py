"""
Tool permission matrix (Phase AI-9): one explicit policy per AI tool.

Every tool is READ-ONLY. ToolRegistry refuses to build if any tool has no policy
(fail closed), and the tests check that each policy matches its tool's real
signature (e.g. that hospital_param exists on the tool).

access kinds - decide how scope is enforced (ai/security/scoped_provider.py):
  resource           - one record (or its history) selected by id; every returned record
                       is checked against the authorized hospitals
  list               - list query; results are filtered to the authorized hospitals
  provider_aggregate - the DataProvider computes the numbers itself, so results cannot be
                       filtered afterwards: allowed for ONE hospital at a time only
  computed_aggregate - computed in the AI from records that pass the scope filter first
                       (analytics), so a multi-hospital run sees only authorized hospitals
  reference          - general knowledge / documents: not hospital data (organization level)
"""
from dataclasses import dataclass
from typing import Dict, Optional

from ai.security.permissions import (
    ANALYTICS_READ, DEVICE_READ, DOCUMENTS_READ, INVENTORY_READ, KNOWLEDGE_READ, MAINTENANCE_READ, QA_READ,
    RISK_READ, TICKET_READ, Scope,
)


@dataclass(frozen=True)
class ToolPolicy:
    permission: str
    level: Scope                       # HOSPITAL (per-hospital grant) or ORGANIZATION (org-level grant)
    access: str
    hospital_param: Optional[str] = None   # argument that selects a hospital (untrusted: validated against context)
    multi_hospital: bool = False       # may one call span several hospitals (needs cross_hospital:read)
    enforceable: bool = True           # False = the data source cannot be limited to a hospital: always denied
    exposure: str = ""                 # sensitive data the tool can return
    limitation: str = ""


def _h(permission: str, access: str, exposure: str, hospital_param: Optional[str] = None, multi: bool = True,
       enforceable: bool = True, limitation: str = "") -> ToolPolicy:
    return ToolPolicy(permission, Scope.HOSPITAL, access, hospital_param, multi, enforceable, exposure, limitation)


DEVICE = "device identity, serial number, location, status"
MAINT = "maintenance descriptions (free text), technician names"
TICKET = "problem descriptions (free text), reporter and technician names"
RISK = "risk levels, assessor names and notes (free text)"
QA = "QA/calibration results, findings (free text), performer names"
STOCK = "spare-part stock levels"
METRICS = "aggregated operational metrics"
ONE_HOSPITAL = "Numbers are computed by the data provider: one hospital per call."

TOOL_POLICIES: Dict[str, ToolPolicy] = {
    # ---- device (device:read) ----
    "search_devices": _h(DEVICE_READ, "list", DEVICE),
    "get_device": _h(DEVICE_READ, "resource", DEVICE),
    "get_device_profile": _h(DEVICE_READ, "resource", DEVICE),
    "get_devices_by_status": _h(DEVICE_READ, "list", DEVICE),
    "get_devices_by_risk": _h(DEVICE_READ, "list", DEVICE),
    "get_devices_by_category": _h(DEVICE_READ, "list", DEVICE),
    "get_devices_by_department": _h(DEVICE_READ, "list", DEVICE),
    "get_devices_by_location": _h(DEVICE_READ, "list", DEVICE),
    # ---- maintenance (maintenance:read) ----
    "get_maintenance_history": _h(MAINTENANCE_READ, "resource", MAINT),
    "get_last_maintenance": _h(MAINTENANCE_READ, "resource", MAINT),
    "get_next_maintenance": _h(MAINTENANCE_READ, "resource", "maintenance schedule dates"),
    "get_preventive_maintenance_status": _h(MAINTENANCE_READ, "resource", "maintenance schedule dates"),
    "get_corrective_maintenance_history": _h(MAINTENANCE_READ, "resource", MAINT),
    "get_maintenance_statistics": _h(MAINTENANCE_READ, "provider_aggregate", METRICS, "hospital_id", multi=False,
                                     limitation=ONE_HOSPITAL),
    # ---- tickets (ticket:read) ----
    "search_tickets": _h(TICKET_READ, "list", TICKET),
    "get_ticket": _h(TICKET_READ, "resource", TICKET),
    "get_device_tickets": _h(TICKET_READ, "resource", TICKET),
    "get_open_tickets": _h(TICKET_READ, "list", TICKET, "hospital_id"),
    "get_resolved_tickets": _h(TICKET_READ, "list", TICKET, "hospital_id"),
    "get_ticket_statistics": _h(TICKET_READ, "provider_aggregate", METRICS, multi=False, enforceable=False,
                                limitation="The DataProvider interface has no hospital filter for ticket statistics, "
                                           "so it would count every hospital's tickets. Denied until the backend "
                                           "provides a hospital-scoped version; use get_ticket_distribution."),
    # ---- risk (risk:read) ----
    "get_device_risk": _h(RISK_READ, "resource", RISK),
    "get_risk_history": _h(RISK_READ, "resource", RISK),
    "get_high_risk_devices": _h(RISK_READ, "list", DEVICE),
    "get_critical_risk_devices": _h(RISK_READ, "list", DEVICE),
    "get_risk_statistics": _h(RISK_READ, "provider_aggregate", METRICS, "hospital_id", multi=False,
                              limitation=ONE_HOSPITAL),
    # ---- quality assurance (qa:read) ----
    "get_device_qa_history": _h(QA_READ, "resource", QA),
    "get_calibration_history": _h(QA_READ, "resource", QA),
    "get_failed_qa_records": _h(QA_READ, "list", QA, "hospital_id"),
    "get_upcoming_calibrations": _h(QA_READ, "list", QA),
    "get_qa_statistics": _h(QA_READ, "provider_aggregate", METRICS, "hospital_id", multi=False, limitation=ONE_HOSPITAL),
    # ---- inventory (inventory:read) ----
    "get_part_inventory": _h(INVENTORY_READ, "list", STOCK, "hospital_id", multi=False),
    "get_low_stock_parts": _h(INVENTORY_READ, "list", STOCK, "hospital_id", multi=False),
    "get_part_usage": _h(INVENTORY_READ, "list", MAINT),
    "get_inventory_statistics": _h(INVENTORY_READ, "provider_aggregate", STOCK, "hospital_id", multi=False,
                                   limitation=ONE_HOSPITAL),
    # ---- analytics (analytics:read) - computed from scope-filtered records ----
    **{name: _h(ANALYTICS_READ, "computed_aggregate", METRICS, "hospital_id") for name in (
        "get_mttr", "get_repeated_failures", "get_top_problem_devices", "get_ticket_distribution",
        "get_device_status_distribution", "get_risk_distribution", "get_preventive_compliance",
        "get_period_comparison",
    )},
    # ---- reference content (organization level) ----
    **{name: ToolPolicy(KNOWLEDGE_READ, Scope.ORGANIZATION, "reference", exposure="none (curated generic guidance)")
       for name in ("list_knowledge_categories", "get_device_knowledge", "search_device_knowledge")},
    **{name: ToolPolicy(DOCUMENTS_READ, Scope.ORGANIZATION, "reference", exposure="manual and SOP text",
                        limitation="Indexed documents carry no organization/hospital metadata: every organization "
                                   "with documents:read sees the same index.")
       for name in ("search_documents", "list_documents")},
}
