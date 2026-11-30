# 数据库迁移管理（强制）

🔴 **核心原则**：所有数据库层面的修改必须通过 Alembic 迁移脚本管理，应用程序启动时自动执行数据库迁移。

## 四轨治理后的架构（v1.0.5-db-governance）

数据库 schema 管理已从历史"四轨冗余"统一为**单一 Alembic 轨**：

| 历史轨道 | 状态 |
|----------|------|
| Alembic 迁移链 | ✅ **唯一正道，保留** |
| `Base.metadata.create_all()`（init_db 兜底） | ❌ 已删除（无法 ALTER，掩盖迁移遗漏；**例外**：PG squash 冷启动白名单，见下） |
| 生产 schema 快照 `ensure_database_initialized` | ❌ 已下线（写入幽灵版本 9aea25308aff，保留文件作 frozen 灾备） |
| search_templates 原生 SQL 自建 | ❌ 已归位 Alembic（新建 ORM + 迁移） |

**统一入口**：`migrate_database()`（`app/core/migration.py`）
- 编程式 alembic API（`command.upgrade`，frozen 模式也可用）
- 空库自动建全表 / 已有库增量升级
- 幽灵版本（`KNOWN_GHOST_VERSIONS`）自动 stamp 救援
- 未知版本（回滚场景）只告警不降级
- 迁移前自动备份（`config/app.db.pre-migration-*`，保留 3 个主备份文件）
- 备份须通过 integrity_check、Alembic 版本和 SHA-256 验证；失败在
  DEV/生产环境均无条件阻止迁移
- 迁移函数在 DEV=true 时可返回失败状态供诊断，但应用生命周期在任何模式下都必须
  fail-fast；禁止加载依赖新 schema 的 ORM、seed、对账或后台任务

## 当前迁移链（2026-08-14）

