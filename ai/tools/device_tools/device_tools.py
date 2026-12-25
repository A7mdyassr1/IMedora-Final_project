"""Device tools: look devices up, or list them all or by status/risk/category/department/location.

An empty filtered list never means "there are no devices": the result says which filter was used (result_scope,
ai/tools/base.py) and, read in the same call, how many devices there are without it."""
from typing import Any, Dict, List, Optional

from ai.models.device import DeviceContext
from ai.services.data.base import DataProvider
from ai.tools.base import is_placeholder, many, single, tool

ARCHIVED_NOTE = "Archived (decommissioned) devices are not included in this list."


def singular(text: str) -> Optional[str]:
    """"batteries" -> "battery", "Ventilators" -> "Ventilator"; None when the text has no plural ending."""
    word = text.strip()
    if len(word) > 4 and word.lower().endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.lower().endswith("s") and not word.lower().endswith("ss"):
        return word[:-1]
    return None


def _all_devices(provider: DataProvider) -> Dict[str, Any]:
    return {**many(provider.list_devices(), "devices"), "note": ARCHIVED_NOTE}


def _with_total(provider: DataProvider, data: Dict[str, Any], devices: Optional[List[DeviceContext]] = None) -> Dict[str, Any]:
    """An empty filtered list also says how many devices there are without the filter."""
    if not data["items"]:
        devices = provider.list_devices() if devices is None else devices
        data["devices_without_this_filter"] = len(devices)
    return data


@tool("device")
def search_devices(provider: DataProvider, query: Optional[str] = None, limit: int = 20) -> dict:
    """List ALL devices (call it without a query), or search devices by code, name, or category text."""
    if query is None or is_placeholder(query):
        return _all_devices(provider)
    return _with_total(provider, many(provider.search_devices(query, limit), "devices"))


@tool("device")
def get_device(provider: DataProvider, device_id: str) -> dict:
    """Get one device by its id."""
    return single(provider.get_device(device_id), "device")


@tool("device")
def get_device_profile(provider: DataProvider, device_id: str) -> dict:
    """Get the full profile of one device (manufacturer, model, location, risk, dates)."""
    return single(provider.get_device_profile(device_id), "device profile")


@tool("device")
def get_devices_by_status(provider: DataProvider, status: str) -> dict:
    """List devices with a given status: active, under_maintenance, out_of_service, decommissioned."""
    if is_placeholder(status):
        return _all_devices(provider)
    data = many(provider.get_devices_by_status(status), f"devices with status '{status}'")
    if status == "decommissioned":  # these are the archived ones: the list cannot show that there are none
        data.update(result_scope="incomplete", note=ARCHIVED_NOTE)
    return _with_total(provider, data)


@tool("device")
def get_devices_by_risk(provider: DataProvider, risk_level: str) -> dict:
    """List devices whose CURRENT risk level is low, medium, high, or critical."""
    if is_placeholder(risk_level):
        return _all_devices(provider)
    return _with_total(provider, many(provider.get_devices_by_risk(risk_level),
                                      f"devices with current risk '{risk_level}'"))


@tool("device")
def get_devices_by_category(provider: DataProvider, category: str) -> dict:
    """List devices of a category, e.g. Ventilator or CT Scanner."""
    if is_placeholder(category):
        return _all_devices(provider)
    devices, used = provider.get_devices_by_category(category), category
    if not devices and singular(category):
        devices, used = provider.get_devices_by_category(singular(category)), singular(category)
    data = many(devices, f"devices in category '{category}'")
    if devices:
        data["filters_applied"] = {"category": used}
    return _with_total(provider, data)


@tool("device")
def get_devices_by_department(provider: DataProvider, department: str) -> dict:
    """List devices in a department, e.g. ICU or Radiology."""
    if is_placeholder(department):
        return _all_devices(provider)
    data = many(provider.get_devices_by_department(department), f"devices in department '{department}'")
    if data["items"]:
        return data
    everything = provider.list_devices()
    names = sorted({d.department_name for d in everything if d.department_name})
    wanted = department.strip().casefold()
    close = [n for n in names if wanted and wanted in n.casefold()]
    if len(close) == 1:  # "ICU" when the only such department is "Demo ICU"
        found = many([d for d in everything if d.department_name == close[0]], "devices")
        return {**found, "filters_applied": {"department": close[0]},
                "note": f"'{department}' is the department '{close[0]}'."}
    data["departments_with_devices"] = names[:20]
    return _with_total(provider, data, everything)


@tool("device")
def get_devices_by_location(provider: DataProvider, location: str) -> dict:
    """List devices whose location contains the given text (building, floor, or room)."""
    if is_placeholder(location):
        return _all_devices(provider)
    return _with_total(provider, many(provider.get_devices_by_location(location), f"devices at location '{location}'"))


TOOLS = [
    search_devices, get_device, get_device_profile, get_devices_by_status,
    get_devices_by_risk, get_devices_by_category, get_devices_by_department, get_devices_by_location,
]
