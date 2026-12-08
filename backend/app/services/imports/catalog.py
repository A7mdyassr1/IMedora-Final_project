"""Catalog import: manufacturers, device categories and device models (Master Prompt §36, priority 2).

One row = one model with its manufacturer and category, or a manufacturer and/or a category alone.

- Names that already exist are reused (shown as unchanged); new ones are created once, even when
  several rows mention them.
- A model is unique per manufacturer. A model that already exists under ANOTHER category is a
  relationship conflict: the row is rejected (approved), the category is never changed silently.
- The catalog is shared by the whole database (it has no organization), exactly as in the catalog API;
  administrators and biomedical engineers may add to it.
"""
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select

from app.core.roles import Role
from app.models.catalog import DeviceCategory, DeviceModel, Manufacturer
from app.services.imports import fields as F
from app.services.imports.base import (
    CREATE, Cells, Column, ImportContext, Importer, RowPlan, group_by_lower, match_name, norm,
)


class CatalogImporter(Importer):
    kind = "catalog"
    title = "Manufacturers, categories and models"
    roles = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})
    columns = (
        Column("manufacturer", "Manufacturer", "Manufacturer name. Required for a model.", "Draeger"),
        Column("category", "Category", "Device category. Required for a model.", "Ventilator"),
        Column("model", "Model", "Model name (unique per manufacturer).", "Evita V800"),
    )

    def plan(self, ctx: ImportContext, rows: List[Dict[str, Any]]) -> List[RowPlan]:
        parsed = []
        for raw in rows:
            plan = RowPlan(raw["row"])
            cells = Cells(raw, plan)
            parsed.append((plan, cells.get("manufacturer", lambda v: F.text(v, 255)),
                           cells.get("category", lambda v: F.text(v, 100)), cells.get("model", lambda v: F.text(v, 255))))

        m_names = {norm(m) for _, m, _, _ in parsed if m}
        c_names = {norm(c) for _, _, c, _ in parsed if c}
        manufacturers = group_by_lower(ctx.db.scalars(
            select(Manufacturer).where(func.lower(Manufacturer.name).in_(m_names)))) if m_names else {}
        categories = group_by_lower(ctx.db.scalars(
            select(DeviceCategory).where(func.lower(DeviceCategory.name).in_(c_names)))) if c_names else {}
        m_ids = [m.id for group in manufacturers.values() for m in group]
        models: Dict[Tuple[Any, str], List[DeviceModel]] = {}
        if m_ids:
            for dm in ctx.db.scalars(select(DeviceModel).where(DeviceModel.manufacturer_id.in_(m_ids))):
                models.setdefault((dm.manufacturer_id, dm.name.lower()), []).append(dm)

        new_m: Dict[str, int] = {}
        new_c: Dict[str, int] = {}
        new_models: Dict[Tuple[str, str], Tuple[str, int, str]] = {}  # (m ref, model) -> (c ref, row, category)
        plans: List[RowPlan] = []
        for plan, m_name, c_name, model in parsed:
            plans.append(plan)
            if plan.errors:
                plan.finish()
                continue
            plan.key = " / ".join(x for x in (m_name, model or c_name) if x) or None
            if not (m_name or c_name or model):
                plan.error("row", "The row has no manufacturer, category or model.")
            if model and not m_name:
                plan.error("manufacturer", "Required for a model.")
            if model and not c_name:
                plan.error("category", "Required for a model.")
            if plan.errors:
                plan.finish()
                continue

            m_ref = self._ref(plan, "manufacturer", m_name, manufacturers, new_m) if m_name else None
            c_ref = self._ref(plan, "category", c_name, categories, new_c) if c_name else None
            if model and m_ref and c_ref:
                self._model(plan, model, m_ref, c_ref, c_name, models, new_models)
            plan.finish()
            if plan.ops:
                plan.action = CREATE
        return plans

    @staticmethod
    def _ref(plan: RowPlan, column: str, name: str, existing, pending: Dict[str, int]) -> Optional[str]:
        """'id:<uuid>' for an existing row, '<column>:<lower name>' for one this file creates."""
        found, ambiguous = match_name(existing.get(name.lower(), []), name)
        if ambiguous:
            plan.error(column, f"Two {column} names differ from this one only in letter case; use the exact name.")
            return None
        if found is not None:
            return f"id:{found.id}"
        ref = f"{column}:{name.lower()}"
        if ref not in pending:
            pending[ref] = plan.row
            plan.ops.append({"op": f"create_{column}", "ref": ref, "name": name})
            plan.change(column, None, name)
        return ref

    @staticmethod
    def _model(plan: RowPlan, model: str, m_ref: str, c_ref: str, c_name: str, models, new_models) -> None:
        if m_ref.startswith("id:"):
            found, ambiguous = match_name(models.get((_uuid(m_ref), model.lower()), []), model)
            if ambiguous:
                plan.error("model", "Two models of this manufacturer differ from this name only in letter case.")
                return
            if found is not None:
                if not c_ref.startswith("id:") or found.device_category_id != _uuid(c_ref):
                    plan.error("category", f"This model already exists in the category {found.category.name!r}; "
                                           "the import does not move models between categories.")
                return
        key = (m_ref, model.lower())
        if key in new_models:
            other_c, row, other_name = new_models[key]
            if other_c != c_ref:
                plan.error("category", f"Row {row} lists this model under the category {other_name!r}.")
            return
        new_models[key] = (c_ref, plan.row, c_name)
        plan.ops.append({"op": "create_model", "name": model, "manufacturer": m_ref, "category": c_ref})
        plan.change("model", None, model)

    def execute(self, ctx: ImportContext, plans: List[RowPlan]) -> None:
        created: Dict[str, uuid.UUID] = {}

        def resolve(ref: str) -> uuid.UUID:
            return _uuid(ref) if ref.startswith("id:") else created[ref]

        for plan in plans:
            for op in plan.ops:
                if op["op"] == "create_manufacturer":
                    obj = Manufacturer(name=op["name"])
                elif op["op"] == "create_category":
                    obj = DeviceCategory(name=op["name"])
                else:
                    obj = DeviceModel(manufacturer_id=resolve(op["manufacturer"]),
                                      device_category_id=resolve(op["category"]), name=op["name"])
                ctx.db.add(obj)
                ctx.db.flush()
                if "ref" in op:
                    created[op["ref"]] = obj.id
                # catalog rows have no organization: the acting user's (as in CatalogService)
                ctx.audit.inserted(ctx.actor.id, obj, organization_id=ctx.actor.organization_id)


def _uuid(ref: str) -> uuid.UUID:
    return uuid.UUID(ref[3:])