```
e2a02abcf912 (base, down_revision=None)
    └─ 创建 21 张基础业务表（users/configs/bt_downloaders/torrent_info/tracker_info/...）

d0e58437af70 (down_revision: e2a02abcf912)
    └─ 新增 tracker_reannounce_config 表

a0ada9774936 (down_revision: d0e58437af70)
    └─ 新增 notification 表

95ef8bd8b47a (down_revision: a0ada9774936)
    └─ 新增 search_templates 表（第四轨归位，inspect 守卫）

c3f1a8b7d902 → b075727f7182 → e6d8a20c41f3
    └─ orphan file / lifecycle / operation journal 增量迁移

6132b66d14a7 (down_revision: e6d8a20c41f3)
    └─ ratio/ratio_limit String→Float，严格清洗并保全 partial index

8f4c2d1a9b7e (down_revision: 6132b66d14a7)
    └─ 为已执行旧 6132 的数据库补清洗和有限非负 CHECK

f2a7c91b4d6e → a1b2c3d4e5f6 → c7d8e9f0a1b2 → d8e9f0a1b2c3
    └─ orphan 置信度、忽略、清理任务与异步字段

3a4b5c6d7e8f → f9a1b2c3d4e5 → f0e1d2c3b4a5
    └─ 同步 checkpoint、硬链接说明与清理延后计数

f5e6d7c8b9a0 → de898cb28172 → 4c1d8e7a2b90 → 7b2c9d4e6f10 → b6e1c4d9a2f7 → c8d9e0f1a2b3
    └─ 任务结果新鲜度、种子错误原因、Tracker 错峰、孤儿后台扫描、种子备份下载器
       UUID 类型修复，以及孤儿硬链接副本预扫描结果表

c8d9e0f1a2b3 → d4e5f6a7b8c9 → a7b8c9d0e1f2 → a8b9c0d1e2f3 → ff42d3402df5 → ab68fe061d5b → 975dad435c03 → c1d2e3f4a5b6
    └─ 副本数快照列、路径维护 disabled_by、refresh_tokens、强制改密标志、
       orphan_purge_job 提交端 IP 列、孤儿 current_detail_id Schema 漂移修复

c1d2e3f4a5b6 → b3e5f7a9c1d2 → d1e2f3a4b5c6 → 053003337878 → a1f7c9e3d2b4 → 8fabba8687b0 → d4a7f1c9e2b6 → b7d8e9f0a1c2 → c9e0f1a2b3c4 → e9f0a1b2c3d4
    → a2b3c4d5e6f7(四列类型对齐真实数据：inode_id/total_size Integer→BigInteger（Linux 大存储池 inode 与字节计数超 int32）、seed_transfer_audit_log source/target_downloader_id Integer→String(36)（历史数据即下载器 UUID 文本）、task_logs.log_detail VARCHAR(2000)→Text（脚本日志可超 2000，写入侧 8000 截断）；batch recreate 双方言重建，downgrade 数据性收窄前校验、不可无损即拒绝；2026-11-10，迁移发起面 sqlite_path=None 死锁的后续 schema 契约修正)
    → d5e6f7a8b9c0(tracker_info 去重键收敛到主键：tracker_url/tracker_name 实测 930KB 超 PG btree v4 2704B 索引行上限（SQLite 无此限制）——确定性主键 tracker_id=md5(torrent_info_id|tracker_url)（应用侧 make_tracker_id 同源）回填+同对 dr=1 残留去重，4 个无界长值列普通索引与 idx_tracker_unique_url 部分唯一索引退场（upsert 冲突目标统一 ON CONFLICT (tracker_id)）；downgrade 索引重建+id 重随机化（随机 uuid 语义无损）；2026-11-15，tracker_info 导入 btree 超限生产实证)
    → b8c9d0e1a2b3(torrent_info 部分复合信息流索引 ix_torrent_info_feed (added_date DESC, info_id, downloader_id, downloader_name) WHERE dr=0 AND deleted_at IS NULL：/torrents/getList 默认路径在 PG 上每页 count+list 双全表 Seq Scan+排序，深分页溢盘；本地真 PG 基准首页 551 倍/深分页零溢盘；双方言 partial index，表存在守卫+同名已存在幂等跳过（生产 2026-11-29 已 CONCURRENTLY 预建同 DDL 索引）；downgrade 删索引；2026-11-29，PG 切换性能修复批)
    → c8b7a6d5e4f3 ← 当前 HEAD(tracker_host 存量回填 + tracker.py 四写端点补 host + 域筛选 URL 六回退条件退场：生产实证 URL 臂烧 ~95% 求值耗时只服务 15 行 NULL-host 脏数据（310 行 NULL/'Unknown' 从 tracker_url 提取 netloc 回填，Python 逐批双方言零差异、keyset 分页可重入）；写端点修复后 NULL 不再新增，回填后 URL 臂零剩余命中面，域筛选 986→~47ms（B3 host-only 实测）；downgrade 不恢复（脏数据无恢复价值）；2026-11-30，tracker 域筛选治理批；同日 review 修复批：netloc 超 VARCHAR(256) 跳过回填保持原值——防 PG 重放 upgrade 22001 回滚阻断启动，生产已应用不受影响)
    └─ 双语系统预设稳定身份：search_templates.preset_key（P3-2）、
       setting_templates.preset_key（P6-2）；均含按旧中文名一次性回填与
       幂等 init，downgrade 仅 drop 列与索引；
       053003337878 为 MoviePilot 集成两表（dev1.0.7 合入，重挂至 d1e2f3a4b5c6
       保持单 head，详见 PLANS/merge-dev107-into-dev.md）；
       a1f7c9e3d2b4 为 hash 小写口径归一数据迁移（P0-D，rTorrent 接入前置：
       torrent_info.hash / torrent_file_backup.info_hash / sync_checkpoints.cursor_value
       一次性 lower()，缺表容错，downgrade no-op）；
       8fabba8687b0 为 RSS 订阅两表（Phase 1，feature rss-subscription-2026-09-24）；
       d4a7f1c9e2b6 为 RSS Phase 2 三表两列（bt_rss_modes/bt_rss_rules/
       bt_rss_rule_feeds + added_rule_id/refresh_interval_minutes，
       feature rss-subscription-phase2-2026-09-24）；
       b7d8e9f0a1c2 为速度采样两表 downloader_speed_sample/downloader_speed_hourly
       （统计报表 W1，PLANS/statistics-reports.md；合并 feature/reports 入 dev 时
       自 a1f7c9e3d2b4 重挂至 d4a7f1c9e2b6 保持单 head）；
       c9e0f1a2b3c4 为 TR added_date 存量 UTC→本地回填数据迁移（统计报表 W2
       决策 8，三段式 Python 侧转换，JOIN 不带 dr=0 含软删下载器与回收站行，
       ⚠️ 不可重复执行，downgrade 反向偏移）；
       e9f0a1b2c3d4 为数据库迁移 UI 协议元数据三表 + 存量库身份 seed
       （database-migration-ui W1-1，PLANS/database-migration-ui.md §3.2/§3.3：
       身份单例 id=1 CHECK、receipt 状态机 IMPORTING/VERIFIED/ACTIVATED/STALE/
       ABANDONED、origin_epoch 不可变/eligible_epoch 可撤销、events 回放去重行；
       ⚠️ downgrade 受限：receipt/events 存在行时拒绝，禁止静默丢活跃凭据）
```

- 单 head，无分叉
- `alembic heads` 必须输出且只输出 `c8b7a6d5e4f3`（tracker_host 存量回填；此前 head 链：b8c9d0e1a2b3 torrent_info 部分复合信息流索引 → d5e6f7a8b9c0 tracker_info 去重键收敛到主键 → a2b3c4d5e6f7 四列类型对齐真实数据 → 数据库迁移 UI 协议元数据三表： tracker_info 去重键收敛到主键 → a2b3c4d5e6f7 四列类型对齐真实数据 → 数据库迁移 UI 协议元数据三表：
  bt_database_identity/bt_database_migration_receipt/bt_database_migration_events
  + 存量库身份 seed，feature database-migration-ui-2026-10-28 W1-1；链尾顺序为
  RSS 五表/两列（8fabba8687b0/d4a7f1c9e2b6）→ 速度采样两表（b7d8e9f0a1c2）
  → added_date 回填（c9e0f1a2b3c4）→ 协议元数据三表（e9f0a1b2c3d4））

