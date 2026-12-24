"""
Cross-record consistency checks (Phase AI-8.1).

Some facts are stored in two places: the devices table caches the next
maintenance due date and the current risk level, and a schedule records when
maintenance was last performed. When the copies disagree the chatbot must say
so and give both values - never silently pick one.

Per device, using only the tool results of the current request:
  1. device record next_maintenance_due_date  vs  maintenance schedule next_due_date
  2. device record current_risk_level          vs  latest risk assessment
  3. schedule last_performed_date              vs  latest maintenance record of the same type
     (only when the maintenance history was fetched without filters)

A disagreement is a DATA_CONFLICT issue. A cached value with no record behind
it is a DATA_NOT_FOUND issue marked "unconfirmed". `cross_check_calls` lists
the lookups the agent should make (in code, not chosen by the model) so that
values shown in a device record can be confirmed.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai.models.agent import ToolErrorCode, ToolResult
from ai.models.chat import ResponseIssue

Executed = Tuple[str, Dict[str, Any], ToolResult]  # (tool name, arguments, result)

PROFILE_TOOLS = {"get_device", "get_device_profile"}
SCHEDULE_TOOLS = {"get_next_maintenance", "get_preventive_maintenance_status"}
RISK_TOOL = "get_device_risk"
HISTORY_TOOL = "get_maintenance_history"
MISSING = "not set"


def _item(result: ToolResult) -> Optional[Dict[str, Any]]:
    if result.success and result.data and result.data.get("found") and isinstance(result.data.get("item"), dict):
        return result.data["item"]
    return None


def _not_found(result: ToolResult) -> bool:
    return result.success and bool(result.data) and result.data.get("found") is False


def _device(args: Dict[str, Any], item: Optional[Dict[str, Any]]) -> Optional[str]:
    # arguments come from the model and may be malformed (dicts, lists...): only plain text ids are usable
    value = (item or {}).get("device_id") or args.get("device_id")
    return value if isinstance(value, str) else None


def _date(value: Any) -> Optional[str]:
    return str(value)[:10] if value else None


class _Device:
    def __init__(self) -> None:
        self.profile: Optional[Dict[str, Any]] = None
        self.profile_tool = ""
        self.schedules: List[Tuple[str, Dict[str, Any]]] = []
        self.schedule_not_found = False
        self.risk: Optional[Dict[str, Any]] = None
        self.risk_not_found = False
        self.history: Optional[List[Dict[str, Any]]] = None


def _collect(executed: Sequence[Executed]) -> Dict[str, _Device]:
    devices: Dict[str, _Device] = {}
    for tool, args, result in executed:
        item = _item(result)
        device_id = _device(args, item)
        if not device_id:
            continue
        d = devices.setdefault(device_id, _Device())
        if tool in PROFILE_TOOLS and item:
            d.profile, d.profile_tool = item, tool
        elif tool in SCHEDULE_TOOLS:
            if item and item.get("schedule_id") not in {s.get("schedule_id") for _, s in d.schedules}:
                d.schedules.append((tool, item))
            elif _not_found(result):
                d.schedule_not_found = True
        elif tool == RISK_TOOL:
            if item:
                d.risk = item
            elif _not_found(result):
                d.risk_not_found = True
        elif tool == HISTORY_TOOL and result.success and set(args) == {"device_id"}:
            d.history = list((result.data or {}).get("items") or [])
    return devices


def cross_check_calls(executed: Sequence[Executed]) -> List[Tuple[str, Dict[str, Any]]]:
    """Lookups needed to confirm the cached values shown in device records."""
    calls = []
    for device_id, d in _collect(executed).items():
        if not d.profile:
            continue
        if d.profile.get("next_maintenance_due_date") and not d.schedules and not d.schedule_not_found:
            calls.append(("get_next_maintenance", {"device_id": device_id}))
        if d.profile.get("current_risk_level") and d.risk is None and not d.risk_not_found:
            calls.append((RISK_TOOL, {"device_id": device_id}))
    return calls


def _conflict(device_id: str, label: str, field: str, what: str, values: List[Tuple[str, str]]) -> ResponseIssue:
    said = ", ".join(f"{source} says {value}" for source, value in values)
    return ResponseIssue(
        code=ToolErrorCode.DATA_CONFLICT, device_id=device_id,
        message=f"Records disagree about the {what} of {label}: {said}.",
        details={"field": field, "values": [{"source": s, "value": v} for s, v in values]},
    )


def _unconfirmed(device_id: str, label: str, field: str, what: str, value: str, source: str, missing: str) -> ResponseIssue:
    return ResponseIssue(
        code=ToolErrorCode.DATA_NOT_FOUND, device_id=device_id,
        message=f"The {source} of {label} shows {what} {value}, but no {missing} was found to confirm it.",
        details={"field": field, "unconfirmed_value": value, "source": source, "status": "unconfirmed"},
    )


def find_issues(executed: Sequence[Executed]) -> List[ResponseIssue]:
    issues: List[ResponseIssue] = []
    for device_id, d in _collect(executed).items():
        label = (d.profile or {}).get("device_code") or device_id

        # 1. next maintenance due date
        if d.profile is not None and (d.schedules or d.schedule_not_found):
            cached = _date(d.profile.get("next_maintenance_due_date"))
            scheduled = sorted({_date(s.get("next_due_date")) for _, s in d.schedules if s.get("next_due_date")})
            if d.schedules and cached not in scheduled:
                issues.append(_conflict(
                    device_id, label, "next_maintenance_due_date", "next maintenance due date",
                    [("the device record", cached or MISSING)]
                    + [("the maintenance schedule", value) for value in scheduled or [MISSING]]))
            elif not d.schedules and cached:
                issues.append(_unconfirmed(device_id, label, "next_maintenance_due_date", "next maintenance due",
                                           cached, "device record", "maintenance schedule"))

        # 2. current risk level
        if d.profile is not None and (d.risk is not None or d.risk_not_found):
            cached = d.profile.get("current_risk_level")
            if d.risk is not None and cached != d.risk.get("risk_level"):
                issues.append(_conflict(
                    device_id, label, "current_risk_level", "current risk level",
                    [("the device record", cached or MISSING), ("the latest risk assessment", d.risk.get("risk_level") or MISSING)]))
            elif d.risk is None and cached:
                issues.append(_unconfirmed(device_id, label, "current_risk_level", "current risk level",
                                           cached, "device record", "risk assessment"))

        # 3. last performed date
        if d.history is not None:
            for _, schedule in d.schedules:
                recorded = _date(schedule.get("last_performed_date"))
                kind = schedule.get("maintenance_type")
                done = sorted(_date(h.get("performed_at")) for h in d.history if h.get("maintenance_type") == kind)
                if recorded and done and done[-1] != recorded:
                    issues.append(_conflict(
                        device_id, label, "last_performed_date", f"last {kind} maintenance date",
                        [("the maintenance schedule", recorded), ("the maintenance history", done[-1])]))
                elif recorded and not done:
                    issues.append(_unconfirmed(device_id, label, "last_performed_date", f"last {kind} maintenance on",
                                               recorded, "maintenance schedule", f"{kind} maintenance record"))
    return issues
