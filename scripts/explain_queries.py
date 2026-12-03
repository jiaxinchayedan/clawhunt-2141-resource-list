"""Print EXPLAIN plans for the four query shapes.

Usage::

    DATABASE_URL=... python scripts/explain_queries.py > docs/explain.txt

The first plan for each shape is the planner's default choice. The second sets
``enable_seqscan=off`` so the available index path is visible even on a small
2,000-row table, where PostgreSQL may legitimately prefer a sequential scan.
"""

from __future__ import annotations

import os

import psycopg

VISIBILITY = (
    "r.status = 'published' AND r.expire_at > now() AND r.deleted_at IS NULL"
)

QUERIES = {
    "latest": f"""
        SELECT r.id FROM resources r JOIN enterprises e ON e.id = r.publisher_id
        WHERE {VISIBILITY}
        ORDER BY r.published_at DESC, r.id DESC LIMIT 21
    """,
    "hot": f"""
        SELECT r.id FROM resources r JOIN enterprises e ON e.id = r.publisher_id
        WHERE {VISIBILITY}
        ORDER BY r.views_7d DESC, r.id DESC LIMIT 21
    """,
    "keyword": f"""
        SELECT r.id FROM resources r JOIN enterprises e ON e.id = r.publisher_id
        WHERE {VISIBILITY}
          AND (r.title ILIKE '%质检%' OR left(r.description, 60) ILIKE '%质检%')
        ORDER BY r.published_at DESC, r.id DESC LIMIT 21
    """,
    "keyword_title_trgm": """
        SELECT id FROM resources WHERE title ILIKE '%资源 0001%'
    """,
    "match": f"""
        SELECT r.id,
               (SELECT count(*) FROM unnest(r.tags) AS tag
                 WHERE tag IN ('技术', '人才')) AS overlap
        FROM resources r JOIN enterprises e ON e.id = r.publisher_id
        WHERE {VISIBILITY}
        ORDER BY overlap DESC, r.published_at DESC, r.id DESC LIMIT 21
    """,
}


def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL is not set")
    dsn = dsn.replace("postgresql+psycopg://", "postgresql://")

    with psycopg.connect(dsn, autocommit=True) as conn:
        for name, sql in QUERIES.items():
            for mode, preamble in (
                ("default", ""),
                ("enable_seqscan=off", "SET enable_seqscan = off;"),
            ):
                print(f"=== {name} ({mode}) ===")
                if preamble:
                    conn.execute(preamble)
                rows = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}").fetchall()
                for row in rows:
                    print(row[0])
                conn.execute("RESET enable_seqscan")
                print()


if __name__ == "__main__":
    main()
