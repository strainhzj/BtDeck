# backend/infra — 工具 / 启动 / 迁移

> 横切基础设施：审计日志、加密、日志脱敏、FastAPI 生命周期、应用层迁移、Alembic schema 迁移。
> 定位方式：`Grep -i <功能词> docs/roadmap/backend/infra/README.md`，命中行即含文件 + 职责，无需 Read 全文。

## 关键词速查

### utils/（6 个文件）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 连通性探测 connectivity | `connectivity.py` | 统一下载器探测（dual-mode-client Phase 1.1）：loopback 短路→桌面可选 ICMP（失败/PermissionError 回退）→TCP connect 计时；安卓自动禁 ICMP。`probe_delay_sync`(L160)/`probe_delay`(L189)，被 downloader.py 与 initialization.py 复用 |
| 审计日志 audit-logger | `audit_logger.py` | 🔵 审计日志系统：`_AuditLoggerSingleton`(L32)、`_AuditFormatter`(L283)、`_CompressingRotator`(L305 旧日志压缩)、`get_audit_logger`(L384)、`export_audit_logs_from_db_to_file`(L394) |
| UTC 时间序列化 datetime-utils | `datetime_utils.py` | `serialize_utc_datetime`(L8)：将 DB 中 naive UTC DateTime 序列化为带显式 UTC 的 ISO-8601，供 API 响应模型共用 |
| SM4 加密 encryption | `encryption.py` | 🔵 SM4 加密：`SM4Encryption`(L14) + 模块封装 `get_sm4_encryption`(L159)、`encrypt_password`(L167)、`decrypt_password`(L181)、`encrypt_tracker_url`(L195)、`decrypt_tracker_url`(L209) |
| 字节大小格式化 format-size | `format_size.py` | `format_size`(L11)：字节大小格式化（1024 进制自动选单位、保留 2 位小数），供通知文案等人类可读展示共用 |
| 日志脱敏 log-sanitizer | `log_sanitizer.py` | 日志脱敏：`sanitize_ip`(L18)、`sanitize_username`(L40)、`sanitize_log_message`(L55)、`format_connection_log`(L76)、`should_sanitize`(L100) |

> 加密集中点：`utils/encryption.py`（SM4 主实现）被 `migrations/database_migrator.py`、`services/downloader_adapters/qbittorrent.py`、`api/endpoints/downloader.py` 等复用（2026-10-17 实测修正：`auth/security.py` 为独立 AES-ECB 遗留实现不复用本模块，`downloader/qbittorrent_settings.py` 亦未引用）。

