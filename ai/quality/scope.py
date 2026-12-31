"""
QVL v1 scope and provenance check: is every piece of hospital data behind a reply inside the trusted scope?

Defense in depth over AI-9 (ToolSession + ScopedDataProvider already filter records): this check re-reads the RAW
results of this request's tool calls - what the model was shown - against the verified (Ed25519-signed) context.
It calls nothing, widens nothing, and never takes authorization from record contents, documents or model text:
the only sources of truth are the signed context and the tool's AI-9 policy.

Evidence classes (from the tool's policy in ai/security/tool_policies.py, never from the data):
  hospital data  every tool whose policy is not "reference": device, maintenance, ticket, risk, QA, inventory and
                 analytics results. Their call scope must be valid and inside the signed context, and every record
                 they return must name its hospital, inside that scope.
  reference      general device knowledge and indexed documents (policy access "reference", organization level):
                 not hospital data. They must carry no hospital-tagged data and a scope of the caller's organization.
  unknown        a tool with no policy: not classifiable -> fail closed.

Provenance rules for hospital data (any failure -> BLOCK):
  - the call scope (ToolResult.scope, set by the registry from the authorization decision) must be a mapping with
    the context's organization_id and a non-empty list of hospital ids, all authorized by the signed context;
  - a single-hospital tool (no multi_hospital in its policy) must have exactly one hospital;
  - every returned record ("item" / "items") must carry a non-empty hospital_id inside the call scope. A hospital is
    NEVER inferred from the call scope (unlike the grounder's evidence index, ai/grounding/evidence.py, which may do
    so to match claims): a record without its own hospital is unverifiable here;
  - organization_id on a record, when present, must be the context's organization. When absent, the organization is
    established by the hospital: the signed context only authorizes hospitals of its own organization;
  - any other hospital_id / organization_id value anywhere in the result (filters, nested objects) must be in scope.

The result is codes and counts only. A violation writes one security audit event (ai/security/audit.py) with the
rule ids and counts - never record values, ids of records, reply text or evidence.
"""
from dataclasses import dataclass, field
from typing import Any, FrozenSet, List, Mapping, Optional, Sequence, Set

from ai.models.agent import ToolResult
from ai.security.audit import log_security_event
from ai.security.permissions import Scope
from ai.security.tool_policies import TOOL_POLICIES

SCP_ORGANIZATION = "QVL-SCP-001"
SCP_HOSPITAL = "QVL-SCP-002"
SCP_PROVENANCE = "QVL-SCP-003"
SCP_UNCLASSIFIED = "QVL-SCP-004"
SCP_CHECK_FAILED = "QVL-SCP-005"

HOSPITAL_DATA = "hospital_data"
REFERENCE = "reference"

_HOSPITAL_LEVELS = frozenset({Scope.HOSPITAL.value, Scope.MULTI_HOSPITAL.value})
_MAX_DEPTH = 12  # results are JSON dumps of flat models; deeper nesting is not expected -> fail closed


@dataclass
class ScopeReport:
    rule_ids: Set[str] = field(default_factory=set)
    hospital_results: int = 0    # successful hospital-data tool results checked
    reference_results: int = 0   # successful general-knowledge / document results
    records_checked: int = 0     # hospital records whose provenance was verified or rejected
    violations: int = 0

    @property
    def ok(self) -> bool:
        return not self.rule_ids


def evidence_class(tool: str) -> Optional[str]:
    """hospital_data, reference, or None (no AI-9 policy: unknown)."""
    policy = TOOL_POLICIES.get(tool)
    if policy is None:
        return None
    return REFERENCE if policy.access == "reference" else HOSPITAL_DATA


