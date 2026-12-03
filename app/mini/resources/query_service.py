"""Resource query service.

``ResourceQueryService`` is the seam to the resource-matching module. This
delivery ships ``StubResourceQueryService`` backed by the stub tables created by
the Alembic migration. Replace the dependency in ``api.py`` with the real
service once the master table and its state machine are available; the method
signature and the returned row contract stay unchanged.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from app.mini.resources.cursor import encode_cursor
from app.mini.resources.filters import ResourceFilters
from app.mini.resources.visibility import apply_visibility
from app.models import Enterprise, Resource


@dataclass(frozen=True)
class ResourceRow:
    resource: Resource
    publisher: Enterprise
    overlap: int | None = None


class ResourceQueryService(Protocol):
    def list_resources(
        self,
        *,
        filters: ResourceFilters,
        sort: str,
        cursor,
        limit: int,
        member_tags: list[str] | None,
    ) -> tuple[list[ResourceRow], str | None, str]:
        """Return (rows, next_cursor, applied_sort)."""


class StubResourceQueryService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_resources(
        self,
        *,
        filters: ResourceFilters,
        sort: str,
        cursor,
        limit: int,
        member_tags: list[str] | None,
    ) -> tuple[list[ResourceRow], str | None, str]:
        applied_sort = sort
        if applied_sort == "match" and member_tags is None:
            # Guests and unverified members silently fall back to latest.
            applied_sort = "latest"

        overlap_expr: ColumnElement | None = None
        stmt: Select = select(Resource, Enterprise)
        if applied_sort == "match":
            overlap_expr = _overlap_expression(member_tags or [])
            stmt = stmt.add_columns(overlap_expr.label("overlap"))

        stmt = stmt.join(Enterprise, Resource.publisher_id == Enterprise.id)
        stmt = apply_visibility(stmt)
        stmt = _apply_filters(stmt, filters)

        if cursor is not None:
            stmt = stmt.where(
                _cursor_predicate(applied_sort, cursor, overlap_expr)
            )

        stmt = _apply_order(stmt, applied_sort, overlap_expr)
        stmt = stmt.limit(limit + 1)

        rows = self.db.execute(stmt).all()
        has_more = len(rows) > limit
        rows = rows[:limit]

        next_cursor = None
        if has_more and rows:
            last = rows[-1]
            resource = last[0]
            if applied_sort == "latest":
                next_cursor = encode_cursor(
                    sort="latest",
                    key=resource.published_at.isoformat(),
                    resource_id=resource.id,
                )
            elif applied_sort == "hot":
                next_cursor = encode_cursor(
                    sort="hot",
                    key=resource.view_count,
                    resource_id=resource.id,
                )
            else:
                next_cursor = encode_cursor(
                    sort="match",
                    key=int(last[2]),
                    published_at=resource.published_at,
                    resource_id=resource.id,
                )

        result = [
            ResourceRow(
                resource=row[0],
                publisher=row[1],
                overlap=int(row[2]) if applied_sort == "match" else None,
            )
            for row in rows
        ]
        return result, next_cursor, applied_sort


def _apply_filters(stmt: Select, filters: ResourceFilters) -> Select:
    from app.mini.resources.filters import apply_filters

    return apply_filters(stmt, filters)


def _overlap_expression(member_tags: list[str]) -> ColumnElement:
    """count of resource tags that also appear in the member's industry tags."""
    tag = func.unnest(Resource.tags).column_valued("tag")
    return select(func.count()).where(tag.in_(member_tags)).scalar_subquery()


def _cursor_predicate(sort: str, cursor, overlap_expr: ColumnElement | None):
    resource_id: uuid.UUID = cursor.resource_id
    if sort == "latest":
        key: datetime = cursor.key
        return or_(
            Resource.published_at < key,
            and_(Resource.published_at == key, Resource.id < resource_id),
        )
    if sort == "hot":
        key = int(cursor.key)
        return or_(
            Resource.view_count < key,
            and_(Resource.view_count == key, Resource.id < resource_id),
        )
    assert overlap_expr is not None and cursor.published_at is not None
    return or_(
        overlap_expr < int(cursor.key),
        and_(
            overlap_expr == int(cursor.key),
            or_(
                Resource.published_at < cursor.published_at,
                and_(
                    Resource.published_at == cursor.published_at,
                    Resource.id < resource_id,
                ),
            ),
        ),
    )


def _apply_order(stmt: Select, sort: str, overlap_expr: ColumnElement | None) -> Select:
    if sort == "latest":
        return stmt.order_by(Resource.published_at.desc(), Resource.id.desc())
    if sort == "hot":
        return stmt.order_by(Resource.view_count.desc(), Resource.id.desc())
    assert overlap_expr is not None
    return stmt.order_by(
        overlap_expr.desc(),
        Resource.published_at.desc(),
        Resource.id.desc(),
    )
