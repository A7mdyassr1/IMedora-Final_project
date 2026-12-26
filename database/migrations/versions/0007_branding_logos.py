"""Organization and hospital logos

`logo_url` holds an internal storage reference ("local:<key>"), like attachments.file_url: never a public
URL. NULL = no logo (documents then print the name).

Revision ID: 0007_branding_logos
Revises: 0006_phase6_hardening
Create Date: 2026-12-25
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_branding_logos"
down_revision = "0006_phase6_hardening"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("logo_url", sa.String(500), nullable=True))
    op.add_column("hospitals", sa.Column("logo_url", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("hospitals", "logo_url")
    op.drop_column("organizations", "logo_url")
