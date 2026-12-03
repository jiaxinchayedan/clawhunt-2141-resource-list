"""Acceptance tests for GET /api/mini/resources.

Maps to the four customer criteria:
  1. six filters + three sorts
  2. unpublished / offline / expired / soft-deleted rows are excluded
  3. response never carries the full description or contact details
  4. (benchmark lives in scripts/bench_resources.py + docs/bench-report.md)
Plus pagination and parameter boundaries promised in the proposal.
"""

from __future__ import annotations

import base64
import json
import re
import uuid

from app.mini.resources.summary import build_summary, scrub_contacts

EXPECTED_ITEM_KEYS = {
    "id",
    "type",
    "category",
    "title",
    "summary",
    "tags",
    "cover_url",
    "publisher",
    "view_count",
    "published_at",
    "expire_at",
}
EXPECTED_PUBLISHER_KEYS = {
    "id",
    "short_name",
    "logo_url",
    "street_name",
    "verified",
}
PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
WECHAT = re.compile(r"(?:微信|wechat|wx)\s*[:：]?\s*[A-Za-z][-_A-Za-z0-9]{5,19}", re.I)


def rid(n: int) -> str:
    return str(uuid.UUID(int=1000 + n))


def ids(resp) -> list[str]:
    return [item["id"] for item in resp.json()["items"]]


def test_filter_type(client, seed):
    resp = client.get("/api/mini/resources", params={"type": "supply", "limit": 20})
    assert resp.status_code == 200
    assert {i["type"] for i in resp.json()["items"]} == {"supply"}
    assert set(ids(resp)) == {rid(i) for i in (1, 3, 4, 6, 8, 10, 12, 17)}


def test_filter_category(client, seed):
    resp = client.get("/api/mini/resources", params={"category": "资金", "limit": 20})
    assert set(ids(resp)) == {rid(2), rid(10)}


def test_filter_industry_tags(client, seed):
    resp = client.get("/api/mini/resources", params={"industry_tags": "人才", "limit": 20})
    assert set(ids(resp)) == {rid(1), rid(5), rid(12)}


def test_filter_street_codes(client, seed):
    resp = client.get(
        "/api/mini/resources",
        params={"street_codes": seed["enterprises"]["e2"].street_code, "limit": 20},
    )
    assert set(ids(resp)) == {rid(2), rid(10)}


def test_filter_keyword(client, seed):
    resp = client.get("/api/mini/resources", params={"keyword": "质检", "limit": 20})
    assert set(ids(resp)) == {rid(1), rid(9)}


def test_filter_enterprise(client, seed):
    resp = client.get(
        "/api/mini/resources",
        params={"enterprise_id": str(seed["enterprises"]["e3"].id), "limit": 20},
    )
    assert set(ids(resp)) == {rid(1), rid(5), rid(12)}


def test_filter_combined(client, seed):
    resp = client.get(
        "/api/mini/resources", params={"type": "demand", "category": "资金", "limit": 20}
    )
    assert set(ids(resp)) == {rid(2)}


def test_sort_latest(client, seed):
    resp = client.get("/api/mini/resources", params={"sort": "latest", "limit": 3})
    assert ids(resp) == [rid(1), rid(2), rid(3)]


def test_sort_hot(client, seed):
    # r2 has 300 total views but only 10 in the last 7 days; hot must not rank it second.
    resp = client.get("/api/mini/resources", params={"sort": "hot", "limit": 3})
    assert ids(resp) == [rid(4), rid(3), rid(7)]


