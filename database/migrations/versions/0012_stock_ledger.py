"""Stock ledger: purchase prices, average cost, limits, storage place, movements, stock counts

- `part_inventory` keeps, per hospital and part, the weighted average cost of one unit. It is calculated by the
  backend and is NULL while the stock has no known price: a missing price is never a zero.
- `stock_movements` holds every quantity change with the quantity before and after, the unit cost, the reason, the
  supplier and invoice of a receipt, and who made it. Rows are only ever added: the API's database role may not
  change or delete them (backend/scripts/setup_db_roles.py), as for audit_logs.
- `maintenance_parts.unit_cost` is the average cost at the moment of use; later receipts do not change it.
- The trigger of 0003 stays the only place that deducts parts used in maintenance.

Stock that exists when this migration runs gets one opening movement with its quantity and no price. Its older
history stays readable in the audit log.

Revision ID: 0012_stock_ledger
Revises: 0011_part_catalog
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0012_stock_ledger"
down_revision = "0011_part_catalog"
branch_labels = None
depends_on = None

KINDS = ("opening", "opening_cost", "restock", "usage", "usage_change", "usage_return", "loss", "correction",
         "transfer_out", "transfer_in")


def _id():
    return sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _uuid(name, nullable=False):
    return sa.Column(name, pg.UUID(as_uuid=True), nullable=nullable)


def _time(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"))


def upgrade() -> None:
    for column in (
        sa.Column("target_quantity", sa.Integer(), nullable=True),
        sa.Column("target_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("average_cost", sa.Numeric(14, 4), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default=sa.text("'EGP'")),
        sa.Column("store", sa.String(100), nullable=True),
        sa.Column("shelf", sa.String(50), nullable=True),
        sa.Column("bin", sa.String(50), nullable=True),
        sa.Column("low_notified_at", sa.DateTime(timezone=True), nullable=True),
    ):
        op.add_column("part_inventory", column)
    op.create_check_constraint("ck_inventory_target_not_below_minimum", "part_inventory",
                               "target_quantity IS NULL OR (target_quantity > 0 AND target_quantity >= COALESCE(reorder_threshold, 0))")
    op.create_check_constraint("ck_inventory_prices_positive", "part_inventory",
                               "(target_price IS NULL OR target_price > 0) AND (average_cost IS NULL OR average_cost > 0)")
    op.create_unique_constraint("uq_inventory_id_hospital", "part_inventory", ["id", "hospital_id"])

    op.add_column("maintenance_parts", sa.Column("unit_cost", sa.Numeric(14, 4), nullable=True))
    op.create_check_constraint("ck_maintenance_parts_unit_cost_positive", "maintenance_parts",
                               "unit_cost IS NULL OR unit_cost > 0")

    op.create_table(
        "stock_counts",
        _id(), _uuid("organization_id"), _uuid("hospital_id"),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("note", sa.String(500), nullable=True),
        _uuid("created_by"), _uuid("approved_by", True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        _time("created_at"), _time("updated_at"),
        sa.ForeignKeyConstraint(["hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                                name="fk_stock_count_hospital_same_organization", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("id", "hospital_id", name="uq_stock_count_id_hospital"),
        sa.CheckConstraint("status IN ('draft', 'approved', 'cancelled')", name="ck_stock_count_status"),
        sa.CheckConstraint("(status = 'approved') = (approved_by IS NOT NULL) AND (approved_by IS NULL) = (approved_at IS NULL)",
                           name="ck_stock_count_approval"),
    )
    op.create_index("ix_stock_counts_organization_created", "stock_counts", ["organization_id", "created_at"])
    op.execute("CREATE TRIGGER trg_stock_counts_updated_at BEFORE UPDATE ON stock_counts "
               "FOR EACH ROW EXECUTE FUNCTION set_updated_at();")

    op.create_table(
        "stock_count_lines",
        _id(), _uuid("stock_count_id"), _uuid("inventory_id"), _uuid("hospital_id"),
        sa.Column("system_quantity", sa.Integer(), nullable=False),
        sa.Column("counted_quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=True),
        sa.ForeignKeyConstraint(["stock_count_id", "hospital_id"], ["stock_counts.id", "stock_counts.hospital_id"],
                                name="fk_count_line_count_hospital", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["inventory_id", "hospital_id"], ["part_inventory.id", "part_inventory.hospital_id"],
                                name="fk_count_line_inventory_hospital", ondelete="RESTRICT"),
        sa.UniqueConstraint("stock_count_id", "inventory_id", name="uq_count_line_inventory"),
        sa.CheckConstraint("system_quantity >= 0 AND counted_quantity >= 0", name="ck_count_line_quantities"),
    )
    op.create_index("ix_stock_count_lines_inventory_id", "stock_count_lines", ["inventory_id"])

    op.create_table(
        "stock_movements",
        _id(), _uuid("organization_id"), _uuid("hospital_id"), _uuid("inventory_id"), _uuid("part_id"),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("quantity_change", sa.Integer(), nullable=False),
        sa.Column("quantity_before", sa.Integer(), nullable=False),
        sa.Column("quantity_after", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=True),
        sa.Column("average_after", sa.Numeric(14, 4), nullable=True),
        sa.Column("reason", sa.String(500), nullable=True),
        _uuid("supplier_id", True),
        sa.Column("invoice_number", sa.String(100), nullable=True),
        sa.Column("received_on", sa.Date(), nullable=True),
        _uuid("maintenance_record_id", True), _uuid("transfer_id", True), _uuid("other_hospital_id", True),
        _uuid("stock_count_id", True), _uuid("created_by", True),
        _time("created_at"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["inventory_id", "hospital_id"], ["part_inventory.id", "part_inventory.hospital_id"],
                                name="fk_movement_inventory_hospital", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["part_id"], ["parts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["supplier_id", "organization_id"],
                                ["maintenance_companies.id", "maintenance_companies.organization_id"],
                                name="fk_movement_supplier_same_organization", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["maintenance_record_id"], ["maintenance_records.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["other_hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                                name="fk_movement_other_hospital_same_organization", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["stock_count_id"], ["stock_counts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("kind IN (%s)" % ", ".join(f"'{k}'" for k in KINDS), name="ck_movement_kind"),
        sa.CheckConstraint("quantity_before >= 0 AND quantity_after >= 0 AND quantity_after = quantity_before + quantity_change",
                           name="ck_movement_quantities"),
        sa.CheckConstraint("(kind = 'opening_cost') = (quantity_change = 0)", name="ck_movement_changes_quantity"),
        sa.CheckConstraint("(unit_cost IS NULL OR unit_cost > 0) AND (average_after IS NULL OR average_after > 0)",
                           name="ck_movement_costs_positive"),
        sa.CheckConstraint("(kind IN ('transfer_out', 'transfer_in')) = (transfer_id IS NOT NULL) "
                           "AND (transfer_id IS NULL) = (other_hospital_id IS NULL)", name="ck_movement_transfer"),
    )
    op.create_index("ix_stock_movements_inventory_created", "stock_movements", ["inventory_id", "created_at"])
    op.create_index("ix_stock_movements_organization_created", "stock_movements", ["organization_id", "created_at"])
    op.create_index("ix_stock_movements_maintenance_record_id", "stock_movements", ["maintenance_record_id"])
    op.create_index("ix_stock_movements_stock_count_id", "stock_movements", ["stock_count_id"])

    op.execute("INSERT INTO stock_movements (organization_id, hospital_id, inventory_id, part_id, kind, quantity_change, "
               "quantity_before, quantity_after) SELECT organization_id, hospital_id, id, part_id, 'opening', "
               "quantity_on_hand, 0, quantity_on_hand FROM part_inventory WHERE quantity_on_hand > 0")


def downgrade() -> None:
    for table in ("stock_movements", "stock_count_lines", "stock_counts"):
        op.drop_table(table)
    op.drop_constraint("ck_maintenance_parts_unit_cost_positive", "maintenance_parts", type_="check")
    op.drop_column("maintenance_parts", "unit_cost")
    op.drop_constraint("uq_inventory_id_hospital", "part_inventory", type_="unique")
    for name in ("ck_inventory_prices_positive", "ck_inventory_target_not_below_minimum"):
        op.drop_constraint(name, "part_inventory", type_="check")
    for column in ("low_notified_at", "bin", "shelf", "store", "currency", "average_cost", "target_price", "target_quantity"):
        op.drop_column("part_inventory", column)