### startup/（2 个有效文件）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 生命周期 lifecycle | `lifecycle.py` | 🔵 FastAPI `lifespan`(L376)：迁移未完成时在 seed/对账/调度器前 fail-fast；桌面成功后对账孤儿隔离状态并恢复扫描/清理任务；Android 仅由 `finalize_android_orphan_jobs`(L336) 终结未完成任务，不创建 dispatcher、不扫描文件系统；✨2026-09-05 新增 `run_process_memory_loop`（6.8 节，SYNC_PROCESS_MEMORY_SAMPLE_SECONDS 门控）周期采样进程 RSS 发射 process_memory 事件并刷新 last-sample 供 /sync 端点透出；采样后按 SYNC_PROCESS_MEMORY_TRIM_ENABLED 触发分配器空闲归还（glibc malloc_trim/bionic M_PURGE，RSS 棘轮变锯齿）；android-server 形态跳过 WAL 快照循环（移动端 profile，is_android_server 门控）；✨2026-09-25 统计报表 W1：新增 `run_speed_sampler_loop`（L124，60s 采样 + 5min hourly 聚合检查 + 每日清理，SpeedSamplerJob 挂 app.state；L563 create_task 启动，关闭阶段取消）；✨2026-10-28 数据库迁移 UI W2：`_startup_maintenance_gate`（L155 起）维护启动分流（受管态/intent 崩溃残留→只读控制面分支：不迁移/不 seed/无后台任务/MCP mark_closed/本地审计+维护认证装载，控制器 HELD 进入）；全部后台循环/一次性任务经 `_acquire_step_admission`/`_run_gated_once` 准入包装（维护期零写零跑）；TaskLogger 维护哨兵（见 app/tasks/logger.py）；✨2026-10-31 W6-B 发现②修正：`_mount_maintenance_control_services`（维护认证+本地审计）改为普通启动与维护启动两分支共用装载器（`_attach_migration_manager` 尾部接线），运行时迁移窗口 /api/v1/maintenance/auth 可签发；✨2026-11-11 孤儿 intent 对账（生产死锁修复）：gate 内 PREPARING intent 且 control 无 pending/journal 无 manifest 背书（begin_prepare 后崩溃窗口，零受管事实）→ 先审计（stale-intent-archived）后归档 maintenance-intent.json.stale-*（archive_stale_intent，maintenance.py）按正常启动；审计不可写/改名失败维持 fail-closed 进维护；✨2026-11-11（续）维护启动分支挂迁移管理器（_attach_migration_manager 传既有控制器复用 boot HELD 现场）——/migration/status、/migration/leave 在 boot HELD 可用（否则维护页放弃出口 503 不可达）；✨2026-11-15 复核修复批 W1：`_startup_activation_redo` 严格化——complete_activation 后核进程缓存配置与已发布有效配置，不一致则不继续普通启动（托管退出重启进新配置，或回维护 RESTART_PENDING；冷启动实测防业务 Session 写回旧源）；gate ACTIVATION_COMPLETE 分支接 bootstrap.verify_active_database_binding（identity/receipt/代次绑定核验，历史缺 generation 容忍）；✨2026-11-15 W3：`_startup_activation_redo` 改为兜底位——委托 `startup/resolution.run_pending_activation_redo` 同一幂等实现（主路径已提至 app.main 导入前），保留进程缓存漂移核验（漂移→RESTART_PENDING+托管退出/维护，绝不沿用旧引擎） |
| 早期启动决议 startup-resolution ✨2026-11-15（W3） | `startup/resolution.py` | 引擎模块导入**之前**的激活决议（R4 深水区，消除旧源漂移）：`run_pending_activation_redo(config_dir, yaml_path=…)`——journal 权威判定（committed_pending_restart）→ ActivationService 幂等补发布（候选 hash 守卫）→ 严格目标 ACK → 审计归档（spool→bt_database_migration_events，event_id 幂等；连接从**已发布配置**现建，禁 import app.database）→ 本地 ACTIVATED_ACK → 清 RESTART_PENDING；返回 completed/nothing_pending/failed（失败保持 COMMITTED 交维护）；`resolve_and_prepare_startup(yaml)`=app.main 顶部入口，绝不抛出；测试 7 例（全链/幂等重放/ACK 失败保 COMMITTED/never-raise/兜底位漂移×2） |
| 路由注册 routers | `routers_initializer.py` | `init_routers(app)`(L6) 注册全部路由 |

### lifecycle.py 管理的流程

**启动阶段**（`lifespan` L376 起，行号 2026-09-25 重测——统计报表 W1 插入 run_speed_sampler_loop L124 等后整体偏移）：
- L403-405：`init_config_file()` + `yaml.reload()`（首次启动写配置并重载；`init_config_file` 本体在 database.py L354，对已存在配置"缺失才补" secret_key/login_status_secret/jwt_secret_key，不轮换已有密钥）
- L413-420：`migrate_database()`（任意运行模式迁移失败或未到 head 均终止）
- L436：`init_db()`（初始数据）；L458：`await init_database_connection()`
- L466：`await reconcile_orphan_file_state()`（幂等对账历史隔离候选）
- L500：`recover_interrupted_orphan_scans()` 将残留 running 批次标记 failed
- L514：`await update_cron_task_status()`；L525：`await cron_executor.start()`
- L536-566：创建下载器、持久化孤儿清理和 queued 扫描恢复、仪表盘统计与速度采样（`run_speed_sampler_loop` L563，statistics-reports W1）、版本检查等后台任务
- L613：`run_process_memory_loop`（SYNC_PROCESS_MEMORY_SAMPLE_SECONDS 门控）

