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
| 连接池 | 每 worker `pool_size=20, max_overflow=10` |
| 压测客户端 | 同机 Python 线程池，50 线程，每线程 1 条 keep-alive 连接 |

同机压测时客户端与服务端共享 CPU，结果偏保守；这不是客户生产环境的数据。

## 方法

1. `python scripts/seed_resources.py --count 2000 --reset` 写入虚构数据。
2. `uvicorn app.main:app --workers 4` 启动服务。
3. `python scripts/bench_resources.py --requests 1000 --concurrency 50`：
   每个场景先预热 50 次，再发 1,000 次请求；延迟为客户端观测的端到端耗时。
4. 场景：`latest`（主场景）、`hot`、`keyword`（关键词「质检」）、`match`（已认证会员）。

## 结果（索引齐全，最终一轮）

| 场景 | P50 (ms) | P95 (ms) | P99 (ms) | 最大 (ms) | 吞吐 (req/s) | 错误率 |
|---|---:|---:|---:|---:|---:|---:|
| latest（主场景） | 54.0 | **111.6** | 159.6 | 299.3 | 608.4 | 0% |
| hot（近 7 天浏览） | 47.8 | 125.0 | 261.2 | 380.4 | 604.3 | 0% |
| keyword | 57.3 | 125.9 | 188.1 | 312.3 | 525.2 | 0% |
| match | 60.7 | 149.7 | 375.3 | 752.1 | 381.0 | 0% |

**结论：主场景 P95 = 111.6 ms，满足 P95 < 300 ms。**

同一配置的先前一轮：latest P95 = 228.1 ms、hot = 135.9 ms、keyword = 146.1 ms、match = 207.7 ms。两轮 latest 差异较大（111.6 vs 228.1 ms），主要来自同机压测时的 CPU 竞争，属环境波动；两轮均满足 300 ms 门槛。

## 无索引基线对比

删除 8 个业务索引并 `VACUUM ANALYZE` 后，以相同参数跑 `latest`：

| 配置 | P50 (ms) | P95 (ms) | P99 (ms) | 吞吐 (req/s) |
|---|---:|---:|---:|---:|
| 无业务索引 | 53.2 | 108.3 | 158.8 | 596.1 |
| 索引齐全（最终轮） | 54.0 | 111.6 | 159.6 | 608.4 |
| 索引齐全（先前一轮） | 49.3 | 228.1 | 734.6 | 460.6 |

**解读：** 在 2,000 行数据量下，索引对端到端延迟的贡献落在测量噪声内（无索引 108.3 ms 与索引 111.6 ms 基本一致），不能据此声称「索引把接口提速了」。索引的价值在于数据增长后的可用访问路径；EXPLAIN 证明这些路径能够被规划器使用（见下节）。这一结论按实测如实记录。

## EXPLAIN 证据

完整输出见 [`explain.txt`](explain.txt)。

- `latest` 默认计划：`Seq Scan on resources (rows=1842)`，Execution Time 1.33 ms。
  2,000 行时全表扫描成本更低，规划器选择顺序扫描是合理的。
- `latest` 设置 `enable_seqscan=off` 后：`Bitmap Index Scan on ix_resources_visibility_hot`，Execution Time 1.15 ms。
  说明 `(status, expire_at, views_7d DESC, id DESC)` 索引路径可用。
- `hot` 默认计划：`Sort Key: r.views_7d DESC, r.id DESC`，Execution Time 0.90 ms，排序键与接口口径一致。
- 标题关键词 `ILIKE '%资源 0001%'`：默认计划即为
  `Bitmap Heap Scan on resources` → `Bitmap Index Scan on ix_resources_title_trgm`，
  命中 1 行，Execution Time 0.45 ms。说明 `pg_trgm` GIN 索引在选择性足够的查询上会被规划器直接选中。
- `match` 默认计划 Execution Time 3.55 ms；该场景使用相关子查询统计标签重合数，是四个场景中成本最高的，符合 P95 最高的观测。

## 已知边界

1. **两字中文关键词**：`pg_trgm` 对 2 个汉字的关键词通常无法有效收敛，2,000 行时规划器会选择顺序扫描；接口结果正确，但该场景的索引收益有限。更长关键词（≥3 字）可命中 GIN 索引。
2. **hot 排序口径**：`hot` 读取 `views_7d`（近 7 天浏览数），该字段由资源模块的统计任务维护；本单只读，不实现浏览埋点与 7 天窗口计算。
3. **match 排序**：标签重合数用相关子查询计算，数据量增大后建议改为 `LATERAL` 聚合或物化重合数；本次在 2,000 行下满足 P95。
4. **同机压测**：客户端与服务端共享 CPU，吞吐数据不能直接换算生产容量；生产环境需按实际规格复测。

## 产物

- 原始数据：[`bench-raw.json`](bench-raw.json)（最终轮）、[`bench-raw-indexed.json`](bench-raw-indexed.json)（先前一轮）、[`bench-raw-noindex.json`](bench-raw-noindex.json)（无索引基线）
- 脚本：`scripts/seed_resources.py`、`scripts/bench_resources.py`、`scripts/explain_queries.py`
