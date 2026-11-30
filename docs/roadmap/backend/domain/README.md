# backend/domain — 领域目录组

> 按业务领域组织的目录：下载器（downloader）、种子（torrents）、Tracker（tracker）、认证（auth）、用户（user）。各目录含领域 ORM、VO、适配逻辑等。
> 定位方式：`Grep -i <功能词> docs/roadmap/backend/domain/README.md`，命中行即含文件 + 职责，无需 Read 全文。

## 关键词速查

### downloader/ — 下载器领域（9 个文件，⚠ 无 `__init__.py`）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 初始化总控 downloader-init | `initialization.py` | 🔵 下载器初始化与状态轮询总控（连通性检查/全量增量同步/定时任务/qB+Transmission 状态采集；核心类 `DownloaderInitialization` L28；`_set_online_status` 维护 is_online/offline_since 供缓存剔除与速度接口跳过，L1560；延迟探测统一走 `utils/connectivity` 的 TCP/可选 ICMP probe，2026-08-23 起） |
| Transmission 设置 tr-settings | `transmission_settings.py` | `TransmissionSettings`：Transmission 客户端会话设置读写 |
| qB 设置 qb-settings | `qbittorrent_settings.py` | `QBitTorrentSettings`：qBittorrent 应用偏好设置读写 |
| 种子拉取 torrent-fetcher | `torrent_fetcher.py` | `TorrentFetcher`：从下载器拉取种子列表的封装 |
| 统计缓存 stats-cache | `torrent_stats_cache.py` | `TorrentCacheEntry` / `TorrentStatsCache`：种子统计缓存；✨2026-09-25 统计报表 W2：DOWNLOADING_STATES(L32)/SEEDING_STATES(L39)/PAUSED_STATES(L51) 三集合提升为模块级常量（供 report_service 五桶判定复用，get_stats() 行为不变）+ PAUSED_STATES 扩 "paused"（TR stopped 映射后 DB 值，报表按 DB 值分桶的正确性前提；dashboard 现状未漏计——stats 缓存喂的是 TR 原始 "stopped"） |
| 下载器 ORM downloader-model | `models.py` | ORM：`BtDownloaders`（下载器表）+ `DownloaderStatus` 枚举 |
| 异常体系 downloader-exception | `exceptions.py` | 下载器异常体系（`DownloaderSettingsError` + 7 子类） |
| 下载器 VO downloader-vo | `responseVO.py` | 下载器响应 VO（`DownloaderSimpleVO`/`DownloaderResponse`/`DownloaderVO` 等） |
| 下载器请求 downloader-request | `request.py` | 请求 VO（`RequestDownloader`/`UpdateDownloader`/`DownloaderCheckVO` 等） |

### initialization.py 核心（最大文件，2095 行）

- **核心类 `DownloaderInitialization`**（L28）：缓冲式增删 + 快照
- **连通性检查**：`check_port_connectivity`(L266)、`check_downloader_connectivity_with_retry`(L320)、qB/Transmission 认证重试 `_check_*_auth_with_retry`(L396/L444)
- **启动流程**：`startup_event(app)`(L710) → `_async_initialization_tasks`(L736) → `_load_initial_downloaders`(L761) → `_perform_initial_full_sync`(L827)
- **同步任务**：`full_database_sync_task`(L947)、自适应间隔 `_calculate_sync_interval`(L1054)
- **后台轮询**：`periodic_check`(L1430)、`downloader_status_polling_task`(L1453)
- **状态更新**：`update_torrent_stats_smart`(L1721)、`_get_qbittorrent_status`(L1936)、`_get_transmission_status`(L1991)

被 `app/startup/lifecycle.py:541`（2026-09-25 重测）通过 `asyncio.create_task(startup_event(app))` 启动。

