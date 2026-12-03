"""Test fixtures: real PostgreSQL 16 schema, deterministic fictional data."""

from __future__ import annotations

import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

# Must be set before importing app modules.
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("TEST_DATABASE_URL", TEST_DATABASE_URL)
os.environ.setdefault("MEMBER_AUTH_SECRET", "test-member-secret")

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.mini.resources.summary import build_summary, scrub_contacts  # noqa: E402
from app.models import Base, Enterprise, Member, Resource  # noqa: E402

NOW = datetime.now(timezone.utc)
BASE = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
ORG = uuid.UUID(int=1)
SITE = uuid.UUID(int=2)


def _ensure_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin_url = url.set(drivername="postgresql", database="postgres")
    with psycopg.connect(admin_url.render_as_string(hide_password=False), autocommit=True) as conn:
        exists = conn.execute(
            "select 1 from pg_database where datname = %s", (url.database,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{url.database}"')


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    _ensure_database()
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def _ent(n: int, short: str, street_code: str, street_name: str, verified: bool,
         tags: list[str]) -> Enterprise:
    return Enterprise(
        id=uuid.UUID(int=100 + n),
        org_id=ORG,
        site_id=SITE,
        name=f"样例企业{n:02d}（虚构）",
        short_name=short,
        logo_url=f"https://example.invalid/logo/{n}.png",
        street_code=street_code,
        street_name=street_name,
        verified=verified,
        industry_tags=tags,
    )


def _res(n: int, *, type_: str, category: str, title: str, description: str,
         tags: list[str], publisher: Enterprise, minutes_ago: int, views: int,
         views_7d: int | None = None, status: str = "published",
         expire_at: datetime | None = None,
         deleted_at: datetime | None = None) -> Resource:
    return Resource(
        id=uuid.UUID(int=1000 + n),
        org_id=ORG,
        site_id=SITE,
        type=type_,
        category=category,
        # The resource module must store contact-free title/tags; the stub
        # applies the same scrubber on write so filtering and display agree.
        title=scrub_contacts(title),
        description=description,
        summary_masked=build_summary(description),
        tags=[scrub_contacts(tag) for tag in tags],
        cover_url=f"https://example.invalid/cover/{n}.jpg",
        publisher_id=publisher.id,
        status=status,
        view_count=views,
        views_7d=views if views_7d is None else views_7d,
        published_at=BASE - timedelta(minutes=minutes_ago),
        expire_at=expire_at or (NOW + timedelta(days=30)),
        deleted_at=deleted_at,
    )


@pytest.fixture()
def seed() -> dict:
    with SessionLocal() as db:
        db.query(Resource).delete()
        db.query(Member).delete()
        db.query(Enterprise).delete()

        e1 = _ent(1, "样例科技", "990203001", "示例软件园", True, ["技术", "资金"])
        e2 = _ent(2, "样例资本", "990203002", "示例金融街", True, ["资金", "服务"])
        e3 = _ent(3, "样例智造", "990211001", "示例智造园", True, ["技术", "人才"])
        e4 = _ent(4, "样例文创", "990206001", "示例文创街", True, ["服务", "场地"])
        e5 = _ent(5, "样例咨询", "990203003", "示例咨询路", True, ["服务", "政策"])
        e6 = _ent(6, "样例空标签", "990203004", "示例无名路", True, [])
        db.add_all([e1, e2, e3, e4, e5, e6])
        db.flush()

        members = {
            "verified_e3": Member(
                id=uuid.UUID(int=2001), org_id=ORG, site_id=SITE,
                enterprise_id=e3.id, display_name="认证会员甲", verified=True,
            ),
            "unverified_e3": Member(
                id=uuid.UUID(int=2002), org_id=ORG, site_id=SITE,
                enterprise_id=e3.id, display_name="未认证会员乙", verified=False,
            ),
            "verified_no_tags": Member(
                id=uuid.UUID(int=2003), org_id=ORG, site_id=SITE,
                enterprise_id=e6.id, display_name="认证会员丙", verified=True,
            ),
            "verified_no_ent": Member(
                id=uuid.UUID(int=2004), org_id=ORG, site_id=SITE,
                enterprise_id=None, display_name="认证会员丁", verified=True,
            ),
        }
        db.add_all(members.values())

        resources = [
            _res(1, type_="supply", category="技术", title="工业视觉质检方案",
                 description=("工业视觉质检方案，面向3C制造产线，提供缺陷检测与追溯。"
                              "联系电话13800138000，备用138-0013-8001，联系人张三。TAILMARKER_NOT_IN_RESPONSE"),
                 tags=["技术", "人才"], publisher=e3, minutes_ago=0, views=120),
            _res(2, type_="demand", category="资金", title="寻求产业基金合作",
                 description="寻找产业基金共同投资智能制造项目，单笔规模可谈。",
                 tags=["资金", "服务"], publisher=e2, minutes_ago=10, views=300,
                 views_7d=10),
            _res(3, type_="supply", category="场地", title="示例共享办公",
                 description="提供精装共享办公工位，可按月租用，含会议室。",
                 tags=["场地", "服务"], publisher=e4, minutes_ago=20, views=50,
                 views_7d=400),
            _res(4, type_="supply", category="服务", title="品牌出海咨询服务",
                 description="提供东南亚市场落地与合规咨询服务。",
                 tags=["服务", "政策"], publisher=e5, minutes_ago=30, views=500,
                 views_7d=450),
            _res(5, type_="demand", category="人才", title="招聘嵌入式工程师",
                 description="招聘嵌入式工程师，负责边缘设备固件开发与调试。",
                 tags=["人才", "技术"], publisher=e3, minutes_ago=40, views=80),
            _res(6, type_="supply", category="政策", title="专精特新申报辅导",
                 description="提供专精特新企业申报材料辅导与政策解读。",
                 tags=["政策", "服务"], publisher=e5, minutes_ago=50, views=30),
            _res(7, type_="demand", category="渠道", title="寻找华东渠道伙伴",
                 description="寻找华东区域渠道合作伙伴，共拓工业软件市场。",
                 tags=["渠道"], publisher=e1, minutes_ago=60, views=200,
                 views_7d=380),
            _res(8, type_="supply", category="其他", title="园区食堂招商 QQ 12345678",
                 description=("园区食堂档口招商，面向团餐与轻食商家。本段用于验证关键词只匹配摘要前六十个字符。"
                              "为凑足长度再补充一句与业务无关的说明文字。隐藏词出现在这里。"),
                 tags=["其他"], publisher=e4, minutes_ago=70, views=10),
            _res(9, type_="demand", category="技术", title="寻求AI质检合作",
                 description="寻求AI质检算法团队合作，场景为精密零件表面检测。",
                 tags=["技术"], publisher=e1, minutes_ago=80, views=150),
            _res(10, type_="supply", category="资金", title="供应链金融额度",
                 description="提供供应链金融授信额度，面向园区制造企业。",
                 tags=["资金"], publisher=e2, minutes_ago=90, views=60),
            _res(11, type_="demand", category="场地", title="寻找路演场地",
                 description="寻找可容纳80人的路演场地，需配备投影与直播设备。",
                 tags=["场地", "QQ87654321"], publisher=e4, minutes_ago=100, views=20),
            _res(12, type_="supply", category="人才", title="共享HR顾问服务",
                 description="提供共享HR顾问服务，覆盖招聘、薪酬与合规。",
                 tags=["人才", "服务"], publisher=e3, minutes_ago=110, views=40),
            _res(13, type_="supply", category="技术", title="审核中的资源",
                 description="尚未通过审核，不应出现在列表。",
                 tags=["技术"], publisher=e1, minutes_ago=5, views=999,
                 status="pending_review"),
            _res(14, type_="supply", category="技术", title="已下架的资源",
                 description="已下架，不应出现在列表。",
                 tags=["技术"], publisher=e1, minutes_ago=6, views=999,
                 status="offline"),
            _res(15, type_="supply", category="技术", title="已过期的资源",
                 description="已过期，不应出现在列表。",
                 tags=["技术"], publisher=e1, minutes_ago=7, views=999,
                 expire_at=NOW - timedelta(seconds=1)),
            _res(16, type_="supply", category="技术", title="已软删除的资源",
                 description="已软删除，不应出现在列表。",
                 tags=["技术"], publisher=e1, minutes_ago=8, views=999,
                 deleted_at=NOW - timedelta(minutes=1)),
            _res(17, type_="supply", category="服务", title="即将到期的资源",
                 description="到期时间仍晚于当前时间，应出现在列表。",
                 tags=["服务"], publisher=e5, minutes_ago=120, views=70,
                 expire_at=NOW + timedelta(seconds=60)),
        ]
        db.add_all(resources)
        db.commit()

        def signed_headers(member_id: uuid.UUID) -> dict[str, str]:
            value = str(member_id)
            signature = hmac.new(
                os.environ["MEMBER_AUTH_SECRET"].encode("utf-8"),
                value.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            return {"X-Member-Id": value, "X-Member-Signature": signature}

        return {
            "enterprises": {"e1": e1, "e2": e2, "e3": e3, "e4": e4, "e5": e5, "e6": e6},
            "members": members,
            "resources": {f"r{i}": resources[i - 1] for i in range(1, 18)},
            "member_headers": {
                "verified_e3": signed_headers(members["verified_e3"].id),
                "unverified_e3": signed_headers(members["unverified_e3"].id),
                "verified_no_tags": signed_headers(members["verified_no_tags"].id),
                "verified_no_ent": signed_headers(members["verified_no_ent"].id),
            },
        }


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)