def check_scope(results: Sequence[ToolResult], trusted: Any, *, correlation_id: Optional[str] = None) -> ScopeReport:
    """Check every successful result with data. Never raises: an internal failure is QVL-SCP-005 (BLOCK)."""
    report = ScopeReport()
    with_data = [r for r in results if getattr(r, "success", False) and getattr(r, "data", None) is not None]
    if not with_data:
        return report
    try:
        context = getattr(trusted, "context", None)
        organization = getattr(context, "organization_id", None)
        authorized = context.authorized_hospital_ids if context is not None else None
        if not isinstance(organization, str) or not organization or not isinstance(authorized, frozenset):
            report.rule_ids.add(SCP_CHECK_FAILED)
            report.violations += 1
        else:
            for result in with_data:
                _check_result(report, result, organization, authorized)
    except Exception:  # noqa: BLE001 - fail closed; the exception text may hold data, so it is not logged
        report.rule_ids.add(SCP_CHECK_FAILED)
        report.violations += 1
    if report.rule_ids:
        log_security_event(
            "qvl_scope_violation", outcome="block", code=",".join(sorted(report.rule_ids)),
            correlation_id=correlation_id or getattr(trusted, "correlation_id", None),
            user_id=getattr(getattr(trusted, "context", None), "user_id", None),
            organization_id=getattr(getattr(trusted, "context", None), "organization_id", None),
            detail=f"results={report.hospital_results + report.reference_results} records={report.records_checked} "
                   f"violations={report.violations}")
    return report


def _check_result(report: ScopeReport, result: ToolResult, organization: str, authorized: FrozenSet[str]) -> None:
    tool = result.tool_name
    kind = evidence_class(tool)
    if kind is None:
        _violation(report, SCP_UNCLASSIFIED)
        return
    scope = result.scope
    if not isinstance(scope, Mapping):
        _violation(report, SCP_PROVENANCE)
        return
    scope_org = scope.get("organization_id")
    if not isinstance(scope_org, str) or not scope_org:
        _violation(report, SCP_PROVENANCE)
        return
    if scope_org != organization:
        _violation(report, SCP_ORGANIZATION)
        return
    hospitals = scope.get("hospital_ids")
    if not isinstance(hospitals, list) or not all(isinstance(h, str) and h for h in hospitals):
        _violation(report, SCP_PROVENANCE)
        return
    data = result.data

    if kind == REFERENCE:
        report.reference_results += 1
        if hospitals or scope.get("level") != Scope.ORGANIZATION.value:
            _violation(report, SCP_PROVENANCE)  # reference material bound to hospitals is not reference material
            return
        _walk(report, data, frozenset(), organization, 0)  # any hospital-tagged value here is out of scope
        return

    report.hospital_results += 1
    policy = TOOL_POLICIES[tool]
    if scope.get("level") not in _HOSPITAL_LEVELS or not hospitals:
        _violation(report, SCP_PROVENANCE)
        return
    in_call = frozenset(hospitals)
    if not in_call <= authorized:
        _violation(report, SCP_HOSPITAL)
        return
    if not policy.multi_hospital and len(in_call) != 1:
        _violation(report, SCP_HOSPITAL)
        return
    if not isinstance(data, Mapping):
        _violation(report, SCP_PROVENANCE)
        return
    records: List[Any] = []
    if "item" in data and data["item"] is not None:
        records.append(data["item"])
    if "items" in data:
        items = data["items"]
        if not isinstance(items, list):
            _violation(report, SCP_PROVENANCE)
            return
        records += items
    for record in records:
        report.records_checked += 1
        _record(report, record)
    _walk(report, data, in_call, organization, 0)


def _record(report: ScopeReport, record: Any) -> None:
    """One hospital record must state its own hospital (never inferred). Its values are checked by _walk."""
    if not isinstance(record, Mapping):
        _violation(report, SCP_PROVENANCE)
        return
    hospital = record.get("hospital_id")
    if hospital is None or hospital == "":
        _violation(report, SCP_PROVENANCE)


def _walk(report: ScopeReport, value: Any, hospitals: FrozenSet[str], organization: str, depth: int) -> None:
    """Every tenant-looking value anywhere in the result must be in scope (None = not stated, e.g. an unset filter)."""
    if depth > _MAX_DEPTH:
        _violation(report, SCP_PROVENANCE)
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if key == "hospital_id" and item is not None:
                if not isinstance(item, str) or not item:
                    _violation(report, SCP_PROVENANCE)
                elif item not in hospitals:
                    _violation(report, SCP_HOSPITAL)
            elif key == "organization_id" and item is not None:
                if not isinstance(item, str) or not item:
                    _violation(report, SCP_PROVENANCE)
                elif item != organization:
                    _violation(report, SCP_ORGANIZATION)
            else:
                _walk(report, item, hospitals, organization, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk(report, item, hospitals, organization, depth + 1)


def _violation(report: ScopeReport, rule_id: str) -> None:
    report.rule_ids.add(rule_id)
    report.violations += 1