### torrents/ — 种子领域（9 个文件，含 `__init__.py`）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 种子 ORM torrent-model | `models.py` | ORM：`TorrentInfo`(L24，含 `__table_args__` 双方言 partial index：hash 唯一 L83 + 信息流 ix_torrent_info_feed L98，`error_reason` Text L36，`auxiliary_seed_count` Integer L39)、`TrackerInfo`(L292)、`TrackerKeywordConfig`(L363)、`TrackerMessageLog`(L449)、`TrackerReannounceConfig`(L538) |
| 审计枚举 audit-enum | `audit_enums.py` | 审计枚举：`AuditOperationType`(L11, 72 成员；✨2026-09-22 实测校准 48→53→55、✨2026-10-17 复测 72，W1/W3 MCP 两项 + MoviePilot 三项 + W5 服务密钥查看/刷新两项为历史漂移补正) + `AuditOperationResult`(L285) |
| 审计 ORM audit-model | `audit_models.py` | ORM：`TorrentAuditLog`(L22) 种子审计日志表 |
| 种子 VO torrent-vo | `responseVO.py` | `alias_camel`(L8) 驼峰别名 + `TorrentInfoVO`(L14)，`error_reason` L39 与 `auxiliary_seed_count` L46 自动输出为 camelCase |
| Tracker VO tracker-vo | `trackerVO.py` | `TrackerInfoVO`(L5) |
| 请求 VO torrent-request | `request.py` | 请求 VO：`Tracker`(L6) / `ModifyTrackerRequest`(L12) |
| 空占位 qb | `qbittorrent.py` | ⚠ **空文件**（0 字节，占位） |
| 空占位 tr | `transmission.py` | ⚠ **空文件**（0 字节，占位） |
| 导出种子模型 torrent-export | `__init__.py` | 导出 `TorrentInfo`/`TrackerInfo`/`TorrentInfoVO`/`TrackerInfoVO` |

### tracker/ — Tracker 领域

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| Tracker 响应 VO tracker-info-vo | `responseVO.py` | `TrackerInfoVO`(L5) Tracker 信息响应 VO |

### auth/ — 认证领域（8 个文件）

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 认证依赖 auth-dependency | `dependencies.py` | 🔵 FastAPI 认证依赖：`AuthenticatedUserInfo`(L23) + `require_authenticated_user`(L83) + `get_current_user`(L102) |
| 认证内核 auth-principal ✨2026-09-05 | `principal.py` | 协议无关认证内核：`AuthenticatedPrincipal`(L29) + `authenticate_access_token(token, db)`(L98)，统一 token→principal 并补 is_active/must_change_password 校验（稳定拒绝原因码），HTTP 依赖语义不变；✨2026-09-22 W5：抽 `build_principal_for_username(username, db, *, token, payload)`(L49)——用户状态加载两路共用（JWT 全链 + MCP 服务密钥路径），密钥路径不传原始密钥（token 空串、payload 仅 auth_method 溯源） |
| JWT/TOTP auth-utils | `utils.py` | JWT + TOTP：`create_access_token`(L58)、`verify_access_token`(L70)、`generate_totp_secret`(L138)、`verify_totp`(L143) |
| 密码/SM4 auth-security | `security.py` | 密码 + SM4：`generate_sm4_key`、`sm4_encrypt/decrypt`、`verify_password`、`get_password_hash` |
| 用户 ORM auth-model | `models.py` | ORM：`User`(L11)、`LoginLog`(L45)、`Config`(L57) |
| 登录限流 auth-login-throttle | `login_throttle.py` | 登录失败限流（进程内单例 `LoginThrottle`，WORKERS=1 前提）：按 username+client.host 键计数，5 次失败锁 15 分钟、累计 10 次锁 1 小时（封顶），密码与 TOTP 验证码错误共用计数 |
| 登录请求 auth-request | `request.py` | 请求 VO：`UserLogin`(L5) |
| 令牌清理 auth-token-cleanup ✨2026-08-18 | `token_cleanup.py` | refresh_tokens 过期记录清理：`CLEANUP_SQL`（过期/撤销超保留期 DELETE）+ 同步函数，供每日 04:30 定时任务调用 |

> `auth/dependencies.require_authenticated_user` 被 **33** 个 endpoint 文件依赖，是认证骨架。

### user/ — 用户领域

| 关键词 | 文件 | 一句话职责 |
|--------|------|-----------|
| 用户请求 VO user-request | `requestVO.py` | 用户请求 VO：`ChangePasswordRequest`(L4)、`TwofactorVerifyRequest`(L12)、`VerifyPasswordFor2FARequest`(L21) |

---

## 关键观察

- **下载器领域是最大复杂度核心**：`downloader/initialization.py`（2095 行）+ `qbittorrent_settings.py` + `transmission_settings.py` 构成下载器管理全链路
- **种子领域 ORM 集中**：`TorrentInfo` / `TrackerInfo` / `TrackerMessageLog` 等核心业务表都在 `torrents/models.py`
- **空文件占位**：`torrents/qbittorrent.py`、`torrents/transmission.py` 为 0 字节空文件
- **`downloader/` 无 `__init__.py`**（实测确认），与其他领域目录不一致

## 第三层详情

- 本分支第三层待后续会话按模式 B 补齐（建议优先级：`downloader/initialization.py` 2095 行）