**关闭阶段**（`yield` L636 之后起）：取消恢复任务与各后台循环（含速度采样），关闭孤儿扫描/清理调度器、Cron、下载器 API runtime 与观测任务。
### migrations/ — 应用层数据迁移（3 个文件）

⚠ 区别于 `alembic/`（schema 版本迁移）。本目录是运行时数据/字段迁移（含 SM4 加密字段升级）。

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 迁移总入口 migrator | `database_migrator.py` | 🔵 迁移总入口：`DatabaseMigrator`(L19) + `run_database_migrations()`(L768) |
| 进度字段迁移 progress-migration | `add_torrent_progress_migration.py` | `TorrentProgressMigration`(L13) + `run_torrent_progress_migration(db_path)`(L293)：为种子新增进度字段 |
| 关键词分组迁移 keyword-pool-migration | `keyword_pools_migration.py` | `KeywordPoolsMigration`(L13) + `run_keyword_pools_migration(db_path)`(L192)：关键词分组表迁移 |

### DatabaseMigrator 核心方法（L19，实测行号）

- 入口：`__init__`(L22)、`run_migrations`(L27)
- 迁移登记表：`_create_migration_table`(L87)、`_is_migration_completed`(L100)、`_mark_migration_completed`(L112)
- 三大类别：`_migrate_field_types`(L140)、`_migrate_delete_logic`(L181)、`_migrate_encrypted_fields`(L259)
- 表结构升级：`_migrate_bt_downloaders_table`(L319)、`_migrate_torrent_info_table`(L371)、`_migrate_tracker_info_table`(L452, 带 sm4_key 解密)
- 密码/URL 加密迁移：`_encrypt_passwords`(L528)、`_encrypt_tracker_urls`(L559)、`_get_sm4_key`(L588)
- `generate_migration_sql`(L611)

### alembic/ — Schema 版本迁移

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| Alembic 环境 env | `env.py` | Alembic 迁移环境：`run_migrations_offline`(L72) + `run_migrations_online`(L96)；应用内调用保留现有日志 handler，独立 CLI 仍加载 Alembic 日志；处理 PyInstaller `_MEIPASS`；v1.0.8：模型经 `app/core/model_registry.py` 单点注册与共享连接、独立升级显式事务提交、PG 空库手工 upgrade 守卫与基线降级下限、SQLite 原链不变 |
| Alembic revisions versions | `versions/` | **42 个** revision 文件；当前 head 为 `c8b7a6d5e4f3`（2026-11-30 tracker_host 存量回填：tracker.py 四写端点补 tracker_host + 310 行 NULL host 从 tracker_url 提取 netloc 回填（Python 逐批双方言零差异）+ 域筛选 URL 六回退条件退场（烧 95% 耗时只服务 15 行 NULL-host 脏数据）→ 域筛选 986→~47ms；前一节 b8c9d0e1a2b3=2026-11-29 torrent_info 部分复合信息流索引 ix_torrent_info_feed：PG 切换后 /torrents/getList 默认排序无索引支撑双全表扫+深分页溢盘，本地基准首页 551×；双方言 partial index+同名幂等守卫；前一节 d5e6f7a8b9c0=2026-11-15 tracker_info 去重键收敛到主键：tracker_url/name 实测 930KB 超 PG btree 2704B 行上限——确定性主键回填+4 无界长值列索引与部分唯一索引退场，upsert 统一 ON CONFLICT (tracker_id)；再前一节 a2b3c4d5e6f7=2026-11-10 四列类型对齐真实数据：inode/字节计数 BigInteger、seed_transfer downloader UUID String(36)、task_logs.log_detail Text+写入侧 8000 截断）（见下表；HEAD 声明由 `tests/core/test_db_migration.py` 校验防漂移；末三位为统计报表批迁移——b7d8e9f0a1c2 速度采样两表 → c9e0f1a2b3c4 TR added_date 本地化数据回填（feature statistics-reports-2026-09，均带 inspect 幂等守卫）） |

