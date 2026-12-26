"""
Tool argument validation (Phase AI-8.1).

ToolRegistry.call runs every call through `validate_arguments` BEFORE the
tool executes, whoever the caller is (an agent's LLM plan, a test, a
script). Arguments come from a language model, so they are treated as
untrusted input:

- only the tool's own parameter names are accepted, required ones must be
  present and not null;
- values must be single JSON scalars of the expected type (numbers given
  as text are converted, anything else is rejected);
- ids must look like ids, text is length-limited, dates must be ISO dates;
- numeric limits have a minimum and a maximum (no negative or huge limits);
- "all" / "any" / "الكل" in an optional text filter means "no filter" and is dropped; the required filter of a device
  list keeps it, and that tool then lists every device (search_documents has its own, older rule for this);
- enum-like filters must be one of the values the database can hold, so a
  typo is reported as INVALID_INPUT instead of looking like "no results".

Validation decides only whether a call is well-formed. It is NOT
authorization: it does not decide which hospital's data a caller may see.
"""
import inspect
import math
import re
from datetime import date
from typing import Any, Dict, Mapping, Optional, Union, get_args, get_origin

from ai.models.device import DeviceStatus, RiskLevel
from ai.models.maintenance import MaintenanceType
from ai.models.ticket import TicketPriority, TicketStatus
from ai.tools.base import ToolInputError, is_placeholder

ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
MAX_TEXT_LENGTH = 200

# name -> (minimum, maximum), applied to every tool that has a parameter with that name
NUMERIC_RANGES: Dict[str, tuple] = {
    "limit": (1, 100),
    "top_k": (1, 20),
    "within_days": (1, 3650),
    "due_soon_days": (1, 3650),
    "min_tickets": (1, 1000),
    "min_score": (0.0, 1.0),
}

DATE_PARAMETERS = {"date_from", "date_to", "as_of", "baseline_from", "baseline_to", "current_from", "current_to"}

# (tool, parameter) -> allowed values; same parameter name can mean different things in different tools
ALLOWED_VALUES: Dict[tuple, tuple] = {
    ("get_devices_by_status", "status"): get_args(DeviceStatus),
    ("get_devices_by_risk", "risk_level"): get_args(RiskLevel),
    ("get_ticket_statistics", "status"): get_args(TicketStatus),
    ("get_ticket_statistics", "priority"): get_args(TicketPriority),
    ("get_maintenance_history", "maintenance_type"): get_args(MaintenanceType),
}


def _base_type(annotation: Any) -> Any:
    """Optional[X] -> X; anything else unchanged."""
    if get_origin(annotation) is Union:
        args = [a for a in get_args(annotation) if a is not type(None)]
        return args[0] if len(args) == 1 else None
    return annotation


def _short(names) -> str:
    shown = [str(n)[:40] for n in list(names)[:5]]
    return ", ".join(shown) + (", ..." if len(names) > 5 else "")


def _check_value(tool: str, name: str, expected: Any, value: Any) -> Any:
    if isinstance(value, (dict, list, tuple, set)):
        raise ToolInputError(f"{name} must be a single value, not a {type(value).__name__}")

    if expected is int:
        if isinstance(value, bool):
            raise ToolInputError(f"{name} must be a whole number")
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        elif isinstance(value, str) and re.fullmatch(r"[+-]?\d{1,9}", value.strip()):
            value = int(value.strip())
        elif not isinstance(value, int):
            raise ToolInputError(f"{name} must be a whole number")
    elif expected is float:
        if isinstance(value, bool):
            raise ToolInputError(f"{name} must be a number")
        try:
            value = float(value.strip() if isinstance(value, str) else value)
        except (TypeError, ValueError):
            raise ToolInputError(f"{name} must be a number") from None
        if math.isnan(value) or math.isinf(value):
            raise ToolInputError(f"{name} must be a finite number")
    elif expected is str:
        if not isinstance(value, str):
            raise ToolInputError(f"{name} must be text")
        value = value.strip()
        if len(value) > MAX_TEXT_LENGTH:
            raise ToolInputError(f"{name} is too long (max {MAX_TEXT_LENGTH} characters)")
        if name.endswith("_id") and not ID_PATTERN.fullmatch(value):
            raise ToolInputError(f"{name} is not a valid id")
        if name in DATE_PARAMETERS:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ToolInputError(f"{name} must be a date in YYYY-MM-DD format") from None
        allowed = ALLOWED_VALUES.get((tool, name))
        if allowed:
            if value.lower() not in allowed:
                raise ToolInputError(f"{name} must be one of: {', '.join(allowed)}")
            value = value.lower()
    elif not isinstance(value, (str, int, float, bool)):
        raise ToolInputError(f"{name} has an unsupported value type")

    if name in NUMERIC_RANGES and isinstance(value, (int, float)):
        low, high = NUMERIC_RANGES[name]
        if not low <= value <= high:
            raise ToolInputError(f"{name} must be between {low} and {high}")
    return value


def validate_arguments(tool: str, signature: Mapping[str, inspect.Parameter], arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Return cleaned arguments, or raise ToolInputError describing every problem found."""
    problems = []
    unknown = sorted(set(arguments) - set(signature), key=str)
    missing = [n for n, p in signature.items() if p.default is inspect.Parameter.empty and arguments.get(n) is None]
    if unknown:
        problems.append(f"unknown argument(s) {_short(unknown)}")
    if missing:
        problems.append(f"missing required argument(s) {_short(missing)}")

    clean: Dict[str, Any] = {}
    for name, value in arguments.items():
        if name in unknown or name in missing:
            continue
        if is_placeholder(value) and tool != "search_documents" and not name.endswith("_id") \
                and name not in DATE_PARAMETERS:
            if signature[name].default is not inspect.Parameter.empty:
                continue
            if tool.startswith("get_devices_by_"):
                clean[name] = "all"
                continue
        if value is None:  # optional parameter left empty -> use the tool's own default
            continue
        try:
            clean[name] = _check_value(tool, name, _base_type(signature[name].annotation), value)
        except ToolInputError as exc:
            problems.append(str(exc))

    if problems:
        raise ToolInputError(f"{'; '.join(problems)}. Parameters: {', '.join(signature) or 'none'}.")
    return clean


def signature_of(raw_function: Any) -> Optional[Dict[str, inspect.Parameter]]:
    return {n: p for n, p in inspect.signature(raw_function).parameters.items() if n != "provider"}
