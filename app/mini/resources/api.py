"""GET /api/mini/resources — resource-hall list for the WeChat mini program."""

from __future__ import annotations

import hashlib
import hmac
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import ApiError
from app.mini.resources.cursor import CursorError, decode_cursor
from app.mini.resources.filters import Category, ResourceFilters, ResourceType, SortKey
from app.mini.resources.schemas import (
    PublisherBrief,
    ResourceListItem,
    ResourceListMeta,
    ResourceListResponse,
)
from app.mini.resources.summary import build_summary, scrub_contacts
from app.mini.resources.query_service import (
    ResourceQueryService,
    StubResourceQueryService,
)
from app.models import Enterprise, Member

router = APIRouter(prefix="/api/mini", tags=["mini-resources"])


def get_member(
    db: Annotated[Session, Depends(get_db)],
    x_member_id: Annotated[str | None, Header(alias="X-Member-Id")] = None,
    x_member_signature: Annotated[str | None, Header(alias="X-Member-Signature")] = None,
) -> Member | None:
    """Resolve the caller.

    No header means guest traffic. A member header must be accompanied by an
    HMAC-SHA256 signature issued by the gateway; this stub deliberately refuses
    unsigned or forged member ids. In production the same two headers are
    replaced by the unified IAM middleware.
    """
    if not x_member_id:
        return None
    if not settings.member_auth_secret:
        raise ApiError(503, "AUTH_NOT_CONFIGURED", "会员认证密钥未配置")
    expected = hmac.new(
        settings.member_auth_secret.encode("utf-8"),
        x_member_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    # Reject malformed signatures before comparison: compare_digest raises on
    # non-ASCII strings, and only lowercase hex is a valid signature here.
    if not x_member_signature or not re.fullmatch(r"[0-9a-f]{64}", x_member_signature):
        raise ApiError(401, "INVALID_MEMBER", "会员签名无效")
    if not hmac.compare_digest(expected, x_member_signature):
        raise ApiError(401, "INVALID_MEMBER", "会员签名无效")
    try:
        member_id = uuid.UUID(x_member_id)
    except ValueError as exc:
        raise ApiError(401, "INVALID_MEMBER", "会员标识无效") from exc
    member = db.get(Member, member_id)
    if member is None:
        raise ApiError(401, "INVALID_MEMBER", "会员不存在")
    return member


def get_query_service(db: Annotated[Session, Depends(get_db)]) -> ResourceQueryService:
    # Swap point: return the resource-matching module's implementation here.
    return StubResourceQueryService(db)


@router.get("/resources", response_model=ResourceListResponse)
def list_resources(
    query: Annotated[ResourceQueryService, Depends(get_query_service)],
    db: Annotated[Session, Depends(get_db)],
    member: Annotated[Member | None, Depends(get_member)],
    type: Annotated[ResourceType | None, Query()] = None,
    category: Annotated[list[Category] | None, Query()] = None,
    industry_tags: Annotated[list[str] | None, Query()] = None,
    street_codes: Annotated[list[str] | None, Query()] = None,
    keyword: Annotated[str | None, Query()] = None,
    enterprise_id: Annotated[uuid.UUID | None, Query()] = None,
    sort: Annotated[SortKey, Query()] = SortKey.LATEST,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> ResourceListResponse:
    # Deduplicate first so repeated values cannot grow the SQL IN list without
    # bound; then enforce the documented cardinality limits.
    categories = list(dict.fromkeys(category or []))
    tags = list(dict.fromkeys(t for t in (industry_tags or []) if t))
    streets = list(dict.fromkeys(s for s in (street_codes or []) if s))

    if len(categories) > 8:
        raise ApiError(422, "VALIDATION_ERROR", "category 最多 8 个")
    if len(tags) > 5:
        raise ApiError(422, "VALIDATION_ERROR", "industry_tags 最多 5 个")
    if len(streets) > 10:
        raise ApiError(422, "VALIDATION_ERROR", "street_codes 最多 10 个")

    if keyword is not None:
        keyword = keyword.strip()
        if not 2 <= len(keyword) <= 30:
            raise ApiError(422, "VALIDATION_ERROR", "keyword 长度必须为 2–30 字")

    filters = ResourceFilters(
        type=type,
        categories=categories,
        industry_tags=tags,
        street_codes=streets,
        keyword=keyword or None,
        enterprise_id=enterprise_id,
    )

    member_tags: list[str] | None = None
    if member is not None and member.verified and member.enterprise_id is not None:
        enterprise = db.get(Enterprise, member.enterprise_id)
        if enterprise is not None:
            member_tags = list(enterprise.industry_tags or [])

    # Guests / unverified members are served as "latest"; a cursor returned by
    # that fallback must still be accepted when they keep sort=match.
    cursor_sort = sort.value
    if sort is SortKey.MATCH and member_tags is None:
        cursor_sort = SortKey.LATEST.value

    decoded = None
    if cursor:
        if len(cursor) > 1024:
            raise ApiError(400, "INVALID_CURSOR", "游标长度超出限制")
        try:
            decoded = decode_cursor(cursor, cursor_sort)
        except CursorError as exc:
            raise ApiError(400, exc.code, exc.message) from exc

    rows, next_cursor, applied_sort = query.list_resources(
        filters=filters,
        sort=sort.value,
        cursor=decoded,
        limit=limit,
        member_tags=member_tags,
    )

    items = [
        ResourceListItem(
            id=row.resource.id,
            type=row.resource.type,
            category=row.resource.category,
            title=scrub_contacts(row.resource.title),
            summary=scrub_contacts(row.resource.summary_masked)[:60]
            or build_summary(row.resource.description),
            tags=[scrub_contacts(tag) for tag in (row.resource.tags or [])],
            cover_url=row.resource.cover_url,
            publisher=PublisherBrief(
                id=row.publisher.id,
                short_name=row.publisher.short_name,
                logo_url=row.publisher.logo_url,
                street_name=row.publisher.street_name,
                verified=row.publisher.verified,
            ),
            view_count=row.resource.view_count,
            published_at=row.resource.published_at,
            expire_at=row.resource.expire_at,
        )
        for row in rows
    ]

    return ResourceListResponse(
        items=items,
        next_cursor=next_cursor,
        meta=ResourceListMeta(
            sort_requested=sort.value,
            sort_applied=applied_sort,
            limit=limit,
            count=len(items),
        ),
    )
