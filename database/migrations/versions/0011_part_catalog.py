"""Spare parts catalog: English name, category, manufacturer, archive, compatible device models, photos

The catalog stays global (0003). `parts.name` keeps the main (Arabic) name. A part's photos live in the private
storage like every other picture; the row keeps the reference. A part has at most one main photo.

Revision ID: 0011_part_catalog
Revises: 0010_issued_reports
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = "0011_part_catalog"
down_revision = "0010_issued_reports"
branch_labels = None
depends_on = None

CATEGORIES = ("battery", "cable", "consumable", "display", "electronic", "filter", "mechanical", "power", "sensor",
              "tubing", "other")


def _id():
    return sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _created():
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"))


def upgrade() -> None:
    op.add_column("parts", sa.Column("name_en", sa.String(255), nullable=True))
    op.add_column("parts", sa.Column("category", sa.String(30), nullable=False, server_default=sa.text("'other'")))
    op.add_column("parts", sa.Column("manufacturer_id", pg.UUID(as_uuid=True), nullable=True))
    op.add_column("parts", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.create_foreign_key("parts_manufacturer_id_fkey", "parts", "manufacturers", ["manufacturer_id"], ["id"],
                          ondelete="RESTRICT")
    op.create_check_constraint("ck_part_category", "parts", "category IN (%s)" % ", ".join(f"'{c}'" for c in CATEGORIES))
    op.create_index("ix_parts_manufacturer_id", "parts", ["manufacturer_id"])

    op.create_table(
        "part_device_models",
        _id(),
        sa.Column("part_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("device_model_id", pg.UUID(as_uuid=True), nullable=False),
        _created(),
        sa.ForeignKeyConstraint(["part_id"], ["parts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_model_id"], ["device_models.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("part_id", "device_model_id", name="uq_part_device_model"),
    )
    op.create_index("ix_part_device_models_device_model_id", "part_device_models", ["device_model_id"])

    op.create_table(
        "part_photos",
        _id(),
        sa.Column("part_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("file_url", sa.String(500), nullable=False),
        sa.Column("is_main", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        _created(),
        sa.ForeignKeyConstraint(["part_id"], ["parts.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_part_photos_part_id", "part_photos", ["part_id"])
    op.create_index("uq_part_main_photo", "part_photos", ["part_id"], unique=True, postgresql_where=sa.text("is_main"))


def downgrade() -> None:
    op.drop_table("part_photos")
    op.drop_table("part_device_models")
    op.drop_index("ix_parts_manufacturer_id", table_name="parts")
    op.drop_constraint("ck_part_category", "parts", type_="check")
    op.drop_constraint("parts_manufacturer_id_fkey", "parts", type_="foreignkey")
    for column in ("is_active", "manufacturer_id", "category", "name_en"):
        op.drop_column("parts", column)