`env.py` 经 `app/core/model_registry.py` 单点注册全部 ORM 模型（v1.0.8 归位）以确保 autogenerate 检测全部表。

### scripts/ — 运维工具（PG 相关）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| PG 数据迁移 migrate-sqlite-to-pg ✨v1.0.8 ✨2026-10-28（W1-6 服务化） | `migrate_sqlite_to_pg.py` | CLI 薄壳（协议 2.0.0）：`main` L133 保留参数/退出码 0|1|2|3；attempt 绑定持久化（db-migration/attempts/*/attempt.json 0600，resume 凭据不进命令行）；受管 active 存在→fail-closed 提示 --connection-profile（W3）；逻辑在 `app/services/db_migration/sqlite_to_pg.py`（工具 1.1.0 逻辑迁入）；见 docs/database-setup.md |

### alembic/versions/（37 个迁移文件）

| 关键词 | 文件名 | 内容（从命名推断） |
|--------|--------|-------------------|
| ratio 迁移 ratio-migration | `6132b66d14a7_ratio_columns_to_float.py` ✨v1.0.6.25/27 | ratio/ratio_limit 列从 String 迁移到 Float（治本）；v1.0.6.27 加固为"迁移前 `db_backup` 自动备份 + 历史值清洗 + CHECK 约束" |
| ratio 约束 ratio-constraint | `8f4c2d1a9b7e_ratio_value_constraints.py` ✨v1.0.6.27 | 为 ratio/ratio_limit 加 CHECK 约束 `ck_torrent_info_ratio_finite_nonnegative`（有限且非负），拒绝脏值再次入库 |
| 同步游标 sync-checkpoint | `3a4b5c6d7e8f_add_sync_checkpoints.py` | 新增同步 checkpoint 持久化表 |
| 搜索模板表 search-templates | `95ef8bd8b47a_add_search_templates_table.py` | 新增搜索模板表 |
| 通知表 notification | `a0ada9774936_add_notification_table.py` | 新增通知表 |
| 孤儿置信度 orphan-confidence | `f2a7c91b4d6e_orphan_confidence_and_resolved.py` | 增加孤儿候选置信度、已解析状态与相关索引 |
| 孤儿忽略 orphan-ignore | `a1b2c3d4e5f6_add_orphan_ignore_and_canonical_path.py` | 增加孤儿忽略与规范路径字段 |
| 孤儿生命周期 orphan-lifecycle | `b075727f7182_orphan_lifecycle.py` | 孤儿文件生命周期 |
| 孤儿表 orphan-tables | `c3f1a8b7d902_add_orphan_file_tables.py` | 新增孤儿文件相关表 |
| 孤儿清理任务表 orphan-purge-job | `c7d8e9f0a1b2_add_orphan_purge_job.py` | 新增隔离区彻底删除持久化任务表与索引（幂等、可回滚） |
| 孤儿清理任务字段 orphan-cleanup-job | `d8e9f0a1b2c3_add_orphan_cleanup_job_fields.py` | 扩展孤儿清理任务运行字段 |
| Tracker reannounce 表 reannounce-config | `d0e58437af70_add_tracker_reannounce_config_table.py` | 新增 Tracker 重新宣告配置表 |
| downloader 类型修复 downloader-type | `e2a02abcf912_fix_downloader_type_to_integer.py` | 修正 downloader.type 为整型 |
| 孤儿操作日志 orphan-journal | `e6d8a20c41f3_orphan_operation_journal.py` | 孤儿文件操作日志表 |
| 硬链接说明 hardlink-notes | `f9a1b2c3d4e5_orphan_purge_hardlink_notes.py` | 增加隔离区硬链接跳过说明字段 |
| 清理延后计数 purge-delay | `f0e1d2c3b4a5_orphan_purge_delay_count.py` | 增加到期清理因硬链接延后的累计次数 |
| 任务结果新鲜度 task-outcome | `f5e6d7c8b9a0_add_task_outcome_freshness.py` | 增加定时任务最近结果与新鲜度字段 |
| 种子错误原因 torrent-error-reason | `de898cb28172_add_torrent_error_reason.py` ✨2026-08-12 | 为 `torrent_info` 增加可空 Text `error_reason`；历史数据保持空值，upgrade/downgrade 均带列存在守卫 |
| Tracker 判断错峰 tracker-judge-stagger | `4c1d8e7a2b90_stagger_tracker_status_judge_schedule.py` ✨2026-08-12 | 将未自定义的独立状态判断 Cron 从旧计划迁到 `20,50 * * * *`，在 Tracker 同步后 10 分钟执行；upgrade/downgrade 均只命中已知系统值 |
| 孤儿后台扫描 orphan-background-scan | `7b2c9d4e6f10_orphan_scan_background_and_current_detail.py` ✨2026-08-13 | `upgrade`(L58)/`downgrade`(L224)：新增后台扫描/提醒兼容字段与 `current_detail_id`；原生加列、恢复残留 `_alembic_tmp_*`，强制 canonical_path 索引回填；历史 >50000 批次保留提醒状态，不再作为清理锁定依据 |
| 副本预扫描结果表 orphan-hardlink-results | `c8d9e0f1a2b3_add_orphan_hardlink_copy_results.py` ✨2026-08-15 | 纯增量两表：`orphan_hardlink_copy_result`（唯一身份 + scanned_at 索引）与单行游标表；downgrade 直接删表，可回滚 |
| 备份下载器 ID 类型 torrent-backup-id-type | `b6e1c4d9a2f7_fix_torrent_backup_downloader_id_type.py` ✨2026-08-15 | `upgrade`(L50)/`downgrade`(L66)：`torrent_file_backup.downloader_id` Integer→String(36)（与 `bt_downloaders` UUID 主键对齐）；幂等类型探测 + batch 临时表恢复；downgrade 遇不可无损转整数的 UUID 文本时 raise 拒绝破坏性回滚 |
| 副本数快照 orphan-hardlink-copy-count | `d4e5f6a7b8c9_orphan_hardlink_copy_count_snapshot.py` | 【可回滚】`orphan_file` 新增 `hardlink_copy_count` 快照列（`st_nlink - 1`，列表副本数列与 `hardlink_copies=located` 筛选数据源），按 id 分块从预扫描结果回填稳定明细，并附 `ix_orphan_candidate_current_detail_status` 覆盖索引 |
| 路径禁用来源 path-disabled-by | `a7b8c9d0e1f2_add_path_maintenance_disabled_by.py` | 【可回滚】`downloader_path_maintenance` 新增 `disabled_by` 列区分禁用来源（NULL 未禁用/auto 扫描自动禁用/user 手动禁用），存量禁用记录保守标 'user'，防扫描推翻用户意图 |
| 刷新令牌表 refresh-tokens | `a8b9c0d1e2f3_add_refresh_tokens.py` | 【可回滚】新增 `refresh_tokens` 表（双令牌体系）：refresh token 仅存 SHA-256 哈希、使用即轮换（旧记录置 revoked_at）、登出撤销该用户全部记录 |
| 强制改密 must-change-password | `ff42d3402df5_add_users_must_change_password.py` | 【可回滚】`users` 加 `must_change_password` 标志列（server_default '0'），downgrade 直接删列 |
| 清理任务 IP purge-job-ip | `ab68fe061d5b_add_orphan_purge_job_ip_address.py` | 【可回滚】`orphan_purge_job` 新增 `ip_address`（nullable String(64)）：后台异步清理无 HTTP 上下文，任务提交时持久化提交端 IP、执行时透传审计；历史任务行保持 NULL |
| 辅种数量 auxiliary-seed-count | `975dad435c03_add_auxiliary_seed_count.py` ✨2026-08-20 | 为 `torrent_info` 增加 NOT NULL Integer `auxiliary_seed_count`，历史行默认 1；upgrade/downgrade 仅增删该列，可回滚 |
| 孤儿 Schema 漂移修复 orphan-schema-repair | `c1d2e3f4a5b6_repair_orphan_current_detail_id.py` ✨2026-08-23 | 针对版本号已到 `975dad435c03` 但 `orphan_current_candidate.current_detail_id` 实际缺失的存量库，重启时幂等补列、回填稳定明细指针与必要索引；健康库 no-op，受限回滚 |
| 设置模板预设身份键 setting-template-preset-key | `d1e2f3a4b5c6_add_setting_template_preset_key.py` ✨2026-09-19 | setting_templates 加 `preset_key` 稳定身份列（可空+索引）+ 一次性按旧中文名回填（仅 is_system_default=1 恰一行时；歧义/用户同名保持 NULL 不猜，B02）；注意本表 `name` 带 UNIQUE 约束（uq_setting_templates_name）→ 无同名多行歧义，但用户占名时 init 必须跳过插入而不写 key；可回滚；桌面双语 P6-2 子范围，方案见 PLANS/bilingual/system-content.md §2 |
| 预设身份键 preset-key | `b3e5f7a9c1d2_add_search_template_preset_key.py` ✨2026-09-21 | search_templates 加 `preset_key` 稳定身份列（可空+索引，不做唯一约束）+ 一次性按旧中文名回填（仅 is_default=1 恰一行时；歧义/用户同名保持 NULL 不猜，B02）；可回滚（drop 索引与列）；桌面双语 P4 子范围提前，方案见 PLANS/bilingual/system-content.md §1 |
| MoviePilot 集成建表 moviepilot-integration | `053003337878_add_moviepilot_integration_tables.py` ✨2026-09-22 | moviepilot_instance + moviepilot_transfer_history 两表（dev1.0.7 合入，重挂至 d1e2f3a4b5c6 保持单 head，详见 PLANS/merge-dev107-into-dev.md）；自带 has_table 幂等守卫 |
| RSS 订阅建表 rss-subscription | `8fabba8687b0_rss_subscription_feeds_and_articles.py` ✨2026-09-24 | 新增 bt_rss_feeds / bt_rss_articles 两表及索引（(feed_id,guid) UNIQUE 去重）；inspector has_table 幂等守卫（版本戳回退后重升级 no-op，对齐 moviepilot 惯例）；downgrade 对称 drop（feature rss-subscription-2026-09-24） |
| RSS Phase 2 三表两列 rss-phase2 | `d4a7f1c9e2b6_rss_phase2_modes_rules_and_rule_feeds.py` ✨2026-09-24 | 新增 bt_rss_modes / bt_rss_rules / bt_rss_rule_feeds 三表 + bt_rss_articles.added_rule_id / bt_rss_feeds.refresh_interval_minutes 两列；has_table 与列存在双重幂等守卫；downgrade 对称 drop_column/drop_table（feature rss-subscription-phase2-2026-09-24） |
| hash 小写归一 hash-lowercase | `a1f7c9e3d2b4_hash_lowercase_normalization.py` ✨2026-09-23 | 数据迁移：torrent_info.hash / torrent_file_backup.info_hash / sync_checkpoints.cursor_value 一次性 lower()（qB 路径原生小写幂等；TR 存量大写与 qB 小写同库混存导致唯一索引/复合键两套身份）；UPDATE OR IGNORE 防脏数据冲突、inspector 检查缺表容错（漂移库升级不中断）、downgrade no-op；rTorrent 接入前置 P0-D |
| 速度采样两表 speed-samples | `b7d8e9f0a1c2_speed_samples.py` ✨2026-09-25 | 新增 downloader_speed_sample（60s 原始，保留 14d）+ downloader_speed_hourly（整点聚合，保留 730d）两表；inspect 幂等守卫；feature statistics-reports-2026-09 W1 |
| TR added_date 本地化 normalize-tr-added-date | `c9e0f1a2b3c4_normalize_tr_added_date.py` ✨2026-09-25 | 数据迁移（三段式：SELECT JOIN bt_downloaders→Python 侧 replace(tzinfo=utc).astimezone() 本地转换→按复合 PK (info_id, downloader_id, downloader_name) executemany UPDATE）：torrent_info.added_date 从 aware UTC 批量转 naive 本地，与 qB `_parse_qb_epoch` 同构（修复 TR 落库 8h 偏移）；JOIN 不带 dr=0（含软删下载器与回收站行）；downgrade 反向；inspect 守卫 + 文件尾不可重复执行警示；feature statistics-reports-2026-09 W2 |
| 种子列表信息流索引 torrent-feed-index | `b8c9d0e1a2b3_add_torrent_info_feed_partial_index.py` ✨2026-11-29 | torrent_info 部分复合索引 `ix_torrent_info_feed (added_date DESC, info_id, downloader_id, downloader_name) WHERE dr=0 AND deleted_at IS NULL`：精确匹配 /torrents/getList 默认排序，消除 PG 双全表 Seq Scan+深分页溢盘（生产首页 12.9→0.23ms）；双方言 partial index；表存在守卫 + 同名已存在幂等跳过（反射异常保守按「存在」——误判不存在会 CREATE 撞同名阻断启动）；downgrade 删索引；PG 性能修复批 |
| tracker_host 存量回填 tracker-host-backfill | `c8b7a6d5e4f3_backfill_tracker_host_from_url.py` ✨2026-11-30 | 数据迁移：NULL/''/'Unknown' host 行从 tracker_url 提取 netloc 回填（Python 逐批双方言零差异、keyset 分页可重入；urlparse 同源 extract_tracker_host 语义；超长 netloc >VARCHAR(256) 跳过回填保持原值——防 PG 重放 22001 回滚阻断启动）；配套 tracker.py 四写端点补 host + torrent_helpers 域筛选 URL 六回退条件退场（986→~47ms）；downgrade 不恢复；tracker 域筛选治理批 |

