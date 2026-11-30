"""Device import (Master Prompt §36, priority 1).

One row = one device, identified by its hospital and Device Code (unique per hospital).

Approved B12 rules:
- A device code that already exists in that hospital UPDATES the device; otherwise a device is created.
- Updated fields are an explicit allowlist, the fields of DeviceUpdate: department, location, model,
  name, serial number, QR identifier, status, criticality, installation date, warranty expiry.
  The hospital and the device code are the key and never change; archiving is not done by import.
- Empty cells are ignored: they never clear an existing value (and use the defaults for a new device).
- A device code repeated in the file rejects every row that repeats it; so does a repeated QR code.
- A QR identifier already used by another device, and references that do not exist (department,
  location, manufacturer / model), reject the row. The device import never creates departments,
  locations or catalog entries: import those first (structure / catalog imports).
- Same rules as the device API: engineers only in their own hospital, no new devices in an inactive
  hospital, archived devices cannot be modified, "decommissioned" only through archiving,
  warranty expiry not before the installation date.
"""
import uuid
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.enums import Criticality, DeviceStatus
from app.core.roles import Role
from app.models.catalog import DeviceModel, Manufacturer
from app.models.device import Device
from app.schemas.device import DeviceCreate, DeviceUpdate
from app.services.device_service import DeviceService
from app.services.imports import fields as F
from app.services.imports.base import (
    CREATE, UPDATE, Cells, Column, ImportContext, Importer, RowPlan, group_by_lower, mark_duplicates, match_name,
    norm,
)
from app.services.imports.structure import departments_by_name, location_key, locations_by_key

# DeviceUpdate's fields, in the order the preview lists them (the approved allowlist).
UPDATABLE = ("name", "department_id", "location_id", "device_model_id", "serial_number", "qr_identifier",
             "status", "criticality", "installation_date", "warranty_expiry")
# schema field -> the column the user sees
COLUMN_OF = {"department_id": "department", "location_id": "building", "device_model_id": "model",
             "device_code": "device_code", "hospital_id": "hospital_code"}
LABEL_OF = {"department_id": "department", "location_id": "location", "device_model_id": "model"}

assert set(UPDATABLE) <= set(DeviceUpdate.model_fields), "the allowlist must stay inside DeviceUpdate"


def _schema_errors(plan: RowPlan, exc: ValidationError) -> None:
    for e in exc.errors(include_input=False):
        name = str(e["loc"][0]) if e["loc"] else "row"
        message = e["msg"].removeprefix("Value error, ")
        plan.error(COLUMN_OF.get(name, name), message)


