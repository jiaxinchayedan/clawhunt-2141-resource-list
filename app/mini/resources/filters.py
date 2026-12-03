"""Filter parsing and SQL predicates for GET /api/mini/resources."""

from __future__ import annotations

import enum
import uuid
from dataclasses import dataclass, field

from sqlalchemy import Select, cast, or_
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.types import Text

from app.models import Enterprise, Resource


class Category(str, enum.Enum):
    CHANNEL = "渠道"
    CAPITAL = "资金"
    TECH = "技术"
    TALENT = "人才"
    VENUE = "场地"
    POLICY = "政策"
    SERVICE = "服务"
    OTHER = "其他"


class ResourceType(str, enum.Enum):
    SUPPLY = "supply"
    DEMAND = "demand"


class SortKey(str, enum.Enum):
    LATEST = "latest"
    HOT = "hot"
    MATCH = "match"


@dataclass(frozen=True)
class ResourceFilters:
    type: ResourceType | None = None
    categories: list[Category] = field(default_factory=list)
    industry_tags: list[str] = field(default_factory=list)
    street_codes: list[str] = field(default_factory=list)
    keyword: str | None = None
    enterprise_id: uuid.UUID | None = None


def apply_filters(stmt: Select, filters: ResourceFilters) -> Select:
    """Apply the six filters.

    Multi-select semantics follow the task text: category / industry_tags /
    street_codes are unions ("命中任一"), not intersections. Empty lists mean
    "not selected" and are ignored.
    """
    if filters.type is not None:
        stmt = stmt.where(Resource.type == filters.type.value)

    if filters.categories:
        stmt = stmt.where(Resource.category.in_([c.value for c in filters.categories]))

    if filters.industry_tags:
        # Array overlap: at least one selected tag is present.
        stmt = stmt.where(
            Resource.tags.op("&&")(cast(filters.industry_tags, ARRAY(Text)))
        )

    if filters.street_codes:
        stmt = stmt.where(Enterprise.street_code.in_(filters.street_codes))

    if filters.keyword:
        escaped = (
            filters.keyword.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        # Keyword matches title and the masked 60-character summary only. The
        # summary is already contact-masked, so keyword probing cannot reveal
        # characters that the response intentionally hides.
        stmt = stmt.where(
            or_(
                Resource.title.ilike(pattern, escape="\\"),
                Resource.summary_masked.ilike(pattern, escape="\\"),
            )
        )

    if filters.enterprise_id is not None:
        stmt = stmt.where(Resource.publisher_id == filters.enterprise_id)

    return stmt