> ⚠️ 本文件声明的 HEAD 与 revision 总数由 `tests/core/test_db_migration.py`
> 校验（防文档漂移）；新增迁移后必须同步本文件，否则该测试会红。

`6132` 与 follower 采用混合兼容策略：尚未执行 `6132` 的数据库直接获得修正后的
严格迁移；已执行旧版 `6132` 的数据库由 `8f4c2d1a9b7e` 幂等补齐约束。旧版曾
折叠成 0 的值无法可靠反推，必须通过备份/下载器对账。

## 严格禁止

- ❌ 直接在数据库中修改表结构（使用 DDL 语句）
- ❌ 仅修改 SQLAlchemy 模型代码而不生成迁移文件
- ❌ 手动创建或删除数据库表、索引、约束
- ❌ 在代码中用原生 SQL `CREATE TABLE`（search_templates 已归位，不再允许第四轨）
- ❌ 调用 `Base.metadata.create_all()`（已从 init_db 移除，仅测试 fixture 允许；
  **v1.0.8 白名单例外**：PG squash 冷启动——仅允许 `app/core/pg_baseline.py`
  经 `app/core/model_registry.py` 单点注册路径在 PG 空库初始化时调用，且与
  stamp 同事务原子提交；任何 SQLite 环境禁止重新引入）

## 双方言迁移编写规范（v1.0.8，单链双方言）

背景：PG 数据源支持落地后（`DB_TYPE=postgresql`），存量 SQLite 迁移链不重写，
PG 空库走 squash 基线（`pg_baseline.initialize_pg_baseline`：metadata 建表 +
stamp 当前 head）；**今后新增迁移必须同时可迁移 SQLite 已有库与 PG 库**：

1. **双方言兼容优先**：DDL 写法选两库通用子集；SQLite 的 ALTER 限制用
   `op.batch_alter_table`（自动重建表）；避免 SQLite/PG 专属函数。
2. **方言分支收口**：确需差异时用 `if bind.dialect.name == "sqlite"` /
   `"postgresql"` 分支，并在迁移 docstring 标注双方言差异点。
3. **partial index 双 where 声明**：部分唯一索引必须同时声明
   `sqlite_where=` 与 `postgresql_where=`（SQLAlchemy 支持共存；缺一侧会在该
   方言建成全列唯一索引，连带 upsert 仲裁失败——参见 torrents/models.py）。
4. **数据操作迁移**（backfill/清洗）：新装 PG 库跳过全部历史迁移，此类数据
   必须由 seed 或现行写入路径保证正确值（审计矩阵见 docs/postgresql-contract.md §5）。
5. **PG 最低可降级 revision**：`c9e0f1a2b3c4`（PG 支持落地 head）；PG 库禁止
   downgrade 到此之前（会进入 SQLite 专属历史迁移，必失败）。
6. **初始化入口约束**：PG 空库合法初始化入口仅两个——应用启动
   （`migrate_database`）与 SQLite→PG 迁移工具（共享基线函数）；手工
   `alembic upgrade head` 对 PG 空库会被 env.py 守卫拒绝。
7. **基线对拍门禁**：新增迁移后跑 `pytest tests/core/test_baseline_schema_parity.py`
   （PG 基线 metadata ↔ 链 head schema 语义级对拍；允许差异登记于该测试内）。

## 必须执行

- ✅ 任何 Schema 变更（新增/修改表、字段、索引）**必须**生成对应的 Alembic revision
- ✅ 使用 `alembic revision --autogenerate -m "描述"` 生成迁移脚本
- ✅ 审查自动生成的迁移文件，确保变更符合预期
- ✅ 提交前执行 `alembic heads`，确保只有 **1 个 head**（避免 Multiple Heads）
- ✅ 迁移文件 docstring 标注可回滚性（见下文规范）

## 应用启动流程

**启动顺序**（FastAPI lifespan，`app/startup/lifecycle.py`）：
```
0   早期启动决议（复核修复批 W3，app/startup/resolution.py）
    └─ app/main.py 顶部（引擎模块导入之前）：resolve_and_prepare_startup()
       COMMITTED 待 ACK → 幂等补发布 + 严格目标 ACK + 审计归档 + 本地
       ACTIVATED_ACK；完成后 factory/database 才导入——进程以新配置建引擎，
       无漂移、无需托管重启。失败/异常不阻塞导入（交 0.5 维护分支兜底）
0.5 维护启动分流 _startup_maintenance_gate()（database-migration-ui W2-2）
    └─ 命中受管态（database.active/未完成 attempt/SQLite 半成品标记/
       maintenance-intent.json 崩溃残留）→ 维护分支：不迁移/不 seed/
       无 cron/无后台任务/无下载器初始化；MCP mark_closed；
       /health/ready=503；仅 /api/v1/maintenance/* 控制面（独立维护鉴权）
       └─ 例外（2026-11-11 孤儿 intent 对账）：PREPARING intent 且 control 无
          pending、journal 无 manifest 背书（begin_prepare 后崩溃窗口，零受管
          事实）→ 先审计后归档（maintenance-intent.json.stale-*）按正常启动；
          审计不可写/归档失败则维持 fail-closed 进维护
1. init_config_file() + yaml.reload()
2. migrate_database()   ← 统一迁移入口（编程式 alembic API）
   └─ 未到达目标 head 时立即终止启动，DEV 模式也不得继续
3. init_db()            ← 仅 seed 数据（不再 create_all）
4. init_routers / 启动后台任务
5. 服务就绪
```