> v1.0.6.27 ratio 迁移加固的相关文档：[../../docs/constraints/database-migration.md](../../../backend/docs/constraints/database-migration.md)（含 ratio 列迁移约束条款）、[../../docs/operations/rollback-guide.md](../../../backend/docs/operations/rollback-guide.md)（Level-1/2 回滚步骤）。诊断/报告工具：[app/core/ratio_data_diagnostics.py](../../../backend/app/core/ratio_data_diagnostics.py) + [scripts/ratio_migration_report.py](../../../backend/scripts/ratio_migration_report.py)。

---

## 关键观察

- **迁移双轨**：`app/migrations/`（应用层数据/字段迁移，运行时执行）与 `backend/alembic/`（schema 版本管理）并存 → 详见 [../../backend/docs/architecture-deep-dive.md](../../../backend/docs/architecture-deep-dive.md) "二、数据库迁移双轨"
- **生命周期串联**：`startup/lifecycle.py` 是启动总控，串联 DB 初始化、调度器、下载器初始化、看板统计等
- **加密集中点**：`utils/encryption.py` 是 SM4 主实现，被多个领域复用

## 第三层详情

- 本分支第三层待后续会话按模式 B 补齐（建议优先级：`utils/audit_logger.py` 545 行、`migrations/database_migrator.py` 776 行）
