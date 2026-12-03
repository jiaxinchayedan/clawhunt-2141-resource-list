"""Single source of truth for resource visibility.

Every list/count/benchmark query must pass through :func:`apply_visibility`.
Boundary: ``expire_at == now()`` is treated as expired (strict ``>``).
"""

from __future__ import annotations

from sqlalchemy import Select, func

from app.models import Resource


def apply_visibility(stmt: Select) -> Select:
    return stmt.where(
        Resource.status == "published",
        Resource.expire_at > func.now(),
        Resource.deleted_at.is_(None),
    )
