"""add masked summary, ordered partial indexes and summary trigram index

Revision ID: 0002_masked_summary
Revises: 0001_resource_list
Create Date: 2026-12-03

The first revision remains untouched so databases created from an earlier
commit can upgrade in place. Fresh installs run 0001 then 0002 in order.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.mini.resources.summary import build_summary, scrub_contacts

revision = "0002_masked_summary"
down_revision = "0001_resource_list"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "resources",
        sa.Column(
            "summary_masked",
            sa.Text(),
            nullable=False,
            server_default="",
        ),
    )
    # Backfill existing rows with the same masking rules used by the write
    # path. Titles and tags are scrubbed in place so filtering (which reads
    # these columns) cannot probe values that the response masks.
    bind = op.get_bind()
    update = sa.text(
        "UPDATE resources SET title = :title, summary_masked = :summary, "
        "tags = :tags WHERE id = :id"
    ).bindparams(sa.bindparam("tags", type_=postgresql.ARRAY(sa.Text())))
    rows = bind.execute(
        sa.text("SELECT id, title, description, tags FROM resources")
    ).mappings().all()
    for row in rows:
        bind.execute(
            update,
            {
                "id": row["id"],
                "title": scrub_contacts(row["title"]),
                "summary": build_summary(row["description"]) or "[暂无摘要]",
                "tags": [scrub_contacts(tag) for tag in (row["tags"] or [])],
            },
        )

    op.create_check_constraint(
        "ck_resources_summary_masked",
        "resources",
        "summary_masked <> '' AND length(summary_masked) <= 60",
    )

    op.execute("DROP INDEX IF EXISTS ix_resources_visibility_latest")
    op.execute("DROP INDEX IF EXISTS ix_resources_visibility_hot")
    op.execute("DROP INDEX IF EXISTS ix_resources_summary_trgm")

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
    op.execute(
        "CREATE INDEX ix_resources_summary_trgm ON resources "
        "USING gin (summary_masked gin_trgm_ops)"
    )


def downgrade() -> None:
    op.drop_constraint("ck_resources_summary_masked", "resources", type_="check")
    op.execute("DROP INDEX IF EXISTS ix_resources_summary_trgm")
    op.execute("DROP INDEX IF EXISTS ix_resources_visible_hot")
    op.execute("DROP INDEX IF EXISTS ix_resources_visible_latest")

    op.execute(
        "CREATE INDEX ix_resources_visibility_latest ON resources "
        "(status, expire_at, published_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_resources_visibility_hot ON resources "
        "(status, expire_at, views_7d DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX ix_resources_summary_trgm ON resources "
        "USING gin (left(description, 60) gin_trgm_ops)"
    )

    op.drop_column("resources", "summary_masked")
