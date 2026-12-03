# 压测报告：GET /api/mini/resources

- 日期：2026-12-03
- 数据规模：2,000 条虚构资源（其中可见 1,842 条）、40 家虚构企业、2 个会员
- 目标：并发 50、1,000 次请求，P95 < 300 ms

## 环境

| 项 | 值 |
|---|---|
| 操作系统 | Windows（4 核 / 8 逻辑处理器） |
| Python | 3.13.14 |
| PostgreSQL | 16.2（本机回环，pg_trgm 1.6） |
| 应用 | FastAPI 0.115.6 + SQLAlchemy 2.0.36 + psycopg 3.2.3 |
| 服务进程 | uvicorn 0.34.0，4 workers，127.0.0.1:8014 |
| 连接池 | 压测时设置 `DB_POOL_SIZE=20, DB_MAX_OVERFLOW=10`；仓库默认 10/10 |
| 压测客户端 | 同机 Python 线程池，50 线程，每线程 1 条 keep-alive 连接 |

同机压测时客户端与服务端共享 CPU，结果偏保守；这不是客户生产环境的数据。

## 方法

1. `python scripts/seed_resources.py --count 2000 --reset` 写入虚构数据。
2. `uvicorn app.main:app --workers 4` 启动服务。
3. `python scripts/bench_resources.py --requests 1000 --concurrency 50`：
   每个场景先预热 50 次，再发 1,000 次请求；延迟为客户端观测的端到端耗时。
4. 场景：`latest`、`hot`、`keyword`（关键词「质检」）、`match`（已认证会员）。
5. 脚本对**所有**场景检查 `P95 < 300ms` 且 `error_rate == 0`，任一不满足退出码 1。

## 结果（索引齐全，最终一轮）

| 场景 | P50 (ms) | P95 (ms) | P99 (ms) | 最大 (ms) | 吞吐 (req/s) | 错误率 |
|---|---:|---:|---:|---:|---:|---:|
| latest | 59.0 | **116.0** | 249.7 | 360.0 | 642.0 | 0% |
| hot（近 7 天浏览） | 59.0 | 88.8 | 105.4 | 183.9 | 699.9 | 0% |
| keyword | 60.9 | 92.4 | 113.7 | 159.3 | 665.4 | 0% |
| match | 80.8 | 181.0 | 343.8 | 626.8 | 434.9 | 0% |

**结论：四个场景 P95 均低于 300 ms；最差为 match 的 181.0 ms。**

同一配置的先前一轮：latest 121.5 ms、hot 81.3 ms、keyword 100.0 ms、match 177.3 ms。两轮 latest 差异（116.0 vs 121.5 ms）主要来自同机压测的 CPU 竞争；两轮均满足门槛。

## 无索引基线对比

删除 8 个业务索引并 `VACUUM ANALYZE` 后，以相同参数跑 `latest`：

| 配置 | P50 (ms) | P95 (ms) | P99 (ms) | 吞吐 (req/s) |
|---|---:|---:|---:|---:|
| 无业务索引 | 57.7 | 117.0 | 178.7 | 606.9 |
| 索引齐全（最终轮） | 59.0 | 116.0 | 249.7 | 642.0 |
| 索引齐全（先前一轮） | 59.7 | 121.5 | 171.8 | 606.0 |

**解读：** 2,000 行数据量下，端到端延迟的差异落在同机噪声内；索引的主要价值是让分页在数据量增长后仍按索引顺序取 top-N。索引的作用是让分页在数据量增长后仍按索引顺序取 top-N，而不是对全部可见行排序；EXPLAIN 显示 latest/hot 已走有序索引扫描、没有额外 Sort。

## EXPLAIN 证据

完整输出见 [`explain.txt`](explain.txt)。索引 `ix_resources_visible_latest` / `ix_resources_visible_hot` 为部分索引：

- `latest` 默认计划：`Index Scan using ix_resources_visible_latest on resources`，actual rows=21，无 `Sort`，Execution Time 0.10 ms。
- `hot` 默认计划：`Index Scan using ix_resources_visible_hot on resources`，无 `Sort`，Execution Time 0.15 ms。
- `keyword` 默认计划：`Index Scan using ix_resources_visible_latest` + 摘要过滤，Execution Time 0.32 ms。
- 标题关键词 `ILIKE '%资源 0001%'`：默认计划 `Bitmap Index Scan on ix_resources_title_trgm`，命中 1 行，Execution Time 0.30 ms，说明 `pg_trgm` GIN 索引在选择性足够的查询上会被直接选中。
- `match` 默认计划：`Seq Scan` + `Sort (SubPlan)`，Execution Time 3.58 ms；是四个场景中成本最高的，与 P95 最高的观测一致。

## 已知边界

1. **两字中文关键词**：`pg_trgm` 对 2 个汉字通常无法有效收敛，2,000 行时规划器可能选择顺序扫描；接口结果正确，但该场景的索引收益有限。更长关键词可命中 GIN 索引。
2. **hot 排序口径**：`hot` 读取 `views_7d`（近 7 天浏览数），由资源模块统计任务维护；该值在翻页过程中更新时，可能造成 hot 分页轻微漂移（键集分页对可变排序键的固有行为）。
3. **match 排序**：标签重合数用相关子查询计算，数据量增大后建议改为 `LATERAL` 聚合或物化重合数；本次在 2,000 行下满足 P95。
4. **同机压测**：客户端与服务端共享 CPU，吞吐数据不能直接换算生产容量；生产环境需按实际规格复测。

## 产物

- 原始数据：[`bench-raw.json`](bench-raw.json)（最终轮）、[`bench-raw-indexed.json`](bench-raw-indexed.json)（先前一轮）、[`bench-raw-noindex.json`](bench-raw-noindex.json)（无索引基线）
- 脚本：`scripts/seed_resources.py`、`scripts/bench_resources.py`、`scripts/explain_queries.py`