其中备份失败是独立硬门禁。任何 migration 异常或升级后版本未到达目标 head，均在
seed、孤儿对账和调度器之前终止应用启动；未知未来版本的显式代码回滚仍按 rollback
guide 保留“不降级、不 stamp”的兼容路径。

## 维护模式运行时约束（database-migration-ui W2，强制）

### 历史记录一次性对账（复核修复批 W3，只读）

升级到 2026-11-15 修复版后，可对历史 attempt 做一次对账（只读，不改任何状态）：

```bash
python -m app.services.db_migration.legacy_audit [--config-dir DIR] [--yaml PATH] [--json OUT]
```

- 旗标语义：`legacy-ack-unprovable`（严格 ACK writer 之前提交/ACK，目标真实性不可证明）、
  `digest-version-mismatch`（verify 结果与现行算法不可比）、`identity-missing`、
  `schema-version-mismatch`、`pre-strict-ack-window`（ACK 早于 2026-11-15，弱于现行口径）。
- 退出码：0=扫描完成；2=journal 损坏（fail-closed，与 bootstrap 语义一致）。
- 存在旗标不自动处置：按建议对现役目标重跑迁移或人工复核（重跑会以严格 writer 重出全部证据）。

### 真 PG 验收门禁（复核修复批 W4 固化）

```bash
backend/venv/bin/python backend/scripts/acceptance_pg_roundtrip.py
```

单机自足真 PG16（pgserver wheel）：双向往返 + 时区 +8h 回归 + 导入前决议
（redo 子进程不得加载引擎模块）+ 严格 ACK + 绑定核验 + 序列 max0 校准 +
legacy_audit 对账；`ACCEPTANCE=PASS` 方可视为迁移链验收通过。无 SSL 构建
（pgserver wheel 默认）TLS 矩阵自动跳过，真 TLS 验收需带 SSL 的 PG 构建。

详细设计见 `PLANS/database-migration-ui.md` §5；实现层约束：

### 状态机与准入 lease（§5.1）

- 状态机 `NORMAL→PREPARING→DRAINING→FROZEN→IMPORTING→VERIFYING→READY_TO_SWITCH`
  （+`HELD` 降级/`ABANDONED` 放弃/`COMMITTED` 终态）由
  `app/services/db_migration/maintenance.MaintenanceController` 单点管理，
  挂 `app.state.maintenance`（进程级默认单例 `set_default_controller`）。
- **准入判定与计数共享同一 threading 临界区**；业务面（HTTP/MCP/cron/后台循环）
  自入口持操作级 lease 直至 finally 收尾；子任务 `register_child` 原子继承，
  父收尾前计数不可降零。维护态（含 HELD）拒绝一切新普通准入。
- **PREPARING 先持久 intent（`db-migration/maintenance-intent.json`，0600 原子写）
  再关门**；不可等待重任务 → 安全撤销（409）+清 intent；崩溃残留 intent →
  重启分流：**PREPARING 孤儿（control 无 pending+无 manifest）→ 审计+归档后正常
  启动**（生产实证：此形态进维护后 leave/cancel/resume 均因无 pending manifest
  抛 StateConflict，无 API 出口死锁，2026-11-11 修复）；有背书 → 维护分支
  （fail-safe）。
- **HELD 人工出口**：维护页对 phase=held 且有 attemptId/epoch 背书者提供「放弃
  迁移」（POST /migration/leave，CAS + 二次确认）；孤儿 intent（无背书）不渲染
  （由启动对账兜底）。维护启动分支同样挂载迁移管理器（`_attach_migration_manager`
  传既有控制器复用 boot HELD 现场，2026-11-11 修复）——否则 /migration/status
  与 /migration/leave 在 boot HELD 均 503，出口不可达；`abort_from_held` 直接
  归位 NORMAL（此前委托 abort_prepare 恒受阻，boot/运行期 HELD leave 同症）；
  boot 分支放弃成功后业务面需重启恢复（维护页 abandonRestartHint 提示）。
