# 会员空间平台 · 资源大厅分页查询接口

实现 `GET /api/mini/resources`：会员小程序资源大厅的类型、分类、行业、街道、关键词、企业六类筛选，`latest` / `hot` / `match` 三种排序，复合游标分页，以及统一的资源可见性口径与响应字段白名单。

本仓库是可独立运行与验证的交付版本：资源主表与状态机由资源对接模块提供，本单以 `ResourceQueryService` 桩实现先行，字段契约与替换点见下文「对接点」。全部数据为虚构测试数据。

## 技术栈

- Python 3.11+（本次验证使用 3.13.14）
- FastAPI 0.115.6、SQLAlchemy 2.0.36、Alembic 1.14.0、psycopg 3.2.3
- PostgreSQL 16 + `pg_trgm`
- pytest 8.3.4、httpx 0.28.1（测试与压测）

## 目录

```
app/
  main.py                      FastAPI 应用与统一错误响应
  config.py                    仅从环境变量读取配置
  db.py                        Engine 与请求级 Session
  models.py                    桩表模型（字段契约）
  mini/resources/
    api.py                     路由、参数校验、会员解析
    filters.py                 六类筛选与多选语义
    cursor.py                  base64url 复合游标
    query_service.py           ResourceQueryService 协议 + 桩实现
    schemas.py                 响应白名单（11 个顶层字段）
    summary.py                 60 字摘要与联系方式脱敏
    visibility.py              唯一可见性口径
migrations/versions/0001_resource_list.py
tests/                        pytest 验收测试
scripts/                      seed / bench / explain / verify_all.sh
docs/                         压测报告与 EXPLAIN 原始输出
docker-compose.yml            本地 PostgreSQL 16
```

## 快速开始

```bash
# 1. 准备 PostgreSQL 16（二选一）
docker compose up -d db          # 自带 PostgreSQL 16 容器
# 或使用已有实例：createdb clawhunt

# 2. 安装依赖
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. 配置连接（只使用环境变量，不要提交真实连接串）
export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt"
export MEMBER_AUTH_SECRET="replace-with-a-random-secret"

# 4. 建表与索引（含 CREATE EXTENSION pg_trgm）
alembic upgrade head

# 5. 写入 2,000 条虚构数据
python scripts/seed_resources.py --count 2000 --reset

# 6. 启动
uvicorn app.main:app --host 127.0.0.1 --port 8014 --workers 4
```

打开 `http://127.0.0.1:8014/docs` 可查看 OpenAPI 文档。

## 接口

### 请求

`GET /api/mini/resources`

| 参数 | 类型 | 说明 |
|---|---|---|
| `type` | `supply` / `demand` | 我有资源 / 我要找资源 |
| `category` | 可重复，去重后最多 8 个 | 8 个枚举：渠道、资金、技术、人才、场地、政策、服务、其他；多选为并集 |
| `industry_tags` | 可重复，去重后最多 5 个 | 过滤资源标签，有交集即命中（match 排序另用会员所属企业的行业标签） |
| `street_codes` | 可重复，去重后最多 10 个 | 按发布企业所在街道筛选 |
| `keyword` | 字符串，2–30 字 | `ILIKE` 匹配标题或已脱敏的 60 字摘要（不匹配描述全文；`pg_trgm` GIN 索引） |
| `enterprise_id` | UUID | 只看某家企业的在架资源 |
| `sort` | `latest` / `hot` / `match` | `latest` 发布时间倒序；`hot` 按近 7 天浏览数（`views_7d`）倒序，响应中的 `view_count` 仍是累计浏览；`match` 仅已认证会员可用，游客/未认证回退 `latest` |
| `cursor` | 字符串 | 上一页返回的 `next_cursor`；与本次实际生效的 `sort` 不一致时返回 400 `CURSOR_SORT_MISMATCH`（游客请求 `match` 回退 `latest` 时按 `latest` 校验） |
| `limit` | 整数，1–20 | 默认 10；超过 20 返回 422，不静默截断。工单中的分页默认/上限落在该参数，`cursor` 是翻页令牌 |

会员身份在本交付中用两个请求头模拟：`X-Member-Id` 与 `X-Member-Signature`（HMAC-SHA256，密钥只从 `MEMBER_AUTH_SECRET` 读取）。未签名、伪造签名或会员不存在返回 401，游客不带这两个头；未配置密钥时会员请求返回 503。正式环境由统一 IAM 网关签发并校验，替换点见「对接点」。

### 响应