def test_sort_match(client, seed):
    headers = seed["member_headers"]["verified_e3"]
    resp = client.get(
        "/api/mini/resources", params={"sort": "match", "limit": 4}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["meta"]["sort_applied"] == "match"
    assert ids(resp) == [rid(1), rid(5), rid(9), rid(12)]


def test_sort_match_fallback(client, seed):
    # guest asking for match falls back to latest
    resp = client.get("/api/mini/resources", params={"sort": "match", "limit": 3})
    assert resp.json()["meta"]["sort_requested"] == "match"
    assert resp.json()["meta"]["sort_applied"] == "latest"
    assert ids(resp) == [rid(1), rid(2), rid(3)]

    # unverified member also falls back to latest
    headers = seed["member_headers"]["unverified_e3"]
    resp = client.get(
        "/api/mini/resources", params={"sort": "match", "limit": 3}, headers=headers
    )
    assert resp.json()["meta"]["sort_applied"] == "latest"

    # verified member whose enterprise has no tags: match applies, all scores 0
    headers = seed["member_headers"]["verified_no_tags"]
    resp = client.get(
        "/api/mini/resources", params={"sort": "match", "limit": 3}, headers=headers
    )
    assert resp.json()["meta"]["sort_applied"] == "match"
    assert ids(resp) == [rid(1), rid(2), rid(3)]

    # verified member without an enterprise: fallback to latest
    headers = seed["member_headers"]["verified_no_ent"]
    resp = client.get(
        "/api/mini/resources", params={"sort": "match", "limit": 3}, headers=headers
    )
    assert resp.json()["meta"]["sort_applied"] == "latest"


def test_excludes_unpublished_expired_deleted(client, seed):
    resp = client.get("/api/mini/resources", params={"limit": 20})
    assert resp.status_code == 200
    returned = set(ids(resp))
    assert len(returned) == 13
    for hidden in (13, 14, 15, 16):
        assert rid(hidden) not in returned, f"r{hidden} must not be listed"
    assert rid(17) in returned, "resource expiring in the future must be listed"


def test_multi_select_union(client, seed):
    # category union: 资金 = r2/r10, 技术 = r1/r9
    resp = client.get(
        "/api/mini/resources",
        params=[("category", "资金"), ("category", "技术"), ("limit", "20")],
    )
    assert set(ids(resp)) == {rid(1), rid(2), rid(9), rid(10)}

    # industry_tags union: 人才 = r1/r5/r12, 政策 = r4/r6
    resp = client.get(
        "/api/mini/resources",
        params=[("industry_tags", "人才"), ("industry_tags", "政策"), ("limit", "20")],
    )
    assert set(ids(resp)) == {rid(1), rid(4), rid(5), rid(6), rid(12)}

    # street_codes union: e2 (r2/r10) + e5 (r4/r6/r17)
    codes = [
        seed["enterprises"]["e2"].street_code,
        seed["enterprises"]["e5"].street_code,
    ]
    resp = client.get(
        "/api/mini/resources",
        params=[("street_codes", code) for code in codes] + [("limit", "20")],
    )
    assert set(ids(resp)) == {rid(2), rid(4), rid(6), rid(10), rid(17)}


def test_response_field_whitelist(client, seed):
    resp = client.get("/api/mini/resources", params={"limit": 20})
    body = resp.text
    items = resp.json()["items"]
    assert items, "whitelist assertions must not pass on an empty list"
    by_id = {item["id"]: item for item in items}
    assert "12345678" not in by_id[rid(8)]["title"]
    assert all("87654321" not in tag for tag in by_id[rid(11)]["tags"])
    for item in items:
        assert set(item.keys()) == EXPECTED_ITEM_KEYS
        assert set(item["publisher"].keys()) == EXPECTED_PUBLISHER_KEYS
        assert len(item["summary"]) <= 60
        assert "�" not in item["summary"]
        assert "description" not in item
        assert not any(
            bad in key.lower()
            for key in item
            for bad in ("phone", "contact", "wechat", "email", "mobile")
        )
    assert "13800138000" not in body
    assert "138-0013-8001" not in body
    assert "TAILMARKER_NOT_IN_RESPONSE" not in body
    assert not PHONE.search(body)
    assert not EMAIL.search(body)
    assert not WECHAT.search(body)


def test_member_header_requires_valid_signature(client, seed):
    member_id = seed["member_headers"]["verified_e3"]["X-Member-Id"]
    for headers in (
        {"X-Member-Id": member_id},
        {"X-Member-Id": member_id, "X-Member-Signature": "0" * 64},
        {"X-Member-Id": member_id, "X-Member-Signature": "forged"},
    ):
        resp = client.get(
            "/api/mini/resources", params={"sort": "match"}, headers=headers
        )
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "INVALID_MEMBER"


def test_page_size_bounds(client, seed):
    resp = client.get("/api/mini/resources")
    assert len(resp.json()["items"]) == 10

    resp = client.get("/api/mini/resources", params={"limit": 20})
    assert len(resp.json()["items"]) == 13

    for bad_limit in (0, 21, -1):
        resp = client.get("/api/mini/resources", params={"limit": bad_limit})
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cursor_pagination_stable(client, seed):
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        params = {"sort": "latest", "limit": 5}
        if cursor:
            params["cursor"] = cursor
        resp = client.get("/api/mini/resources", params=params)
        assert resp.status_code == 200
        payload = resp.json()
        seen.extend(item["id"] for item in payload["items"])
        pages += 1
        cursor = payload["next_cursor"]
        if cursor is None:
            break
        assert pages < 10

    assert pages == 3
    assert seen == [rid(i) for i in range(1, 13)] + [rid(17)]
    assert len(seen) == len(set(seen)) == 13

    # match sort pages through the same stable order
    headers = seed["member_headers"]["verified_e3"]
    seen = []
    cursor = None
    while True:
        params = {"sort": "match", "limit": 2}
        if cursor:
            params["cursor"] = cursor
        resp = client.get("/api/mini/resources", params=params, headers=headers)
        payload = resp.json()
        seen.extend(item["id"] for item in payload["items"])
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert seen == [rid(i) for i in (1, 5, 9, 12, 2, 3, 4, 6, 7, 8, 10, 11, 17)]

    # guest sort=match falls back to latest; the returned cursor must keep working
    resp = client.get("/api/mini/resources", params={"sort": "match", "limit": 5})
    payload = resp.json()
    assert payload["meta"]["sort_applied"] == "latest"
    cursor = payload["next_cursor"]
    assert cursor
    resp = client.get(
        "/api/mini/resources",
        params={"sort": "match", "limit": 5, "cursor": cursor},
    )
    assert resp.status_code == 200
    assert ids(resp) == [rid(i) for i in (6, 7, 8, 9, 10)]

    # hot cursor pages by rolling 7-day views, not total views
    seen = []
    cursor = None
    while True:
        params = {"sort": "hot", "limit": 5}
        if cursor:
            params["cursor"] = cursor
        payload = client.get("/api/mini/resources", params=params).json()
        seen.extend(item["id"] for item in payload["items"])
        cursor = payload["next_cursor"]
        if cursor is None:
            break
    assert seen == [rid(i) for i in (4, 3, 7, 9, 1, 5, 17, 10, 12, 6, 11, 8, 2)]


def test_cursor_sort_mismatch(client, seed):
    resp = client.get("/api/mini/resources", params={"sort": "latest", "limit": 2})
    cursor = resp.json()["next_cursor"]
    assert cursor

    resp = client.get(
        "/api/mini/resources", params={"sort": "hot", "limit": 2, "cursor": cursor}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "CURSOR_SORT_MISMATCH"

    resp = client.get(
        "/api/mini/resources", params={"sort": "latest", "limit": 2, "cursor": "not-base64!"}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_CURSOR"

    # Structurally valid JSON but wrong key type / uuid must be rejected, not
    # interpolated into SQL.
    for payload in (
        {"s": "latest", "k": "not-a-date", "p": None, "i": rid(1)},
        {"s": "latest", "k": "2026-01-01T00:00:00+00:00", "p": None, "i": "../../etc"},
        {"s": "unknown", "k": "x", "p": None, "i": rid(1)},
    ):
        token = base64.urlsafe_b64encode(
            json.dumps(payload).encode("utf-8")
        ).decode("ascii").rstrip("=")
        resp = client.get(
            "/api/mini/resources", params={"sort": "latest", "limit": 2, "cursor": token}
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] in {"INVALID_CURSOR", "CURSOR_SORT_MISMATCH"}


def test_parameter_validation(client, seed):
    cases = [
        {"keyword": "质"},                       # 1 char
        {"keyword": "字" * 31},                  # 31 chars
        {"industry_tags": [f"标签{i}" for i in range(6)]},
        {"street_codes": [f"9902030{i:02d}" for i in range(11)]},
        {"category": "不存在"},
        {"enterprise_id": "not-a-uuid"},
        {"limit": "abc"},
    ]
    for params in cases:
        resp = client.get("/api/mini/resources", params=params)
        assert resp.status_code == 422, params
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR", params

    # Repeated values are deduplicated, so a long repeated list stays valid and
    # cannot inflate the SQL IN list.
    resp = client.get(
        "/api/mini/resources",
        params=[("category", "资金")] * 30 + [("limit", "20")],
    )
    assert resp.status_code == 200
    assert set(ids(resp)) == {rid(2), rid(10)}

    resp = client.get(
        "/api/mini/resources",
        params=[("industry_tags", "人才")] * 20 + [("limit", "20")],
    )
    assert resp.status_code == 200
    assert set(ids(resp)) == {rid(1), rid(5), rid(12)}

    # Oversized cursors are rejected before decoding.
    resp = client.get(
        "/api/mini/resources", params={"cursor": "a" * 2000, "limit": 5}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_CURSOR"


def test_keyword_matches_title_and_summary(client, seed):
    resp = client.get("/api/mini/resources", params={"keyword": "基金", "limit": 20})
    assert set(ids(resp)) == {rid(2)}  # title hit

    resp = client.get("/api/mini/resources", params={"keyword": "嵌入式", "limit": 20})
    assert set(ids(resp)) == {rid(5)}  # summary hit (within first 60 chars)

    # A term that only appears after character 60 must NOT match.
    resp = client.get("/api/mini/resources", params={"keyword": "隐藏词", "limit": 20})
    assert resp.json()["items"] == []

    # Summary-only hit: "政策解读" is not in r6 title but is in its 60-char summary.
    resp = client.get("/api/mini/resources", params={"keyword": "政策解读", "limit": 20})
    assert set(ids(resp)) == {rid(6)}

    # Title-only hit: "品牌" is only in r4 title.
    resp = client.get("/api/mini/resources", params={"keyword": "品牌", "limit": 20})
    assert set(ids(resp)) == {rid(4)}

    # Masked contact details must not be probeable through keyword matching,
    # neither in the summary nor in the title/tags shown as [已隐藏].
    for probe in ("13800138000", "1234", "12345678", "138"):
        resp = client.get(
            "/api/mini/resources", params={"keyword": probe, "limit": 20}
        )
        assert resp.json()["items"] == [], probe
    resp = client.get(
        "/api/mini/resources", params={"industry_tags": "QQ87654321", "limit": 20}
    )
    assert resp.json()["items"] == []


def test_contact_scrubbing_covers_formatted_numbers_and_qq():
    for raw in (
        "联系电话138-0013-8001",
        "手机 138 0013 8001",
        "QQ 12345678",
        "微信：abc_12345",
        "a.b@example.com",
        "备用 13900139000",
        "138.0013.8000",
        "138_0013_8000",
        "QQ：123 456 78",
        "V：abc12345",
    ):
        masked = scrub_contacts(raw)
        assert "[已隐藏]" in masked, raw
        assert not re.search(r"\d", masked.replace("[已隐藏]", "")), raw
    assert len(build_summary("长" * 100)) == 60


def test_keyword_wildcards_are_escaped(client, seed):
    # "%"/"_" must be treated as literals, not as LIKE wildcards.
    for keyword in ("%%", "__", "资%"):
        resp = client.get(
            "/api/mini/resources", params={"keyword": keyword, "limit": 20}
        )
        assert resp.status_code == 200
        assert resp.json()["items"] == [], keyword
