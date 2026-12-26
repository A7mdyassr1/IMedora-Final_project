"""Maintenance history import (Master Prompt §36, optional part).

One row = one maintenance record of the PAST: device, maintenance type, date, who did it, what was done.

- The device is found by its hospital and Device Code (engineers: their own hospital). Archived
  devices and inactive hospitals take no new maintenance data (as in the maintenance API).
- The maintenance type must already exist (administrators create types; the import never does).
- "Performed by" is the e-mail of an existing user of the organization who is a technician, a
  biomedical engineer or an administrator, of the device's hospital (administrators: any hospital).
  Inactive accounts are accepted: history may name people who have left.
- The date may be a date (midnight) or a date and time; without a UTC offset it is read in the
  database's time zone. It cannot be in the future.
- Imported records are history only: they are not linked to tickets or schedules, take no spare parts
  and do not move schedules or next-due dates.
- A record that already exists (same device, type and time) is unchanged, so a file can be imported
  again safely; the same device, type and time twice in one file rejects those rows.
"""
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select

from app.core.roles import Role
from app.models.device import Device
from app.models.maintenance import MaintenanceRecord, MaintenanceType
from app.models.role import Role as RoleRow
from app.models.user import User
from app.schemas.maintenance import RECORD_DESCRIPTION_MAX
from app.services.imports import fields as F
from app.services.imports.base import (
    CREATE, Cells, Column, ImportContext, Importer, RowPlan, group_by_lower, mark_duplicates, match_name, norm,
)

FUTURE_TOLERANCE = timedelta(minutes=5)  # as the maintenance API
PERFORMER_ROLES = frozenset({Role.ADMIN.value, Role.BIOMEDICAL_ENGINEER.value, Role.TECHNICIAN.value})


