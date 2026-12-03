"""Migration test: an old 0001 database with raw contact data must be scrubbed
by 0002 before the list endpoint can filter on it."""

from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url


def test_legacy_0001_upgrade_scrubs_title_tags_and_summary():
    base = os.environ["TEST_DATABASE_URL"]
    url = make_url(base)
    dbname = f"clawhunt_mig_{uuid.uuid4().hex[:8]}"
    admin_dsn = url.set(
        drivername="postgresql", database="postgres"
    ).render_as_string(hide_password=False)
    target_url = url.set(database=dbname)
    target_dsn = target_url.set(
        drivername="postgresql"
    ).render_as_string(hide_password=False)

    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{dbname}"')

    original = os.environ["DATABASE_URL"]
    os.environ["DATABASE_URL"] = target_url.render_as_string(hide_password=False)
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", "migrations")

    try:
        command.upgrade(cfg, "0001_resource_list")

        with psycopg.connect(target_dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO enterprises "
                "(id, org_id, site_id, name, short_name, verified, industry_tags) "
                "VALUES (%s,%s,%s,%s,%s,true,'{}')",
                (
                    "11111111-1111-1111-1111-111111111111",
                    "00000000-0000-0000-0000-000000000001",
                    "00000000-0000-0000-0000-000000000002",
                    "旧库企业",
                    "旧库",
                ),
            )
            insert = (
                "INSERT INTO resources "
                "(id, org_id, site_id, type, category, title, description, tags, "
                " publisher_id, status, view_count, views_7d, published_at, expire_at) "
                "VALUES (%s,%s,%s,'supply','技术',%s,%s,%s,%s,'published',1,1,now(),"
                " now() + interval '30 days')"
            )
            conn.execute(
                insert,
                (
                    "22222222-2222-2222-2222-222222222222",
                    "00000000-0000-0000-0000-000000000001",
                    "00000000-0000-0000-0000-000000000002",
                    "园区招商 QQ 12345678",
                    "联系电话13800138000，欢迎咨询。",
                    ["技术", "QQ87654321"],
                    "11111111-1111-1111-1111-111111111111",
                ),
            )
            # Empty descriptions are legal in 0001; 0002 must still produce a
            # non-empty summary so the CHECK constraint does not abort.
            conn.execute(
                insert,
                (
                    "33333333-3333-3333-3333-333333333333",
                    "00000000-0000-0000-0000-000000000001",
                    "00000000-0000-0000-0000-000000000002",
                    "空描述资源",
                    "",
                    ["技术"],
                    "11111111-1111-1111-1111-111111111111",
                ),
            )

        command.upgrade(cfg, "head")

        with psycopg.connect(target_dsn) as conn:
            title, summary, tags = conn.execute(
                "SELECT title, summary_masked, tags FROM resources "
                "WHERE id = '22222222-2222-2222-2222-222222222222'"
            ).fetchone()
            placeholder = conn.execute(
                "SELECT summary_masked FROM resources "
                "WHERE id = '33333333-3333-3333-3333-333333333333'"
            ).fetchone()[0]
        assert "12345678" not in title and "1234" not in title
        assert "13800138000" not in summary and "138" not in summary
        assert all("87654321" not in tag for tag in tags)
        assert "[已隐藏]" in title and "[已隐藏]" in summary
        assert placeholder == "[暂无摘要]"
    finally:
        os.environ["DATABASE_URL"] = original
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s",
                (dbname,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
