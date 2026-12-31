"""
Inventory tools.

Per the brief: the AI must never claim a part is in stock unless the
provider confirms it. So `get_part_inventory` returns an explicit
`in_stock` flag computed from the provider's rows - an empty result
means "no inventory record", which is reported as exactly that, never
as "out of stock" or "in stock". A part name that matched nothing is also
tried in the singular ("batteries" -> "battery"), and an empty answer lists
the parts that ARE recorded, so it cannot be read as "stock is 0".
"""
from typing import Optional

from ai.services.data.base import DataProvider
from ai.tools.base import many, stats, tool, to_date
from ai.tools.device_tools.device_tools import singular


def _out_of_stock(rows) -> dict:
    """Counted here: a small model leaves rows out when it picks them from a long list."""
    empty = [f"{r.part_name} ({r.part_number})" if r.part_number else r.part_name for r in rows if r.quantity_on_hand == 0]
    return {"count": len(empty), "parts": empty}


@tool("inventory")
def get_part_inventory(provider: DataProvider, hospital_id: str, part_name: Optional[str] = None) -> dict:
    """Current stock (quantity on hand) of the spare parts at a hospital. For the stock of one part give part_name in English, e.g. battery."""
    rows, used = provider.get_part_inventory(hospital_id, part_name), part_name
    if not rows and part_name and singular(part_name):
        rows, used = provider.get_part_inventory(hospital_id, singular(part_name)), singular(part_name)
    result = many(rows, "inventory records")
    if rows:
        result["in_stock"] = any(r.quantity_on_hand > 0 for r in rows)
        if not part_name:  # beside one part's stock it only led to a second, needless claim
            result["out_of_stock"] = _out_of_stock(rows)
        if used != part_name:
            result["filters_applied"] = {"part_name": used}
    elif part_name:  # nothing is known about this part: neither "in stock" nor "out of stock"
        recorded = provider.get_part_inventory(hospital_id, None)
        result["parts_recorded"] = [r.part_name for r in recorded][:20]
    else:
        result["in_stock"] = False
    return result


@tool("inventory")
def get_low_stock_parts(provider: DataProvider, hospital_id: str) -> dict:
    """Only the parts at or below their reorder threshold. Not for the stock of a given part: use get_part_inventory."""
    rows = provider.get_low_stock_parts(hospital_id)
    result = many(rows, "low-stock parts")
    if rows:
        result["out_of_stock"] = _out_of_stock(rows)
    if not result["items"]:  # none is low: say what there is, so it cannot be read as "nothing is recorded"
        result["stock_of_recorded_parts"] = [
            {"part_id": r.part_id, "part_name": r.part_name, "part_number": r.part_number, "hospital_id": r.hospital_id,
             "quantity_on_hand": r.quantity_on_hand, "reorder_threshold": r.reorder_threshold}
            for r in provider.get_part_inventory(hospital_id, None)[:20]]
    return result


@tool("inventory")
def get_part_usage(provider: DataProvider, part_id: str, date_from: Optional[str] = None) -> dict:
    """Maintenance events that consumed a given part."""
    return many(provider.get_part_usage(part_id, to_date(date_from)), "usage records for this part")


@tool("inventory")
def get_inventory_statistics(provider: DataProvider, hospital_id: str) -> dict:
    """Inventory summary of a hospital: parts tracked, low-stock count, total units on hand."""
    return stats(provider.get_inventory_statistics(hospital_id), hospital_id=hospital_id)


TOOLS = [get_part_inventory, get_low_stock_parts, get_part_usage, get_inventory_statistics]