class MaintenanceHistoryImporter(Importer):
    kind = "maintenance_records"
    title = "Maintenance history"
    roles = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})
    columns = (
        Column("hospital_code", "Hospital Code", "Code of the device's hospital (as in the device import).", "H1"),
        Column("device_code", "Device Code", "Device Code of an existing device.", "VEN-001", required=True),
        Column("maintenance_type", "Maintenance Type", "An existing maintenance type.", "Preventive", required=True),
        Column("performed_at", "Performed At", "Date (YYYY-MM-DD) or date and time (YYYY-MM-DD HH:MM), or a "
               "date cell. Not in the future.", "2025-06-01 10:30", required=True),
        Column("performed_by", "Performed By", "E-mail of the technician, engineer or administrator who did "
               "the work.", "tech@hospital.example", required=True),
        Column("description", "Description", f"What was done (at most {RECORD_DESCRIPTION_MAX} characters).",
               "Replaced the O2 sensor; passed the functional test.", required=True),
    )

    def plan(self, ctx: ImportContext, rows: List[Dict[str, Any]]) -> List[RowPlan]:
        parsed = []
        for raw in rows:
            plan = RowPlan(raw["row"])
            c = Cells(raw, plan)
            v = {
                "hospital": ctx.hospital(c),
                "device_code": c.get("device_code", lambda x: F.text(x, 50)),
                "type": c.get("maintenance_type", lambda x: F.text(x, 50)),
                "performed_at": c.get("performed_at", lambda x: F.a_datetime(x, ctx.local_tz)),
                "performed_by": c.get("performed_by", F.email),
                "description": c.get("description", lambda x: F.text(x, RECORD_DESCRIPTION_MAX)),
            }
            for column, key in (("device_code", "device_code"), ("maintenance_type", "type"),
                                ("performed_at", "performed_at"), ("performed_by", "performed_by"),
                                ("description", "description")):
                if c.ok(column) and v[key] is None:
                    plan.error(column, "Required.")
            plan.key = " · ".join(x for x in (v["device_code"], v["performed_at"] and v["performed_at"].date().isoformat(),
                                              v["type"]) if x) or None
            parsed.append((plan, v))

        hospital_ids = {v["hospital"].id for _, v in parsed if v["hospital"] is not None}
        codes = {norm(v["device_code"]) for _, v in parsed if v["device_code"]}
        devices: Dict[Tuple[uuid.UUID, str], List[Device]] = {}
        if hospital_ids and codes:
            for d in ctx.db.scalars(select(Device).where(
                    Device.organization_id == ctx.org_id, Device.hospital_id.in_(list(hospital_ids)),
                    func.lower(Device.device_code).in_(list(codes)))).unique():
                devices.setdefault((d.hospital_id, d.device_code.lower()), []).append(d)
        types = group_by_lower(ctx.db.scalars(select(MaintenanceType)))
        emails = {v["performed_by"] for _, v in parsed if v["performed_by"]}
        users: Dict[str, Tuple[User, str]] = {}
        if emails:
            for u, role in ctx.db.execute(select(User, RoleRow.name).join(RoleRow, RoleRow.id == User.role_id).where(
                    User.organization_id == ctx.org_id, func.lower(User.email).in_(list(emails)))):
                users[u.email.lower()] = (u, role)

        resolved: Dict[int, Tuple[Device, MaintenanceType, User]] = {}
        now = ctx.now()
        for plan, v in parsed:
            if plan.errors or v["hospital"] is None:
                continue
            device, amb = match_name(devices.get((v["hospital"].id, v["device_code"].lower()), []), v["device_code"],
                                     "device_code")
            if device is None:
                plan.error("device_code", "Two devices differ from this code only in letter case." if amb else
                           "Device not found in this hospital.")
            elif device.is_archived:
                plan.error("device_code", "Archived devices cannot receive new maintenance data.")
            elif not device.hospital.is_active:
                plan.error("hospital_code", "Hospital is inactive; maintenance data cannot be added to it.")
            mtype, amb = match_name(types.get(v["type"].lower(), []), v["type"])
            if mtype is None:
                plan.error("maintenance_type", "Two maintenance types differ only in letter case." if amb else
                           "Unknown maintenance type; an administrator creates maintenance types first.")
            performer = self._performer(plan, users.get(v["performed_by"]), device)
            if v["performed_at"] > now + FUTURE_TOLERANCE:
                plan.error("performed_at", "The work date cannot be in the future.")
            if not plan.errors:
                resolved[plan.row] = (device, mtype, performer)

        plans = {p.row: p for p, _ in parsed}
        keys = {}
        for plan, v in parsed:
            if plan.row in resolved:
                device, mtype, _ = resolved[plan.row]
                keys[plan.row] = (device.id, mtype.id, v["performed_at"])
        mark_duplicates(plans, keys, "performed_at", "device, maintenance type and time")
        existing = self._existing(ctx, resolved)
        for plan, v in parsed:
            if plan.errors or plan.row not in resolved:
                plan.finish()
                continue
            device, mtype, performer = resolved[plan.row]
            if (device.id, mtype.id, v["performed_at"]) in existing:
                plan.finish()  # already imported: unchanged
                continue
            plan.action = CREATE
            plan.change("record", None, f"{mtype.name} on {v['performed_at'].isoformat()} by {performer.email}")
            plan.ops.append({"op": "create", "device_id": str(device.id), "maintenance_type_id": str(mtype.id),
                             "performed_by": str(performer.id), "performed_at": v["performed_at"].isoformat(),
                             "description": v["description"]})
            plan.finish()
        return [p for p, _ in parsed]

    @staticmethod
    def _performer(plan: RowPlan, found: Optional[Tuple[User, str]], device: Optional[Device]) -> Optional[User]:
        if found is None:
            plan.error("performed_by", "No user of your organization has this e-mail address.")
            return None
        user, role = found
        if role not in PERFORMER_ROLES:
            plan.error("performed_by", "The user must be a technician, a biomedical engineer or an administrator.")
            return None
        if device is not None and role != Role.ADMIN.value and user.hospital_id != device.hospital_id:
            plan.error("performed_by", "The user does not work at the device's hospital.")
            return None
        return user

    @staticmethod
    def _existing(ctx: ImportContext, resolved) -> set:
        if not resolved:
            return set()
        device_ids = {d.id for d, _, _ in resolved.values()}
        rows = ctx.db.execute(select(MaintenanceRecord.device_id, MaintenanceRecord.maintenance_type_id,
                                     MaintenanceRecord.performed_at)
                              .where(MaintenanceRecord.device_id.in_(list(device_ids))))
        return {(d, t, at) for d, t, at in rows}

    def execute(self, ctx: ImportContext, plans: List[RowPlan]) -> None:
        devices: Dict[uuid.UUID, Device] = {}
        for plan in plans:
            for op in plan.ops:
                device_id = uuid.UUID(op["device_id"])
                device = devices.get(device_id) or ctx.db.get(Device, device_id)
                devices[device_id] = device
                record = MaintenanceRecord(
                    organization_id=device.organization_id, hospital_id=device.hospital_id, device_id=device.id,
                    maintenance_type_id=uuid.UUID(op["maintenance_type_id"]), performed_by=uuid.UUID(op["performed_by"]),
                    description=op["description"], performed_at=datetime.fromisoformat(op["performed_at"]),
                )
                ctx.db.add(record)
                ctx.db.flush()
                ctx.audit.inserted(ctx.actor.id, record)
