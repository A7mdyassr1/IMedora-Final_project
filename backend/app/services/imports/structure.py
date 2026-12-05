"""Structure import: departments and locations of hospitals (Master Prompt §36, priority 3).

One row = a department, a location (building / floor / room), or both, in one hospital.

- Administrators (any hospital of the organization) and biomedical engineers (their own hospital only:
  ImportContext.hospital() answers another hospital's code exactly like an unknown one, so such a row
  is an error and blocks confirmation) - the approved B12 import permission. This grants nothing on the
  structure API itself, which stays administrator-only. Hospitals themselves are not imported.
- Nothing new is added to an inactive hospital (Decision 6).
- A department name is unique per hospital; an existing one is reused (unchanged).
- Locations have no unique key in the database, so the import matches them itself: same building,
  floor and room (ignoring letter case and surrounding spaces; an empty part matches an empty part).
  An existing match is reused; the file never creates the same location twice.
"""
import uuid
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select

from app.core.roles import Role
from app.models.department import Department
from app.models.location import Location
from app.services.imports import fields as F
from app.services.imports.base import CREATE, Cells, Column, ImportContext, Importer, RowPlan, match_name

LocationKey = Tuple[uuid.UUID, Optional[str], Optional[str], Optional[str]]


def location_key(hospital_id: uuid.UUID, building, floor, room) -> LocationKey:
    return (hospital_id, *[(p or "").strip().lower() or None for p in (building, floor, room)])


def location_label(building, floor, room) -> str:
    return " - ".join(p for p in (building, floor, room) if p)


def locations_by_key(ctx: ImportContext, hospital_ids) -> Dict[LocationKey, List[Location]]:
    found: Dict[LocationKey, List[Location]] = defaultdict(list)
    if hospital_ids:
        for loc in ctx.db.scalars(select(Location).where(Location.hospital_id.in_(list(hospital_ids)))):
            found[location_key(loc.hospital_id, loc.building, loc.floor, loc.room)].append(loc)
    return found


def departments_by_name(ctx: ImportContext, hospital_ids) -> Dict[Tuple[uuid.UUID, str], List[Department]]:
    found: Dict[Tuple[uuid.UUID, str], List[Department]] = defaultdict(list)
    if hospital_ids:
        for d in ctx.db.scalars(select(Department).where(Department.hospital_id.in_(list(hospital_ids)))):
            found[(d.hospital_id, d.name.lower())].append(d)
    return found


class StructureImporter(Importer):
    kind = "structure"
    title = "Departments and locations"
    roles = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})
    columns = (
        Column("hospital_code", "Hospital Code", "Code of the hospital. Engineers may leave it empty (their own "
               "hospital); administrators too when the organization has a single hospital.", "H1"),
        Column("department", "Department", "Department name (unique per hospital).", "ICU"),
        Column("building", "Building", "Location: building.", "Main"),
        Column("floor", "Floor", "Location: floor.", "2"),
        Column("room", "Room", "Location: room.", "204"),
    )

    def plan(self, ctx: ImportContext, rows: List[Dict[str, Any]]) -> List[RowPlan]:
        parsed = []
        for raw in rows:
            plan = RowPlan(raw["row"])
            cells = Cells(raw, plan)
            hospital = ctx.hospital(cells)
            parsed.append((plan, hospital, cells.get("department", lambda v: F.text(v, 255)),
                           cells.get("building", lambda v: F.text(v, 100)), cells.get("floor", lambda v: F.text(v, 50)),
                           cells.get("room", lambda v: F.text(v, 50))))
        hospital_ids = {h.id for _, h, *_ in parsed if h is not None}
        departments = departments_by_name(ctx, hospital_ids)
        locations = locations_by_key(ctx, hospital_ids)
        new_departments: Dict[Tuple[uuid.UUID, str], int] = {}
        new_locations: Dict[LocationKey, int] = {}

        plans = []
        for plan, hospital, department, building, floor, room in parsed:
            plans.append(plan)
            has_location = any((building, floor, room))
            plan.key = " · ".join(x for x in (department, location_label(building, floor, room)) if x) or None
            if not plan.errors and not department and not has_location:
                plan.error("row", "The row has no department and no location.")
            if plan.errors or hospital is None:
                plan.finish()
                continue
            if department:
                found, ambiguous = match_name(departments.get((hospital.id, department.lower()), []), department)
                if ambiguous:
                    plan.error("department", "Two departments differ from this name only in letter case.")
                elif found is None and (hospital.id, department.lower()) not in new_departments:
                    new_departments[(hospital.id, department.lower())] = plan.row
                    plan.ops.append({"op": "create_department", "hospital_id": str(hospital.id), "name": department})
                    plan.change("department", None, department)
            if has_location:
                key = location_key(hospital.id, building, floor, room)
                if not locations.get(key) and key not in new_locations:
                    new_locations[key] = plan.row
                    plan.ops.append({"op": "create_location", "hospital_id": str(hospital.id),
                                     "building": building, "floor": floor, "room": room})
                    plan.change("location", None, location_label(building, floor, room))
            if plan.ops and not hospital.is_active:  # Decision 6
                plan.error("hospital_code", "Hospital is inactive; departments and locations cannot be added to it.")
            plan.finish()
            if plan.ops:
                plan.action = CREATE
        return plans

    def execute(self, ctx: ImportContext, plans: List[RowPlan]) -> None:
        for plan in plans:
            for op in plan.ops:
                hospital_id = uuid.UUID(op["hospital_id"])
                if op["op"] == "create_department":
                    obj = Department(hospital_id=hospital_id, name=op["name"])
                else:
                    obj = Location(hospital_id=hospital_id, building=op["building"], floor=op["floor"], room=op["room"])
                ctx.db.add(obj)
                ctx.db.flush()
                ctx.audit.inserted(ctx.actor.id, obj, organization_id=ctx.org_id)