class DeviceImporter(Importer):
    kind = "devices"
    title = "Devices"
    roles = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})
    columns = (
        Column("hospital_code", "Hospital Code", "Code of the device's hospital. Engineers may leave it empty "
               "(their own hospital); administrators too when the organization has a single hospital.", "H1"),
        Column("device_code", "Device Code", "The hospital's own code for the device. Required: a code that "
               "exists updates that device, a new code creates one.", "VEN-001", required=True),
        Column("name", "Name", "Device name. Required for a new device.", "ICU Ventilator 1"),
        Column("department", "Department", "Department of the hospital. Required for a new device.", "ICU"),
        Column("building", "Building", "Location (optional): building, floor and room of an existing location.", "Main"),
        Column("floor", "Floor", "Location: floor.", "2"),
        Column("room", "Room", "Location: room.", "204"),
        Column("manufacturer", "Manufacturer", "Manufacturer of the model. Required for a new device.", "Draeger"),
        Column("model", "Model", "Model name. Required for a new device.", "Evita V800"),
        Column("serial_number", "Serial Number", "Serial number (optional).", "SN-12345"),
        Column("qr_identifier", "QR Identifier", "Code printed on the QR label (optional; generated for a new "
               "device when empty). Letters, digits, '.', '_' and '-'.", "IMD-ICU-0001"),
        Column("status", "Status", "active, under_maintenance or out_of_service (default active).", "active"),
        Column("criticality", "Criticality", "low, medium, high or critical (default medium).", "high"),
        Column("installation_date", "Installation Date", "YYYY-MM-DD or a date cell.", "2024-03-10"),
        Column("warranty_expiry", "Warranty Expiry", "YYYY-MM-DD or a date cell; not before the installation "
               "date.", "2027-03-10"),
    )

    # ---- planning --------------------------------------------------------------------------------------
    def plan(self, ctx: ImportContext, rows: List[Dict[str, Any]]) -> List[RowPlan]:
        parsed = [self._read(ctx, raw) for raw in rows]
        plans = {p.row: p for p, _ in parsed}

        hospital_ids = {v["hospital"].id for _, v in parsed if v["hospital"] is not None}
        codes = {norm(v["device_code"]) for _, v in parsed if v["device_code"]}
        mark_duplicates(plans, {p.row: (v["hospital"].id, norm(v["device_code"]))
                                for p, v in parsed if v["hospital"] is not None and v["device_code"]},
                        "device_code", "device code")
        mark_duplicates(plans, {p.row: v["qr_identifier"] for p, v in parsed if v["qr_identifier"]},
                        "qr_identifier", "QR identifier")

        existing = self._existing(ctx, hospital_ids, codes)
        departments = departments_by_name(ctx, hospital_ids)
        locations = locations_by_key(ctx, hospital_ids)
        manufacturers, models = self._catalog(ctx, parsed)
        qr_owners = self._qr_owners(ctx, {v["qr_identifier"] for _, v in parsed if v["qr_identifier"]})

        for plan, v in parsed:
            if not plan.errors:
                self._plan_row(plan, v, existing, departments, locations, manufacturers, models, qr_owners)
            plan.finish()
        return [p for p, _ in parsed]

    @staticmethod
    def _read(ctx: ImportContext, raw: Dict[str, Any]) -> Tuple[RowPlan, Dict[str, Any]]:
        plan = RowPlan(raw["row"])
        c = Cells(raw, plan)
        v = {
            "hospital": ctx.hospital(c),
            "device_code": c.get("device_code", lambda x: F.text(x, 50)),
            "name": c.get("name", lambda x: F.text(x, 255)),
            "department": c.get("department", lambda x: F.text(x, 255)),
            "building": c.get("building", lambda x: F.text(x, 100)),
            "floor": c.get("floor", lambda x: F.text(x, 50)),
            "room": c.get("room", lambda x: F.text(x, 50)),
            "manufacturer": c.get("manufacturer", lambda x: F.text(x, 255)),
            "model": c.get("model", lambda x: F.text(x, 255)),
            "serial_number": c.get("serial_number", lambda x: F.text(x, 255)),
            "qr_identifier": c.get("qr_identifier", lambda x: F.text(x, 255)),
            "status": c.get("status", lambda x: F.choice(x, DeviceStatus)),
            "criticality": c.get("criticality", lambda x: F.choice(x, Criticality)),
            "installation_date": c.get("installation_date", F.a_date),
            "warranty_expiry": c.get("warranty_expiry", F.a_date),
        }
        if v["qr_identifier"]:
            v["qr_identifier"] = v["qr_identifier"].upper()  # the form the API stores (DeviceCreate)
        plan.key = v["device_code"]
        if c.ok("device_code") and not v["device_code"]:
            plan.error("device_code", "Required.")
        return plan, v

    @staticmethod
    def _existing(ctx: ImportContext, hospital_ids, codes) -> Dict[Tuple[uuid.UUID, str], List[Device]]:
        if not hospital_ids or not codes:
            return {}
        where = (Device.organization_id == ctx.org_id, Device.hospital_id.in_(list(hospital_ids)),
                 func.lower(Device.device_code).in_(list(codes)))
        if ctx.lock:  # confirm: the devices this import updates cannot change until it commits
            ctx.db.execute(select(Device.id).where(*where).order_by(Device.id).with_for_update())
        found: Dict[Tuple[uuid.UUID, str], List[Device]] = {}
        for d in ctx.db.scalars(select(Device).where(*where).execution_options(populate_existing=True)).unique():
            found.setdefault((d.hospital_id, d.device_code.lower()), []).append(d)
        return found

    @staticmethod
    def _catalog(ctx: ImportContext, parsed):
        names = {norm(v["manufacturer"]) for _, v in parsed if v["manufacturer"]}
        if not names:
            return {}, {}
        manufacturers = group_by_lower(ctx.db.scalars(select(Manufacturer).where(func.lower(Manufacturer.name).in_(names))))
        ids = [m.id for group in manufacturers.values() for m in group]
        models: Dict[Tuple[uuid.UUID, str], List[DeviceModel]] = {}
        for dm in ctx.db.scalars(select(DeviceModel).where(DeviceModel.manufacturer_id.in_(ids))).unique():
            models.setdefault((dm.manufacturer_id, dm.name.lower()), []).append(dm)
        return manufacturers, models

    @staticmethod
    def _qr_owners(ctx: ImportContext, qrs) -> Dict[str, List[uuid.UUID]]:
        """QR identifiers are unique across the whole database, so every device counts (the message never
        says where the other device is)."""
        if not qrs:
            return {}
        owners: Dict[str, List[uuid.UUID]] = {}
        for device_id, qr in ctx.db.execute(select(Device.id, Device.qr_identifier)
                                            .where(func.upper(Device.qr_identifier).in_(list(qrs)))):
            owners.setdefault(qr.upper(), []).append(device_id)
        return owners

    def _plan_row(self, plan: RowPlan, v, existing, departments, locations, manufacturers, models, qr_owners) -> None:
        hospital = v["hospital"]
        matches = existing.get((hospital.id, v["device_code"].lower()), [])
        device, ambiguous = match_name(matches, v["device_code"], "device_code")
        if ambiguous:
            plan.error("device_code", "Two devices of this hospital differ from this code only in letter case.")
            return

        values: Dict[str, Any] = {}
        shown: Dict[str, Any] = {}  # what the preview shows for references
        if v["department"]:
            dept, amb = match_name(departments.get((hospital.id, v["department"].lower()), []), v["department"])
            if dept is None:
                plan.error("department", "Two departments differ from this name only in letter case." if amb else
                           "Department not found in this hospital; add it first (structure import).")
            else:
                values["department_id"], shown["department_id"] = dept.id, dept.name
        if any(v[p] for p in ("building", "floor", "room")):
            found = locations.get(location_key(hospital.id, v["building"], v["floor"], v["room"]), [])
            if len(found) != 1:
                plan.error("building", "Several identical locations exist in this hospital." if found else
                           "Location not found in this hospital; add it first (structure import).")
            else:
                values["location_id"], shown["location_id"] = found[0].id, found[0].label
        if v["model"] or v["manufacturer"]:
            if not v["manufacturer"]:
                plan.error("manufacturer", "Required with a model.")
            elif not v["model"]:
                plan.error("model", "Required with a manufacturer.")
            else:
                m, amb = match_name(manufacturers.get(v["manufacturer"].lower(), []), v["manufacturer"])
                if m is None:
                    plan.error("manufacturer", "Two manufacturers differ from this name only in letter case." if amb
                               else "Manufacturer not found; add it first (catalog import).")
                else:
                    dm, amb = match_name(models.get((m.id, v["model"].lower()), []), v["model"])
                    if dm is None:
                        plan.error("model", "Two models differ from this name only in letter case." if amb else
                                   "Model not found for this manufacturer; add it first (catalog import).")
                    else:
                        values["device_model_id"], shown["device_model_id"] = dm.id, f"{m.name} / {dm.name}"
        for name in ("name", "serial_number", "qr_identifier", "status", "criticality",
                     "installation_date", "warranty_expiry"):
            if v[name] is not None:
                values[name] = v[name]
        qr = v["qr_identifier"]
        if qr and any(owner != (device.id if device else None) for owner in qr_owners.get(qr, [])):
            plan.error("qr_identifier", "This QR identifier is already used by another device.")
        if plan.errors:
            return
        if device is None:
            self._plan_create(plan, hospital, v["device_code"], values, shown)
        else:
            self._plan_update(plan, device, values, shown)

    @staticmethod
    def _dates_in_order(plan: RowPlan, installation: Optional[date], warranty: Optional[date]) -> None:
        if installation and warranty and warranty < installation:  # ck_device_warranty_after_installation
            plan.error("warranty_expiry", "The warranty expiry cannot be before the installation date.")

    def _plan_create(self, plan: RowPlan, hospital, code: str, values: Dict[str, Any], shown: Dict[str, Any]) -> None:
        for column, field in (("name", "name"), ("department", "department_id"), ("model", "device_model_id")):
            if field not in values:
                plan.error(column, "Required for a new device.")
        if not hospital.is_active:  # Decision 6
            plan.error("hospital_code", "Hospital is inactive; devices cannot be added to it.")
        if plan.errors:
            return
        try:
            data = DeviceCreate(hospital_id=hospital.id, device_code=code, **values)
        except ValidationError as exc:
            _schema_errors(plan, exc)
            return
        self._dates_in_order(plan, data.installation_date, data.warranty_expiry)
        if plan.errors:
            return
        plan.action = CREATE
        for field in UPDATABLE:
            if field in values:
                plan.change(LABEL_OF.get(field, field), None, _show(shown.get(field, getattr(data, field))))
        if "qr_identifier" not in values:
            plan.change("qr_identifier", None, "(generated)")
        plan.ops.append({"op": "create", "data": data.model_dump(mode="json")})

    def _plan_update(self, plan: RowPlan, device: Device, values: Dict[str, Any], shown: Dict[str, Any]) -> None:
        if device.is_archived:
            plan.error("device_code", "This device is archived; archived devices cannot be modified.")
            return
        changes = {f: values[f] for f in UPDATABLE if f in values and values[f] != getattr(device, f)}
        try:
            data = DeviceUpdate(**changes)
        except ValidationError as exc:
            _schema_errors(plan, exc)
            return
        self._dates_in_order(plan, changes.get("installation_date", device.installation_date),
                             changes.get("warranty_expiry", device.warranty_expiry))
        if plan.errors or not changes:
            return
        plan.action = UPDATE
        current = {"department_id": device.department.name, "location_id": device.location.label if device.location else None,
                   "device_model_id": f"{device.model.manufacturer.name} / {device.model.name}"}
        for field in changes:
            plan.change(LABEL_OF.get(field, field), _show(current.get(field, getattr(device, field))),
                        _show(shown.get(field, getattr(data, field))))
        plan.ops.append({"op": "update", "device_id": str(device.id),
                         "changes": data.model_dump(mode="json", exclude_unset=True)})

    # ---- execution -----------------------------------------------------------------------------------
    def execute(self, ctx: ImportContext, plans: List[RowPlan]) -> None:
        service = DeviceService(ctx.db)
        for plan in plans:
            for op in plan.ops:
                if op["op"] == "create":
                    service.insert(ctx.actor.id, ctx.org_id, DeviceCreate(**op["data"]))
                else:
                    device = ctx.db.get(Device, uuid.UUID(op["device_id"]), populate_existing=True)
                    data = DeviceUpdate(**op["changes"])
                    service.apply_changes(ctx.actor.id, device, data.model_dump(exclude_unset=True))


def _show(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "value"):  # enums
        return value.value
    return value
