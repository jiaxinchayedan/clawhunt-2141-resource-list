"""Response models. The explicit field list is the response whitelist."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class PublisherBrief(BaseModel):
    id: uuid.UUID
    short_name: str
    logo_url: str | None
    street_name: str | None
    verified: bool


class ResourceListItem(BaseModel):
    id: uuid.UUID
    type: str
    category: str
    title: str
    summary: str
    tags: list[str]
    cover_url: str | None
    publisher: PublisherBrief
    view_count: int
    published_at: datetime
    expire_at: datetime


class ResourceListMeta(BaseModel):
    sort_requested: str
    sort_applied: str
    limit: int
    count: int


class ResourceListResponse(BaseModel):
    items: list[ResourceListItem]
    next_cursor: str | None
    meta: ResourceListMeta
