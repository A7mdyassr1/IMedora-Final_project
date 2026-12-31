"""Issued reports: the number, who asked, and which filters were used

The printed file is not kept: it can be issued again (with a new number). The number is unique and never reused;
a report that failed while it was drawn can leave a gap.

Revision ID: 0010_issued_reports
Revises: 0009_maintenance_contracts
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0010_issued_reports"
down_revision = "0009_maintenance_contracts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE issued_report_number_seq")
    op.create_table(
        "issued_reports",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("report_number", sa.String(30), nullable=False),
        sa.Column("report_type", sa.String(50), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("file_format", sa.String(10), nullable=False),
        sa.Column("filters", pg.JSONB(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("created_by", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("report_number", name="uq_issued_report_number"),
        sa.CheckConstraint("language IN ('ar', 'en')", name="ck_issued_report_language"),
        sa.CheckConstraint("file_format IN ('pdf', 'xlsx')", name="ck_issued_report_format"),
        sa.CheckConstraint("row_count >= 0", name="ck_issued_report_rows"),
    )
    op.create_index("ix_issued_reports_organization_created", "issued_reports", ["organization_id", "created_at"])


def downgrade() -> None:
    op.drop_table("issued_reports")
    op.execute("DROP SEQUENCE issued_report_number_seq")