```json
{
  "items": [
    {
      "id": "417a13e4-4037-547c-8483-b9adff3b16e3",
      "type": "supply",
      "category": "其他",
      "title": "品牌营销资源 0001",
      "summary": "品牌营销资源 0001，面向园区会员企业提供对接服务。本条为虚构测试数据，编号 0001，仅用于接口验证。联系方式不会出",
      "tags": ["政策"],
      "cover_url": "https://example.invalid/cover/1.jpg",
      "publisher": {
        "id": "550b9656-67b2-5436-8755-2671cf8b9ea7",
        "short_name": "样例002",
        "logo_url": "https://example.invalid/logo/2.png",
        "street_name": "示例咨询路",
        "verified": true
      },
      "view_count": 3659,
      "published_at": "2026-12-03T09:35:12.066545+08:00",
      "expire_at": "2027-01-28T09:38:12.066545+08:00"
    }
  ],
  "next_cursor": "eyJzIjoibGF0ZXN0IiwiayI6IjIwMjYtMTItMDNUMDk6MzU6MTIuMDY2NTQ1KzA4OjAwIiwicCI6bnVsbCwiaSI6IjQxN2ExM2U0LTQwMzctNTQ3Yy04NDgzLWI5YWRmZjNiMTZlMyJ9",
  "meta": {
    "sort_requested": "latest",
    "sort_applied": "latest",
    "limit": 1,
    "count": 1
  }
}
```

响应项严格为工单列出的 11 个顶层字段（`publisher` 内 5 个子字段），不返回描述全文、发布人个人信息或任何联系方式字段。`summary` 读取已脱敏的 60 字摘要；`title` 与 `tags` 同样经过联系方式掩码，手机号（含分隔符）、座机、邮箱、QQ、微信号、长数字串都会替换为 `[已隐藏]`。

### 错误

| 状态码 | `error.code` | 场景 |
|---|---|---|
| 400 | `CURSOR_SORT_MISMATCH` | 游标与本次 `sort` 不一致 |
| 400 | `INVALID_CURSOR` | 游标格式损坏 |
| 401 | `INVALID_MEMBER` | 会员标识非法、签名无效或会员不存在 |
| 503 | `AUTH_NOT_CONFIGURED` | 未配置 `MEMBER_AUTH_SECRET` 却携带会员头 |
| 422 | `VALIDATION_ERROR` | 参数枚举、长度、数量、`limit` 越界 |

## 设计要点

1. **可见性只写一处。** `status='published' AND expire_at > now() AND deleted_at IS NULL` 全部收敛在 `apply_visibility()`；列表、计数与压测共用；`scripts/explain_queries.py` 为只读诊断 SQL，另有一份同义条件。`expire_at == now()` 视为已过期。
2. **排序键与游标严格对应。** `latest=(published_at, id)`、`hot=(views_7d, id)`、`match=(标签重合数, published_at, id)`；游标为 `base64url(JSON)`，换排序翻页会显式报错而不是返回错位数据。`views_7d` 为近 7 天浏览数，由资源模块的统计任务提供；本单负责排序、分页与口径校验。
3. **match 权限。** 只有已认证且关联企业的会员才计算重合度；游客与未认证用户回退 `latest`，`meta.sort_applied` 明确告知实际排序；已认证但企业无标签时重合数全为 0，按 `latest` 次序返回。
4. **字段白名单。** `ResourceListItem` 显式声明字段，禁止 `dict(ORM)` 直出；摘要读取资源模块预计算的 `summary_masked`（已脱敏、已截断），`title` 与 `tags` 也经过同一脱敏函数，防止联系方式从任一出参泄漏。
5. **筛选语义。** `category`、`industry_tags`、`street_codes` 多选均为「命中任一」的并集；空数组视为未选择。

## 对接点（资源主表与状态机）

本仓库的 `resources` / `enterprises` / `members` 是桩表，字段契约如下，替换为真实服务时保持同名同义即可：