- 排空双通道（2026-11-14 用户决策：自动停新定时任务+耐心等待在途任务完成再
  迁移）：准入关门即“自动停新任务”（在途任务继续），排空上限
  DRAIN_TIMEOUT_SECONDS=2 小时（定时任务单次可跑数十分钟）；同步短窗
  5 秒内无任务在途则同步完成（既有契约），仍有在途即返回 phase=draining
  由后台线程耐心等待（在途任务远超 HTTP/代理 60 秒超时不能内联），进度经
  免认证进度面自动可见（phase=排空中）。**超时→零副作用安全撤销**
  （abort_drain_timeout：未冻结未快照/无目标写入，归位 NORMAL+清 intent
  防孤儿——生产实证 49075d35/954db6f2 两起“held 等人工”死锁：人工出口
  leave/cancel/resume 依赖尚未持久的 pending manifest=无 API 出口），
  状态面 phase=failed+workerError 呈现；**有目标副作用或 worker 未收尾时
  仍禁止撤销**（保守拒绝保持 HELD）。FROZEN 进入条件：计数归零 + fence
  令牌在握。运维注意：发起前确认无长同步任务在途（否则等待最长 2 小时）。
- 取消语义：排空等待期的取消在任务完成后于 worker 首个检查点生效
  （run_drain 不感知 cancel_requested）。

### 屏障与源保护（§5.2）

- `app/api/maintenance_barrier.MaintenanceBarrierMiddleware`（纯 ASGI）：普通
  模式业务面（`/api/*` 与 `/mcp*`）持 lease；维护模式默认拒**全部普通业务 API
  （含 GET）**与新 MCP/业务 WS→503+`MAINTENANCE_MODE`。放行仅：/health/live、
  /health/ready（自身 503 语义）、静态前端、`/api/v1/maintenance/*`。
- MCP `tools/call` 经准入包装（`McpErrorCode.MAINTENANCE_MODE`）；cron
  `_execute_task`/孤儿两 dispatcher/后台循环经准入包装（维护期跳过且零源写）；
  TaskLogger 维护哨兵（落本地审计，不写源库）。
- 源 fence（`app/services/db_migration/source_fence.py`）：SQLite 专用连接
  `BEGIN IMMEDIATE`；PG REPEATABLE READ+逐表 SHARE 锁（固定顺序、有界
  lock_timeout）。fence 连接只锁/读/释放；锁丢失/漏写→HELD；重启必须重新取
  fence 并核指纹（漂移拒绝）。异库断言：源/目标不可区分即拒（同 inode/host+db），
  HANDOFF_SAME_DB 例外仅显式确认参数。
- 零写 oracle（T18）：SQLite 同连接 `PRAGMA data_version`+内容摘要；PG 独立
  连接 `pg_stat_user_tables` 三元组增量+内容摘要。阳性对照（同主键同计数
  UPDATE）必须令 oracle 失败。

### 维护认证与本地审计（§5.3）

- `/api/v1/maintenance/auth[+/renew|/status]`：只读用户行校验（SQLite mode=ro /
  PG 会话只读）+独立 audience/scope 短期 token（默认 15 分钟，jti 唯一，绑定
  attempt/epoch）；**不走普通 login/refresh 路径**（零源写）；失败限流/撤销/
  重放防护落 `db-migration/maintenance-auth-state.json`（0600+文件锁）；
  缺 seed（无 users 表）→离线恢复，不绕过鉴权。
- 维护 token 不携带 `verify_secret`——普通业务 API 天然拒绝；普通 access
  token 无维护 aud 同样被维护面拒绝（双向不可互用）。
- 本地审计（`db-migration/maintenance-audit.jsonl`，0600 逐行 fsync）：关键
  副作用前先持久化；磁盘满/容量上限→拒绝新危险动作（`LocalAuditUnavailable`）；
  密码/TOTP/token/确认口令一律 `<redacted>`；回放按 event_id 去重（W3 ACK
  归档接线）。

### 取消与 epoch（§6.4）

- `request_cancel` 协作取消 + worker `ack_cancel`（阻塞等 ACK）；epoch 前进
  后晚到回调/ACK 一律拒绝（`StaleEpochError`）；HELD/ABANDONED 无漂移可重绑
  （漂移拒绝保持 HELD）；COMMITTED 终态禁重绑/禁退出。
- **取消 fail-fast（2026-11-11 审查修复）**：worker 已收尾（READY/终态）时取消
  永远等不到 ACK——manager 拒绝（StateConflict→端点 409 包装，phase 不被污染，
  指引提交切换或放弃）；前端协作取消按钮仅在 worker 活跃/即将启动阶段渲染
  （preparing/draining/frozen/importing/verifying），READY 不渲染。leave 在动
  journal 前先拒目标副作用（转 §6.5 discard 流程），不留「journal 已撤销/
  控制器受阻」半途状态。

### A+B 提交/ACK 与同库交接（W3，§7；强制）

