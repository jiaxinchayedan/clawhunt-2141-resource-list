"""SQLAlchemy 2.0 models.

The resource master table and its state machine belong to the resource-matching
module. This delivery ships a stub table with the agreed field contract so the
endpoint can be run and verified standalone; see README "对接点".
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Enterprise(Base, TimestampMixin):
    __tablename__ = "enterprises"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    short_name: Mapped[str] = mapped_column(String(60), nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    street_code: Mapped[str | None] = mapped_column(String(20))
    street_name: Mapped[str | None] = mapped_column(String(80))
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    industry_tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list
    )


class Member(Base, TimestampMixin):
    __tablename__ = "members"

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    enterprise_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("enterprises.id")
    )
    display_name: Mapped[str] = mapped_column(String(60), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Resource(Base, TimestampMixin):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("type IN ('supply', 'demand')", name="ck_resources_type"),
        CheckConstraint(
            "status IN ('published', 'pending_review', 'offline')",
            name="ck_resources_status",
        ),
        CheckConstraint(
            "summary_masked <> '' AND length(summary_masked) <= 60",
            name="ck_resources_summary_masked",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))

    type: Mapped[str] = mapped_column(String(10), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    # Pre-computed, contact-masked 60-character excerpt maintained by the
    # resource module; list filtering and display both read this field so the
    # keyword parameter cannot be used to probe masked contact details.
    summary_masked: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    cover_url: Mapped[str | None] = mapped_column(String(500))
    publisher_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("enterprises.id"), nullable=False
    )

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="published")
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Rolling 7-day view count maintained by the resource module's statistics
    # job; this endpoint only reads it for the "hot" sort.
    views_7d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expire_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