**resources**：`id`(UUID)、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`、`type`、`category`、`title`（写入前脱敏）、`description`、`summary_masked`（已脱敏的 60 字摘要，资源模块写入；空描述回填 `[暂无摘要]`）、`tags`(text[]，写入前脱敏)、`cover_url`、`publisher_id`、`status`(`published`/`pending_review`/`offline`)、`view_count`（累计浏览）、`views_7d`（近 7 天浏览，统计任务维护）、`published_at`、`expire_at`。

**enterprises**：`id`、`org_id`、`site_id`、`short_name`、`logo_url`、`street_code`、`street_name`、`verified`、`industry_tags`(text[])、审计字段。

**members**：`id`、`enterprise_id`、`verified`、审计字段。

替换步骤：

1. 实现 `ResourceQueryService.list_resources(...)`（`app/mini/resources/query_service.py` 中的 Protocol），返回 `ResourceRow(resource, publisher, overlap)`。
2. 在 `app/mini/resources/api.py` 的 `get_query_service()` 返回新实现。
3. 把 `X-Member-Id` / `X-Member-Signature` 依赖替换为统一 IAM 中间件；`match` 所需的会员企业标签从认证上下文读取。

查询服务不负责状态机流转，只读 `published` 且在架的数据。

## 测试

```bash
# 需要一个可创建数据库的 PostgreSQL 账号；测试库默认 clawhunt_test
pytest -q
```

一键自检（迁移 → pytest → 灌 2000 条 → 起服务 → 并发 50 压测）：

```bash
bash scripts/verify_all.sh
```

客户侧前置条件：PostgreSQL 16、可创建数据库与扩展的账号（`CREATE EXTENSION pg_trgm`）、Python 3.11+；若数据库不在默认端口/账号，设置 `DATABASE_URL` 与 `TEST_DATABASE_URL`。本单不涉及向量检索（统一技术约定中的 pgvector）与 Redis，关键词检索使用 `pg_trgm`。

`tests/conftest.py` 会按 `TEST_DATABASE_URL`（缺省 `postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_test`）创建测试库、启用 `pg_trgm` 并重建表结构。

覆盖范围：

| 测试 | 对应验收 |
|---|---|
| `test_filter_type` | 类型筛选（supply） |
| `test_filter_category` | 分类筛选（资金） |
| `test_filter_industry_tags` | 行业标签筛选（人才） |
| `test_filter_street_codes` | 街道筛选（企业所在街道） |
| `test_filter_keyword` | 关键词筛选（标题/摘要） |
| `test_filter_enterprise` | 企业筛选 |
| `test_filter_combined` | 多条件组合筛选 |
| `test_multi_select_union` | 分类、行业、街道多选取并集（反例：若误用交集则为空集） |
| `test_sort_latest` | latest 发布时间倒序 |
| `test_sort_hot` | hot 按近 7 天浏览数倒序（累计浏览不计入） |
| `test_sort_match` | match 按标签重合数倒序 |
| `test_sort_match_fallback` | 游客/未认证回退 latest；企业无标签按 latest 次序 |
| `test_excludes_unpublished_expired_deleted` | 审核中、已下架、已过期、已软删除均不出现；未来到期仍出现 |
| `test_response_field_whitelist` | 11 键白名单、60 字摘要、整段响应无手机号/邮箱/微信号 |
| `test_page_size_bounds` | 默认 10、最大 20、越界 422 |
| `test_cursor_pagination_stable` | latest、match 与游客 match 回退的翻页无重复、无遗漏、末页 `next_cursor=null` |
| `test_cursor_sort_mismatch` | 换排序使用旧游标返回 400 |
| `test_parameter_validation` | 关键词长度、标签数量、街道数量、枚举、UUID、limit |
| `test_member_header_requires_valid_signature` | 未签名/伪造签名的会员头返回 401 |
| `test_keyword_matches_title_and_summary` | 关键词分别命中标题与 60 字摘要；第 61 字之后不匹配；掩码号码不可被检索 |
| `test_contact_scrubbing_covers_formatted_numbers_and_qq` | 带分隔符手机号、QQ、邮箱、微信号均被掩码 |
| `test_legacy_0001_upgrade_scrubs_title_tags_and_summary` | 旧 0001 库带原始联系方式升级到 0002 后，标题/标签/摘要均被脱敏（真实建库+迁移） |
| `test_keyword_wildcards_are_escaped` | `%`/`_` 按字面量处理，不退化为全表匹配 |

### 验证记录（2026-12-03，本机真实执行）

```
$ pytest -q
.......................                                                  [100%]
23 passed in 1.54s
```

```
$ alembic upgrade head      # 空库 → head
exit code 0
$ alembic downgrade base    # head → 空库
exit code 0
$ alembic upgrade head      # 再次 → head
exit code 0
```

压测（PostgreSQL 16.2，2,000 条数据，并发 50、1,000 次请求）：

```
scenario        P50      P95      P99      max     err      rps
latest        59.0    116.0    249.7    360.0   0.00%    642.0
hot           59.0     88.8    105.4    183.9   0.00%    699.9
keyword       60.9     92.4    113.7    159.3   0.00%    665.4
match         80.8    181.0    343.8    626.8   0.00%    434.9
PASS: all 4 scenario(s) P95 < 300 ms; worst match 181.04 ms
```

压测的 `match` 场景需要在客户端与服务端使用相同的 `MEMBER_AUTH_SECRET`（脚本据此生成会员签名）。

完整方法、无索引基线与 EXPLAIN 计划见 [`docs/bench-report.md`](docs/bench-report.md)，原始输出见 `docs/bench-raw*.json` 与 `docs/explain.txt`。

## 已知边界

- 资源主表、状态机、前端页面、图片存储/CDN、真实企业认证与 IAM、生产部署不在本单范围。
- `hot` 按 `views_7d`（近 7 天浏览数）排序，该指标由资源模块统计任务提供；本单负责排序、分页与口径校验，浏览埋点与 7 天窗口计算在资源模块侧。
- 关键词按子串匹配；2 字词在 2,000 行下结果正确，更长关键词可命中 GIN 索引。
- `match` 在并发 50 下实测 P95 181.0ms；数据量显著增长时可改为 `LATERAL` 聚合以进一步降低排序成本。
- `hot` 按 `views_7d` 排序，该值被统计任务更新时，跨页可能出现轻微漂移（键集分页对可变排序键的固有行为）。
- 压测为同机回环环境，吞吐数字不等于生产容量。

## 数据与保密

- 全部企业、会员、资源、街道名称均为虚构，仅用于本地验证。
- 代码与文档不包含客户名称、真实个人信息、真实企业信息或任何密钥。
- 配置只从环境变量读取；仓库不包含 `.env`。
