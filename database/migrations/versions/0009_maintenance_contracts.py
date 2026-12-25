"""Maintenance contracts: contracts, covered devices, amendments, documents, company visits

What the database itself guarantees:
- a contract's company and hospital belong to the contract's organization (composite foreign keys);
- a covered device belongs to the contract's hospital (contract_devices carries hospital_id, tied to both
  the contract and the device);
- a contract number is used once per hospital; the end is not before the start; the value is not negative;
- a contract is signed with the date and both signatories, or not at all; a cancelled one has a reason;
- a visit recorded under a contract names that contract's company and a device that contract lists;
- a contract has at most one final protocol.

contract_devices rows are kept when a device leaves the contract (removed_at): old visits still point at them.
The contract's status is not stored: it follows from the dates (app/core/contract_status.py).

Revision ID: 0009_maintenance_contracts
Revises: 0008_maintenance_companies
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0009_maintenance_contracts"
down_revision = "0008_maintenance_companies"
branch_labels = None
depends_on = None

OLD_PARENT = ("(CASE WHEN device_id IS NOT NULL THEN 1 ELSE 0 END) + "
              "(CASE WHEN ticket_id IS NOT NULL THEN 1 ELSE 0 END) + "
              "(CASE WHEN maintenance_record_id IS NOT NULL THEN 1 ELSE 0 END) = 1")


def _id():
    return sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _times():
    return (sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")))


def _uuid(name, nullable=False):
    return sa.Column(name, pg.UUID(as_uuid=True), nullable=nullable)


def _touch(table):
    op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
               "FOR EACH ROW EXECUTE FUNCTION set_updated_at();")


def upgrade() -> None:
    # targets of the composite foreign keys below
    op.create_unique_constraint("uq_hospital_id_organization", "hospitals", ["id", "organization_id"])
    op.create_unique_constraint("uq_device_id_hospital", "devices", ["id", "hospital_id"])

    contract_type = pg.ENUM("full_service", "preventive_only", "labour_only", "warranty", name="contract_type")
    op.create_table(
        "maintenance_contracts",
        _id(), _uuid("organization_id"), _uuid("hospital_id"), _uuid("company_id"),
        sa.Column("contract_number", sa.String(50), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("contract_type", contract_type, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("value", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default=sa.text("'EGP'")),
        sa.Column("payment_terms", sa.Text(), nullable=True),
        sa.Column("preventive_visits_per_year", sa.Integer(), nullable=True),
        sa.Column("response_time_hours", sa.Integer(), nullable=True),
        sa.Column("repair_time_hours", sa.Integer(), nullable=True),
        sa.Column("parts_included", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("exclusions", sa.Text(), nullable=True),
        sa.Column("penalties", sa.Text(), nullable=True),
        sa.Column("renewal_notice_days", sa.Integer(), nullable=False, server_default=sa.text("30")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("protocol_language", sa.String(2), nullable=False, server_default=sa.text("'ar'")),
        sa.Column("protocol_clauses", pg.JSONB(), nullable=True),
        sa.Column("signed_date", sa.Date(), nullable=True),
        sa.Column("first_party_name", sa.String(255), nullable=True),
        sa.Column("first_party_title", sa.String(255), nullable=True),
        sa.Column("second_party_name", sa.String(255), nullable=True),
        sa.Column("second_party_title", sa.String(255), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        _uuid("created_by"), *_times(),
        sa.ForeignKeyConstraint(["hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                                name="fk_contract_hospital_same_organization", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "organization_id"],
                                ["maintenance_companies.id", "maintenance_companies.organization_id"],
                                name="fk_contract_company_same_organization", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("hospital_id", "contract_number", name="uq_contract_hospital_number"),
        sa.UniqueConstraint("id", "hospital_id", name="uq_contract_id_hospital"),
        sa.UniqueConstraint("id", "company_id", name="uq_contract_id_company"),
        sa.CheckConstraint("end_date >= start_date", name="ck_contract_end_after_start"),
        sa.CheckConstraint("value IS NULL OR value >= 0", name="ck_contract_value_non_negative"),
        sa.CheckConstraint("(preventive_visits_per_year IS NULL OR preventive_visits_per_year >= 0) "
                           "AND (response_time_hours IS NULL OR response_time_hours > 0) "
                           "AND (repair_time_hours IS NULL OR repair_time_hours > 0) AND renewal_notice_days >= 0",
                           name="ck_contract_terms_valid"),
        sa.CheckConstraint("(signed_date IS NULL AND first_party_name IS NULL AND second_party_name IS NULL) OR "
                           "(signed_date IS NOT NULL AND first_party_name IS NOT NULL AND second_party_name IS NOT NULL)",
                           name="ck_contract_signed_completely"),
        sa.CheckConstraint("(cancelled_at IS NULL) = (cancel_reason IS NULL)", name="ck_contract_cancel_has_reason"),
        sa.CheckConstraint("protocol_language IN ('ar', 'en')", name="ck_contract_protocol_language"),
    )
    op.create_index("ix_contracts_organization_id", "maintenance_contracts", ["organization_id"])
    op.create_index("ix_contracts_company_id", "maintenance_contracts", ["company_id"])
    op.create_index("ix_contracts_end_date", "maintenance_contracts", ["end_date"])
    _touch("maintenance_contracts")

    op.create_table(
        "contract_devices",
        _id(), _uuid("organization_id"), _uuid("contract_id"), _uuid("device_id"), _uuid("hospital_id"),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True), *_times(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["contract_id", "hospital_id"], ["maintenance_contracts.id", "maintenance_contracts.hospital_id"],
                                name="fk_contract_device_contract_hospital", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["device_id", "hospital_id"], ["devices.id", "devices.hospital_id"],
                                name="fk_contract_device_same_hospital", ondelete="RESTRICT"),
        sa.UniqueConstraint("contract_id", "device_id", name="uq_contract_device"),
    )
    op.create_index("ix_contract_devices_device_id", "contract_devices", ["device_id"])
    _touch("contract_devices")

    op.create_table(
        "contract_amendments",
        _id(), _uuid("organization_id"), _uuid("contract_id"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("changes", pg.JSONB(), nullable=False),
        sa.Column("signed_date", sa.Date(), nullable=False),
        sa.Column("first_party_name", sa.String(255), nullable=False),
        sa.Column("first_party_title", sa.String(255), nullable=True),
        sa.Column("second_party_name", sa.String(255), nullable=False),
        sa.Column("second_party_title", sa.String(255), nullable=True),
        _uuid("created_by"), *_times(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["contract_id"], ["maintenance_contracts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("contract_id", "number", name="uq_amendment_contract_number"),
        sa.CheckConstraint("number > 0", name="ck_amendment_number_positive"),
    )
    _touch("contract_amendments")

    op.create_table(
        "contract_protocol_templates",
        _id(), _uuid("organization_id"),
        sa.Column("clauses", pg.JSONB(), nullable=False), _uuid("updated_by"), *_times(),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", name="uq_protocol_template_organization"),
    )
    _touch("contract_protocol_templates")

    # --- documents of a contract (existing attachments table) ---
    op.add_column("attachments", _uuid("contract_id", nullable=True))
    op.add_column("attachments", _uuid("contract_amendment_id", nullable=True))
    op.add_column("attachments", sa.Column("document_kind", sa.String(30), nullable=True))
    op.create_foreign_key("attachments_contract_id_fkey", "attachments", "maintenance_contracts", ["contract_id"], ["id"],
                          ondelete="RESTRICT")
    op.create_foreign_key("attachments_contract_amendment_id_fkey", "attachments", "contract_amendments",
                          ["contract_amendment_id"], ["id"], ondelete="RESTRICT")
    op.drop_constraint("ck_attachment_exactly_one_parent", "attachments", type_="check")
    op.create_check_constraint("ck_attachment_exactly_one_parent", "attachments",
                               OLD_PARENT.replace(" = 1", " + (CASE WHEN contract_id IS NOT NULL THEN 1 ELSE 0 END) = 1"))
    op.create_check_constraint(
        "ck_attachment_contract_document_kind", "attachments",
        "(contract_id IS NULL AND document_kind IS NULL AND contract_amendment_id IS NULL) OR (contract_id IS NOT NULL "
        "AND document_kind IS NOT NULL AND document_kind IN ('final_protocol', 'amendment', 'signed_scan', 'other') "
        "AND ((document_kind = 'amendment') = (contract_amendment_id IS NOT NULL)))")
    op.create_index("ix_attachments_contract_id", "attachments", ["contract_id"])
    op.create_index("uq_attachment_final_protocol", "attachments", ["contract_id"], unique=True,
                    postgresql_where=sa.text("document_kind = 'final_protocol'"))

    # --- company visits (existing maintenance_records table) ---
    op.add_column("maintenance_records", _uuid("contract_id", nullable=True))
    op.add_column("maintenance_records", _uuid("company_id", nullable=True))
    op.add_column("maintenance_records", sa.Column("external_technician", sa.String(255), nullable=True))
    op.create_foreign_key("fk_record_company_same_organization", "maintenance_records", "maintenance_companies",
                          ["company_id", "organization_id"], ["id", "organization_id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_record_contract_company", "maintenance_records", "maintenance_contracts",
                          ["contract_id", "company_id"], ["id", "company_id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_record_contract_device", "maintenance_records", "contract_devices",
                          ["contract_id", "device_id"], ["contract_id", "device_id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_record_external_needs_company", "maintenance_records",
                               "company_id IS NOT NULL OR (contract_id IS NULL AND external_technician IS NULL)")
    op.create_index("ix_records_contract_id", "maintenance_records", ["contract_id"])
    op.create_index("ix_records_company_id", "maintenance_records", ["company_id"])


def downgrade() -> None:
    for name in ("ix_records_company_id", "ix_records_contract_id"):
        op.drop_index(name, table_name="maintenance_records")
    op.drop_constraint("ck_record_external_needs_company", "maintenance_records", type_="check")
    for name in ("fk_record_contract_device", "fk_record_contract_company", "fk_record_company_same_organization"):
        op.drop_constraint(name, "maintenance_records", type_="foreignkey")
    for column in ("external_technician", "company_id", "contract_id"):
        op.drop_column("maintenance_records", column)
    # Contract documents have no parent in the older schema: their rows cannot be kept there.
    op.execute("DELETE FROM attachments WHERE contract_id IS NOT NULL")
    op.drop_index("uq_attachment_final_protocol", table_name="attachments")
    op.drop_index("ix_attachments_contract_id", table_name="attachments")
    op.drop_constraint("ck_attachment_contract_document_kind", "attachments", type_="check")
    op.drop_constraint("ck_attachment_exactly_one_parent", "attachments", type_="check")
    for column in ("document_kind", "contract_amendment_id", "contract_id"):
        op.drop_column("attachments", column)
    op.create_check_constraint("ck_attachment_exactly_one_parent", "attachments", OLD_PARENT)
    for table in ("contract_protocol_templates", "contract_amendments", "contract_devices", "maintenance_contracts"):
        op.drop_table(table)
    op.execute("DROP TYPE contract_type")
    op.drop_constraint("uq_device_id_hospital", "devices", type_="unique")
    op.drop_constraint("uq_hospital_id_organization", "hospitals", type_="unique")
