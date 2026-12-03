"""Opaque composite cursors.

Payload (JSON, base64url without padding)::

    {"s": "latest"|"hot"|"match", "k": <sort key>, "p": <published_at ISO|null>,
     "i": "<resource uuid>"}

``k`` is the ISO-8601 ``published_at`` for ``latest``, ``view_count`` for
``hot`` and the tag-overlap count for ``match``. ``p`` is only used by
``match`` as the tie-breaker after overlap.
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone


class CursorError(ValueError):
    """Raised when a cursor is malformed or does not match the requested sort."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Cursor:
    sort: str
    key: str | int
    published_at: datetime | None
    resource_id: uuid.UUID


def encode_cursor(*, sort: str, key: str | int, resource_id: uuid.UUID,
                  published_at: datetime | None = None) -> str:
    payload = {
        "s": sort,
        "k": key,
        "p": published_at.isoformat() if published_at else None,
        "i": str(resource_id),
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(token: str, expected_sort: str) -> Cursor:
    try:
        padded = token + "=" * (-len(token) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise CursorError("INVALID_CURSOR", "游标格式无效") from exc

    if not isinstance(payload, dict) or payload.get("s") != expected_sort:
        raise CursorError(
            "CURSOR_SORT_MISMATCH",
            "游标与本次 sort 不一致，请从第一页重新查询",
        )

    try:
        resource_id = uuid.UUID(str(payload["i"]))
    except (KeyError, ValueError) as exc:
        raise CursorError("INVALID_CURSOR", "游标缺少有效的资源 ID") from exc

    sort = expected_sort
    key = payload.get("k")
    published_at = None

    if sort == "latest":
        if not isinstance(key, str):
            raise CursorError("INVALID_CURSOR", "游标缺少有效的时间键")
        try:
            key = datetime.fromisoformat(key)
        except ValueError as exc:
            raise CursorError("INVALID_CURSOR", "游标时间格式无效") from exc
        if key.tzinfo is None:
            key = key.replace(tzinfo=timezone.utc)
    else:
        if not isinstance(key, int):
            raise CursorError("INVALID_CURSOR", "游标缺少有效的数值键")
        if sort == "match":
            raw_p = payload.get("p")
            if not isinstance(raw_p, str):
                raise CursorError("INVALID_CURSOR", "游标缺少 match 的次序键")
            try:
                published_at = datetime.fromisoformat(raw_p)
            except ValueError as exc:
                raise CursorError("INVALID_CURSOR", "游标时间格式无效") from exc
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)

    return Cursor(sort=sort, key=key, published_at=published_at, resource_id=resource_id)