- **单一写权威**：db-migration/control.json、attempts/*/manifest.json、
  commit_phase（NONE→PREPARED→COMMITTED→ACTIVATED_ACK 单向）只经
  `db_migration/journal.py` 写（部署文件锁+代次/state_version CAS+原子写+
  fsync）；controller 是运行视图，maintenance-intent.json 仅兼容投影——
  **COMMITTED 决定绝不被残留 intent 或 exit_maintenance 放回 NORMAL**。
- **config RMW 统一锁**：config.yaml 全部写入（init_config_file/activation
  发布/交接）共用 `config_store.config_lock`；原子写保留未知节；受管证据
  损坏禁止默认化重建（T09）。受保护候选/前代 YAML 0600/0700（含 B 凭据，
  绝不进导出/Git）。
- **提交顺序（§7.2）**：候选/前代+PREPARED 先持久 → fsync COMMITTED（本地
  持久决定）→ B 原子发布 active / A 发布去旧候选 → control RESTART_PENDING
  +新代次 → 托管退出。目标 ACK **先**、本地 ACTIVATED_ACK 后、审计归档同
  事务+cursor（spool 回放期间新追加不丢尾部）。
- **托管重启（T16）**：cgroup/INVOCATION_ID 只证明环境不证明重启策略；
  自动退出需 已知适配器 + `BTD_MIGRATION_MANAGED_RESTART=1` 显式 opt-in；
  进程角色验证：systemd 形态拒绝 PID1（误当 init 运行无编排器保证），
  **docker 形态允许 PID1**（容器主进程即常态，opt-in 已声明 restart
  策略，退出交编排器拉起；W6-B 发现①修正）；否则 RESTART_PENDING+手动
  提示（status 同源下发 hintCode=MANAGED_RESTART_MANUAL+hint 原文，前端
  按码本地化）。compose：backend 探针
  /health/control-ready，前端依赖 service_started（维护期静态页可达）。
- **同库交接（§7.3）**：clear=受控 HANDOFF_SAME_DB 交接，仅允许 env 指向
  **同一当前服务库**（同 dialect+samefile/host:port/db），异库拒绝引导新
  迁移；不核历史导入摘要；ACK 用单连接事务（SQLite 同一 BEGIN IMMEDIATE
  核旧 generation→CAS 新；禁跨连接自锁）。
- **discard（§6.5）**：仅 manifest 固定目标+nonce/database_id/对象清单+
  双确认 token；PG 逐清单对象**禁 CASCADE/DROP DATABASE/SCHEMA**，外部
  内容拒；SQLite 仅专属 staging/final（hash/inode 核）；COMMITTED 后禁
  discard。
- **控制端点鉴权（§8）**：`/api/v1/database/*` 屏障放行仅为传输可达；
  每路由 `require_database_control_access` 分派（普通态=普通管理员；维护态
  =维护 token；双向不可互用）；**维护态判定 = 启动维护分支（app.state.
  maintenance_mode）或运行时迁移窗口（controller.in_maintenance），与屏障
  中间件同一面**（W6-B 发现②修正：三重判定不一致会让 COMMITTED 未重启
  窗口旧普通 token 可用而新维护 token 签不到，token 过期后控制面锁死）；
  维护认证服务（app.state.maintenance_auth）在普通启动与维护启动两分支
  均装载，运行时迁移窗口可经 /api/v1/maintenance/auth 签发/续期；维护态
  修改请求携带 attemptId+epoch+stateVersion（CAS）。
- **健康面同源（T15）**：/health/* 的 databaseBackend 取进程导入期有效库
  快照（与 /api/v1/database/status 同源）；control-ready 在运行时迁移窗口
  同样返回 200+businessReady=false（与启动维护分支同语义，W6-B 发现③
  修正：防「已发布未重启」窗口重读 config.yaml 误报新方言）。
- **启动迁移分发（T14/T19）**：migrate_database 的方言分发/db_path/target_url
  面向 bootstrap 有效配置（active 优先、env 回退）——B 模式 active 指向 PG
  而 env 未声明时，升级与版本对账都落在 active 库，不落默认 SQLite
  （W6-B 发现④修正；alembic env.py 经 attributes["target_url"] 消费）。

### 新增静态门禁

- BTD306：`app/` 新文件禁止裸 `asyncio.create_task/to_thread`（存量白名单
  盘点登记）；新代码须走 lifecycle 准入包装或 `register_child` 登记。

### 复核修复批（2026-11-15，审查 W1，强制）

针对 2026-11-15 迁移流程审查（真 PG 实证）的修复批；行为变更点：

- **数据面**：反向 verify 有主键表不再跳过全列内容摘要（原 continue 位于
  主键相同分支内，同计数同 PK 改非 PK 列仍 VERIFIED，真 PG 实测）；finalize
  前断言 counts/digests 覆盖全部业务表（双方言对称）；反向导入 aware
  datetime 先转 UTC-naive（修复非 UTC 会话时区 +8h 数据漂移，真 PG 实测
  users.created_at 偏移 28800s）；正向 verify 目标侧枚举列归一为成员名（与
  源 row_transform 同口径，修复 downloader_settings 正常数据误报不一致）。
- **fence**：manager 强持有 `FenceOwner`（单线程 acquire/verify/release，规避
  SQLite 跨线程限制与 GC 丢锁）；worker READY 前 verify，锁丢失/释放失败 →
  HELD；`PgSourceFence.verify` 改为绑定本 backend PID + 逐表 OID/granted（原
  累计任意会话 ShareLock 可被他者持锁误报，真 PG 实测）。
- **取消与 READY**：`MaintenanceController.conclude_pipeline()` 原子裁决——
  取消先受理 → CANCELLED（内置 ACK）；否则原子发布 READY，此后取消请求 409
  （消除「verify 中取消后 worker 正常完成」的永久 cancelling 竞态）；
  `/migration/cancel` 真正消费 attempt/epoch/state_version CAS。
- **凭据**：`/migration/credentials` 只允许更新密码；非敏感目标字段与
  manifest 固定目标逐字段比对，不一致 409（原实现可整体覆写 target 且候选
  从凭据仓重读，导致候选指向未导入库）。
- **resume**：新增 `POST /api/v1/database/migration/resume`（CAS）：boot HELD
  重新取 fence → 核源指纹（与冻结快照比对）→ 目标 epoch CAS 重绑 → 派
  worker 续跑 checkpoint；补凭据成功 ≠ 恢复完成。
- **反向目标**：final_path 必须绝对路径（发起面拒绝；缺省=配置目录，非 CWD）。
- **激活**：激活代次 G 在 PREPARED 固定（=候选 generation），control/
  receipt.activation_generation/active 同链一致，重复 commit/redo 幂等同 G；
  发布前重算候选 hash 与 PREPARED 摘要比对；`complete_activation` 顺序改为
  目标 ACK → 审计归档 → 本地 ACK（原实现本地 ACK 先行，归档失败后永不补）；
  默认 ACK 从 candidate_active 显式构造目标连接（不再读导入期缓存的
  build_database_url），同一事务核 identity/receipt VERIFIED/nonce 后条件
  UPDATE 恰好一行；幂等重放补归档。
- **启动**：ACTIVATION_COMPLETE 正常启动前核 identity/receipt/generation
  绑定（历史激活缺 generation 容忍并如实返回，不伪造历史验证）；redo 后进程
  缓存配置与已发布不一致 → 不继续普通启动（托管退出重启进新配置，或回维护
  RESTART_PENDING）——防止业务 Session 写回旧源（冷启动实测）。
- **异步引擎**：TLS/CA/池参数与同步侧同源（active 优先，原实现读 env，实测
  active=require → async=prefer、pool 3→10）。
- 回归：`tests/services/test_db_migration_review_fixes.py`（12 例）+ 定向
  164 passed；真 PG 往返/TLS/UI 验收仍以 CI pg-integration 与实机为准。

### SQLite 大库与中断恢复约束

- 纯 `ADD COLUMN` 使用 SQLite 原生加列能力，一次迁移不得为多个新增列逐列调用
  `batch_alter_table`，否则会反复复制整表并扩大部署中断窗口。
- `ADD COLUMN ... REFERENCES` 若 Alembic 尝试额外执行 SQLite 不支持的
  `ALTER CONSTRAINT`，可在 revision 内使用受控原生 DDL，但必须有外键清单和
  `foreign_key_check` 回归；禁止脱离 Alembic 手工改生产库。
- 使用 batch copy-and-move 的 revision 必须覆盖 `_alembic_tmp_*` 中断场景：原表仍在
  时临时表是可重建副本，可由 revision 幂等清理；原表缺失时不得猜测完整性，必须从
  已验证的 pre-migration 备份恢复。
- 大表数据回填必须用真实数据分布检查 `EXPLAIN QUERY PLAN`。关联路径查询须命中
  `canonical_path` 索引，禁止依赖 SQLite 自行选择可能退化的低选择性批次索引。

## 发布后只读验证

```bash
cd backend
python scripts/ratio_migration_report.py \
  --database config/app.db \
  --fail-on-findings
```

报告核对当前 revision、SQLite 完整性、ratio 列类型、CHECK、非法值样本、
零值对账提示和可恢复备份。工具以 immutable 只读模式打开 SQLite，不生成备份
侧车文件。完整两阶段发布与恢复步骤见 rollback-guide。

## 表/字段增删改操作指南（详细）

### 场景 A：新增表

```bash
# 1. 创建 ORM 模型（app/models/<name>.py）
#    class NewEntity(Base):
#        __tablename__ = 'new_entities'
#        id = Column(Integer, primary_key=True)
#        ...

# 2. 在 alembic/env.py 补 import（确保 autogenerate 能感知）
#    from app.models.<name> import NewEntity

# 3. 生成迁移（用临时库避免污染开发库）
DATABASE_PATH=/tmp/autogen.db alembic upgrade head  # 先建 baseline
DATABASE_PATH=/tmp/autogen.db alembic revision --autogenerate -m "add new_entities table"

# 4. 补 docstring 标注（纯加表 = 【可回滚】）

# 5. 审查迁移文件（确认 create_table + 索引 + server_default 正确）

# 6. 测试 upgrade + downgrade 对称性
DATABASE_PATH=/tmp/test.db alembic upgrade head
DATABASE_PATH=/tmp/test.db alembic downgrade -1
DATABASE_PATH=/tmp/test.db alembic upgrade head

# 7. 提交（模型 + env.py import + 迁移文件一起）
```

### 场景 B：新增字段（加列）

```bash
# 1. 改 ORM 模型，加 Column
#    class User(Base):
#        ...
#        avatar = Column(String(500), nullable=True)  # 新增

# 2. 生成迁移
DATABASE_PATH=/tmp/autogen.db alembic upgrade head
DATABASE_PATH=/tmp/autogen.db alembic revision --autogenerate -m "add user avatar column"

# 3. 补标注（加列 = 【可回滚】）
# 4. 审查（确认 add_column 的 nullable/server_default）
# 5. 测试 + 提交
```

### 场景 C：修改字段（改类型/改约束）

```bash
# 1. 改 ORM 模型
# 2. 生成迁移（autogenerate 对类型变更可能检测不全，需手动检查）
DATABASE_PATH=/tmp/autogen.db alembic revision --autogenerate -m "alter user name length"

# 3. ⚠️ SQLite 不支持直接 ALTER COLUMN，alembic 会用 batch_alter_table
#    手动检查迁移文件是否用了 op.batch_alter_table

# 4. 标注【受限回滚】或【不可回滚】（类型变更 downgrade 可能丢数据）

# 5. 重点测试 batch_alter_table 的数据迁移正确性
# 6. 提交
```

### 场景 D：删除字段（删列）/ 删除表

```bash
# 1. 改 ORM 模型（删除 Column 或整个类）
# 2. 生成迁移
DATABASE_PATH=/tmp/autogen.db alembic revision --autogenerate -m "drop deprecated column"

# 3. ⚠️ 必须标注【不可回滚】（删列 downgrade 会丢用户数据）
# 4. CI 会检查：drop_column/drop_table 的迁移必须含标注（lint_btdeck.py BTD401）
# 5. 重点评估：是否有代码仍引用该字段？是否影响 API 契约？
# 6. 提交
```

## 迁移可回滚性标注规范（强制）

每个迁移文件的 docstring **必须**标注可回滚性，便于回滚决策（见 `docs/operations/rollback-guide.md`）：

| 标注 | 含义 | 示例 |
|------|------|------|
| 【可回滚】 | 纯增量，downgrade 安全 | 加表/加列/加索引 |
| 【受限回滚】 | downgrade 可能丢数据，需手工处理 | 数据迁移/默认值变更 |
| 【不可回滚】 | downgrade 会丢用户数据，禁止自动执行 | 删列/改列类型/删表 |

标注示例（迁移文件头部 docstring）：
```python
"""add user_avatar column

【可回滚】纯增量加列，downgrade 安全。

Revision ID: xxxx
...
"""
```

**CI 检查**：`upgrade()` 含 `op.drop_column`/`op.alter_column`/`op.drop_table` 的迁移，
docstring 必须含【不可回滚】或【受限回滚】字样，否则 CI 失败（`lint_btdeck.py` BTD401）。
纯增量迁移（create_table/add_column）不强制标注。

## 后续开发建议

### 日常开发
1. **改模型后立即生成迁移**：不要积累多个模型变更再生成，避免 autogenerate 混淆
2. **用临时库生成迁移**：`DATABASE_PATH=/tmp/x.db`，避免污染开发库的 alembic_version
3. **审查 autogenerate 产出**：autogenerate 不是万能的，尤其类型变更和数据迁移需手动检查
4. **提交前测 upgrade + downgrade**：`alembic upgrade head && alembic downgrade -1 && alembic upgrade head`

### 新增业务表
1. ORM 模型放 `app/models/`，遵循现有命名（`__tablename__` 复数形式）
2. **必须在 `alembic/env.py` 补 import**——否则 autogenerate 检测不到（历史盲区根因）
3. 如需 seed 初始数据，在 `app/data/default_*.py` 加幂等初始化函数，在 `init_db()` 调用

### 存量用户兼容
1. **不要删除 downgrade 函数**——即使标注【不可回滚】，downgrade 函数仍需存在（rollback-guide Level 3 可能用到）
2. **破坏性变更需在 release notes 声明**——告诉用户"此版本不可回滚"
3. **新增字段尽量 nullable 或有 server_default**——避免老代码插入时 NOT NULL 约束失败

### 测试
1. 新增表/字段后，在 `tests/core/test_db_migration.py` 更新 `EXPECTED_HEAD` 和表数断言
2. 迁移含 inspect 守卫的，补"表存在+索引存在"的 no-op 分支测试
3. 破坏性迁移补 downgrade 测试（参考 `test_db_governance_extended.py`）

## 迁移命令

```bash
# 生成迁移脚本（推荐用临时库）
DATABASE_PATH=/tmp/autogen.db alembic upgrade head
DATABASE_PATH=/tmp/autogen.db alembic revision --autogenerate -m "描述"

# 执行迁移
alembic upgrade head

# 降级一步（测试回滚）
alembic downgrade -1

# 查看当前版本
alembic current

# 查看迁移历史
alembic history

# 检查 head 数量（应该只有 1 个）
alembic heads
```

## 相关文档

- [跨环境数据库一致性](./database-consistency.md)
- [版本回滚操作指南](../operations/rollback-guide.md)
- [架构审查报告](../architecture-review.md)
