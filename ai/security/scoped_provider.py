"""
Scope-enforcing data access (Phase AI-9).

Every tool call gets a ScopedDataProvider limited to the hospitals the
authorization engine resolved for THAT call. It wraps the real DataProvider and:

- returns only records whose hospital_id is in scope (lists filtered, single records
  outside scope become "not found" - the same answer as a record that doesn't exist,
  so other tenants' ids can't be probed);
- withholds records with NO hospital_id (cannot be attributed to a tenant -> fail closed)
  and records whose organization_id differs from the context's organization;
- for methods with a hospital_id parameter: refuses a hospital outside scope, and for
  provider-computed statistics fills in the single in-scope hospital, or refuses
  (they cannot be filtered afterwards);
- refuses provider statistics that have no hospital parameter at all;
- exposes ONLY the DataProvider interface (no private helpers of the wrapped provider).

This is defense in depth on the AI side. It can only be as good as the tenant
metadata the data source attaches to each record; the authoritative isolation
must come from the backend and the database (see the AI-9 report).
"""
import inspect
from typing import Any, Iterable, List, Optional, get_origin, get_type_hints

from ai.security.audit import log_security_event
from ai.security.errors import AuthErrorCode
from ai.services.data.base import DataProvider

INTERFACE = frozenset(DataProvider.__abstractmethods__)
_SIGNATURES = {name: inspect.signature(getattr(DataProvider, name)) for name in INTERFACE}


def _kind(name: str) -> str:
    hint = get_type_hints(getattr(DataProvider, name)).get("return")
    if hint is dict or get_origin(hint) is dict:
        return "aggregate"
    if get_origin(hint) in (list, List):
        return "list"
    return "single"


_KINDS = {name: _kind(name) for name in INTERFACE}


class ScopeViolation(PermissionError):
    """Raised inside a tool when its data request cannot be limited to the authorized hospitals."""


class ScopedDataProvider:
    def __init__(self, inner: DataProvider, hospital_ids: Iterable[str], organization_id: str,
                 correlation_id: Optional[str] = None, tool: Optional[str] = None):
        self._inner = inner
        self._hospitals = frozenset(hospital_ids)
        self._organization_id = organization_id
        self._cid, self._tool = correlation_id, tool

    def __getattr__(self, name: str) -> Any:
        if name not in INTERFACE:
            raise AttributeError(f"{name} is not part of the DataProvider interface")
        method = getattr(self._inner, name)
        signature, kind = _SIGNATURES[name], _KINDS[name]

        def scoped(*args: Any, **kwargs: Any) -> Any:
            bound = signature.bind(None, *args, **kwargs)  # bind against the INTERFACE signature
            if "hospital_id" in signature.parameters:
                requested = bound.arguments.get("hospital_id")
                if requested is not None and requested not in self._hospitals:
                    self._log(AuthErrorCode.HOSPITAL_SCOPE_DENIED, f"{name}: hospital outside scope")
                    return self._empty(kind, name)
                if requested is None and kind == "aggregate":
                    if len(self._hospitals) != 1:
                        raise ScopeViolation("statistics need exactly one selected hospital")
                    bound.arguments["hospital_id"] = next(iter(self._hospitals))
            elif kind == "aggregate":
                raise ScopeViolation("these statistics cannot be limited to a hospital")
            result = method(*bound.args[1:], **bound.kwargs)
            return self._filter(result, name)

        return scoped

    # ---- helpers ----
    def _empty(self, kind: str, name: str) -> Any:
        if kind == "list":
            return []
        if kind == "aggregate":
            raise ScopeViolation(f"{name}: hospital outside scope")
        return None

    def _in_scope(self, record: Any) -> bool:
        hospital = getattr(record, "hospital_id", None)
        organization = getattr(record, "organization_id", None)
        if hospital is None:
            self._log(AuthErrorCode.HOSPITAL_SCOPE_DENIED, "record without tenant metadata withheld", outcome="deny")
            return False
        if organization is not None and organization != self._organization_id:
            self._log(AuthErrorCode.ORGANIZATION_SCOPE_MISMATCH, "record from another organization withheld",
                      outcome="deny")
            return False
        return hospital in self._hospitals

    def _filter(self, result: Any, name: str) -> Any:
        if isinstance(result, list):
            kept = [r for r in result if self._in_scope(r)]
            if len(kept) != len(result):
                self._log(AuthErrorCode.HOSPITAL_SCOPE_DENIED, f"{name}: {len(result) - len(kept)} record(s) outside scope",
                          outcome="filtered")
            return kept
        if isinstance(result, dict) or result is None:
            return result  # aggregates only reach here already limited to one in-scope hospital
        if self._in_scope(result):
            return result
        self._log(AuthErrorCode.HOSPITAL_SCOPE_DENIED, f"{name}: record outside scope (reported as not found)",
                  outcome="filtered")
        return None

    def _log(self, code: AuthErrorCode, detail: str, outcome: str = "deny") -> None:
        log_security_event("scope_enforcement", outcome=outcome, code=code.value, correlation_id=self._cid,
                           organization_id=self._organization_id, tool=self._tool, hospital_ids=self._hospitals,
                           detail=detail)


class ReferenceOnlyProvider:
    """Given to organization-level reference tools (knowledge, documents): any hospital data access is refused."""

    def __getattr__(self, name: str) -> Any:
        raise ScopeViolation("reference tools have no access to hospital data")
