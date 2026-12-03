"""Seed fictional data for local verification and the load test.

All names, streets and resources are invented; no real person, company or
contact detail is used. Usage::

    python scripts/seed_resources.py --count 2000 --reset
"""

from __future__ import annotations

import argparse
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.mini.resources.summary import build_summary, scrub_contacts
from app.mini.resources.visibility import apply_visibility
from app.models import Enterprise, Member, Resource

NAMESPACE = uuid.UUID("9b6c1e2a-2141-4c00-9a00-000000002141")
ORG = uuid.UUID(int=1)
SITE = uuid.UUID(int=2)

CATEGORIES = ["渠道", "资金", "技术", "人才", "场地", "政策", "服务", "其他"]
TAG_POOL = ["技术", "资金", "人才", "场地", "服务", "政策", "渠道", "其他", "制造", "外贸"]
TITLE_A = ["工业", "品牌", "园区", "跨境", "智能", "绿色", "数字", "共享"]
TITLE_B = ["质检", "营销", "办公", "物流", "算力", "申报", "顾问", "招商"]
STREETS = [
    ("990203001", "示例软件园"),
    ("990203002", "示例金融街"),
    ("990203003", "示例咨询路"),
    ("990206001", "示例文创街"),
    ("990211001", "示例智造园"),
    ("990211002", "示例学村路"),
]


def uid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, "-".join(str(p) for p in parts))


def seed(count: int, reset: bool) -> None:
    rng = random.Random(2141)
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        if reset:
            db.execute(delete(Resource))
            db.execute(delete(Member))
            db.execute(delete(Enterprise))
            db.commit()

        enterprises: list[Enterprise] = []
        for i in range(1, 41):
            code, street = STREETS[i % len(STREETS)]
            ent = Enterprise(
                id=uid("ent", i),
                org_id=ORG,
                site_id=SITE,
                name=f"样例企业-{i:03d}（虚构）",
                short_name=f"样例{i:03d}",
                logo_url=f"https://example.invalid/logo/{i}.png",
                street_code=code,
                street_name=street,
                verified=i % 5 != 0,
                industry_tags=rng.sample(TAG_POOL, k=rng.randint(1, 3)),
            )
            enterprises.append(ent)
        db.add_all(enterprises)

        members = [
            Member(
                id=uid("member", 1),
                org_id=ORG,
                site_id=SITE,
                enterprise_id=enterprises[0].id,
                display_name="认证会员-甲",
                verified=True,
            ),
            Member(
                id=uid("member", 2),
                org_id=ORG,
                site_id=SITE,
                enterprise_id=enterprises[1].id,
                display_name="未认证会员-乙",
                verified=False,
            ),
        ]
        db.add_all(members)

        resources: list[Resource] = []
        for i in range(1, count + 1):
            roll = rng.random()
            status = "published"
            expire_at = now + timedelta(days=rng.randint(7, 120))
            deleted_at = None
            if roll > 0.98:
                status = "pending_review"
            elif roll > 0.96:
                status = "offline"
            elif roll > 0.94:
                expire_at = now - timedelta(minutes=rng.randint(1, 600))
            elif roll > 0.92:
                deleted_at = now - timedelta(hours=1)

            category = rng.choice(CATEGORIES)
            tags = rng.sample(TAG_POOL, k=rng.randint(1, 3))
            title = f"{rng.choice(TITLE_A)}{rng.choice(TITLE_B)}资源 {i:04d}"
            description = (
                f"{title}，面向园区会员企业提供对接服务。"
                f"本条为虚构测试数据，编号 {i:04d}，仅用于接口验证。"
                "联系方式不会出现在列表响应中。"
            )
            resources.append(
                Resource(
                    id=uid("res", i),
                    org_id=ORG,
                    site_id=SITE,
                    type="supply" if i % 2 else "demand",
                    category=category,
                    title=scrub_contacts(title),
                    description=description,
                    summary_masked=build_summary(description),
                    tags=[scrub_contacts(tag) for tag in tags],
                    cover_url=f"https://example.invalid/cover/{i}.jpg",
                    publisher_id=enterprises[i % len(enterprises)].id,
                    status=status,
                    view_count=rng.randint(0, 5000),
                    views_7d=rng.randint(0, 800),
                    # Keep a deterministic order while spreading rows over 60 days.
                    published_at=now - timedelta(minutes=3 * i),
                    expire_at=expire_at,
                    deleted_at=deleted_at,
                )
            )
        db.add_all(resources)
        db.commit()

        total = db.scalar(select(func.count()).select_from(Resource))
        visible = db.scalar(
            apply_visibility(select(func.count()).select_from(Resource))
        )
        print(f"seeded enterprises={len(enterprises)} members={len(members)} "
              f"resources={total} visible={visible}")

    print("member ids:",
          {"verified": str(uid("member", 1)), "unverified": str(uid("member", 2))})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    seed(args.count, args.reset)
