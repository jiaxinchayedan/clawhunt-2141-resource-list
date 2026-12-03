"""resource hall list: stub tables, visibility indexes and trigram indexes

Revision ID: 0001_resource_list
Revises:
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_resource_list"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "enterprises",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("short_name", sa.String(length=60), nullable=False),
        sa.Column("logo_url", sa.String(length=500), nullable=True),
        sa.Column("street_code", sa.String(length=20), nullable=True),
        sa.Column("street_name", sa.String(length=80), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "industry_tags",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "enterprise_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("enterprises.id"),
            nullable=True,
        ),
        sa.Column("display_name", sa.String(length=60), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "resources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("type", sa.String(length=10), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("summary_masked", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("cover_url", sa.String(length=500), nullable=True),
        sa.Column(
            "publisher_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("enterprises.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="published"),
        sa.Column("view_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("views_7d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("type IN ('supply', 'demand')", name="ck_resources_type"),
        sa.CheckConstraint(
            "status IN ('published', 'pending_review', 'offline')",
            name="ck_resources_status",
        ),
    )

    # Ordered visibility paths: `expire_at > now()` stays a residual filter so
    # the index can serve ORDER BY without a full sort as the table grows.
    op.execute(
        "CREATE INDEX ix_resources_visible_latest ON resources "
        "(published_at DESC, id DESC) "
        "WHERE status = 'published' AND deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX ix_resources_visible_hot ON resources "
        "(views_7d DESC, id DESC) "
        "WHERE status = 'published' AND deleted_at IS NULL"
    )
    op.execute("CREATE INDEX ix_resources_type_category ON resources (type, category)")
    op.execute("CREATE INDEX ix_resources_publisher ON resources (publisher_id)")
    op.execute("CREATE INDEX ix_enterprises_street ON enterprises (street_code)")

    # Keyword search: ILIKE '%kw%' accelerated by pg_trgm GIN indexes.
    op.execute(
        "CREATE INDEX ix_resources_title_trgm ON resources USING gin (title gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX ix_resources_summary_trgm ON resources "
        "USING gin (summary_masked gin_trgm_ops)"
    )
    # Tag overlap for industry_tags and match sort.
    op.execute("CREATE INDEX ix_resources_tags_gin ON resources USING gin (tags)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_resources_tags_gin")
    op.execute("DROP INDEX IF EXISTS ix_resources_summary_trgm")
    op.execute("DROP INDEX IF EXISTS ix_resources_title_trgm")
    op.execute("DROP INDEX IF EXISTS ix_enterprises_street")
    op.execute("DROP INDEX IF EXISTS ix_resources_publisher")
    op.execute("DROP INDEX IF EXISTS ix_resources_type_category")
    op.execute("DROP INDEX IF EXISTS ix_resources_visible_hot")
    op.execute("DROP INDEX IF EXISTS ix_resources_visible_latest")
    op.drop_table("resources")
    op.drop_table("members")
    op.drop_table("enterprises")
    # pg_trgm may be shared by other modules; intentionally not dropped.
