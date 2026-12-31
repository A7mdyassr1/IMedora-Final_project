"""Maintenance companies (contractors and suppliers of an organization)

Organization-wide reference data: archived with is_active, never deleted. `logo_url` holds an internal
storage reference, like the logos of 0007. (id, organization_id) is the target of composite foreign keys,
so a contract or a visit can never point at another organization's company.

Revision ID: 0008_maintenance_companies
Revises: 0007_branding_logos
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0008_maintenance_companies"
down_revision = "0007_branding_logos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_companies",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("name_ar", sa.String(255), nullable=False),
        sa.Column("name_en", sa.String(255), nullable=True),
        sa.Column("logo_url", sa.String(500), nullable=True),
        sa.Column("address", sa.String(500), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("contact_person", sa.String(255), nullable=True),
        sa.Column("commercial_register", sa.String(50), nullable=True),
        sa.Column("tax_number", sa.String(50), nullable=True),
        sa.Column("specialities", sa.String(500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "name_ar", name="uq_company_organization_name"),
        sa.UniqueConstraint("id", "organization_id", name="uq_company_id_organization"),
    )
    op.execute(
        "CREATE TRIGGER trg_maintenance_companies_updated_at BEFORE UPDATE ON maintenance_companies "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at();"
    )


def downgrade() -> None:
    op.drop_table("maintenance_companies")
