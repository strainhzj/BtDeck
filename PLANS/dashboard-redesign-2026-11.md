# 仪表盘风格改造（一期：对齐 BitMatrix 视觉与 Widget 布局）

> **状态**: 🚧 一期 W1~W5 全量交付（2026-11-03 feature 分支 `feature/dashboard-redesign-2026-11` 5 提交；门禁全绿——后端受影响面 2075 passed/mypy·black·flake8 净，前端 typecheck 净/build/Jest 155 套 2128 例/echarts gz 199.31KB；待用户实机浏览器验收后定合并；v2 为 2026-11-03 经 plan-reviewer 子代理审查后修订版，两处 Blocker 事实前提已回用户重新确认）
> **提出**: 2026-11-03
> **拟定 feature 分支**: `feature/dashboard-redesign-2026-11`
> **验收示意图**: `design-mockups/dashboard-bitmatrix-style.html`（用户已验收样式，已随决策同步：无"较昨日"、任务=已启用、无实际分享率、异常待办标二期）
> **来源**: 竞品 kuanghom/bitmatrix-web 镜像逆向分析（2026-11 会话）

---

## 1. 背景与目标

当前首页 `frontend/src/views/dashboard/index.vue`（1002 行单文件）为固定四段式：4 张 emoji 图标统计卡 → 下载器卡片网格 → 活动时间线 → 快捷操作，无图表、无实时感、无布局能力。

目标：对齐 BitMatrix 首页的三层体验，但**保持 BtDeck 设计语言**（翡翠绿主题体系、Lucide 图标、Element 组件、Fira 字体、i18n 双语、Vue 2 Options API 硬约束）：

- **L1 视觉皮肤**：细描边低阴影卡片、KPI 大数值行、设计令牌化（沿用 `theme-variables.scss` 三主题：翡翠绿/活力橙/石墨灰）
- **L2 Widget 仪表盘**：组件化 widget 族 + 12 列网格 + 预设档位（概览/聚焦/脉冲/自定义）+ 编辑模式（拖拽排序/列宽调整）
- **L3 实时大屏**：`/dashboard/screen` 沉浸页（KPI 条 + 吞吐波浪 + 链路雷达 + 活跃任务播报），echarts/CSS 实现（不移植 BitMatrix Canvas 代码）

## 2. 用户决策记录（2026-11-03，含审查后修正，约束全部批次）

| # | 决策 | 实现（v2 修正后） |
|---|------|------|
| 1 | 定时任务 KPI 显示 **"已启用"口径** | 审查发现原前提错误（`task_status=1` 为执行态"运行中"，启用字段是独立 `enabled` Boolean，证据 `cron_models.py:20-33`）；修正实现为缓存 job 内轻量 SQL `COUNT(*) WHERE dr=0 AND enabled=true`，响应 `tasks` 新增 `enabled` 键（现有 total/running/stopped 三键保留不动，零破坏） |
| 2 | **不接受**为"较昨日"新增每日快照表 | 全站无"较昨日"delta；无新表 |
| 3 | **缺的数据源先不做**（二期缓行） | 异常待办 widget（磁盘水位捕获/断速种子出口/Tracker 失效聚合）、布局账号级持久化（新表）、任务执行态/next_run_time 均不入一期 |
| 4 | **不做实际分享率**（审查后补充，回应 Blocker B-2：TorrentInfo 无 uploaded/downloaded 列，Σ聚合不可行） | 实例健康卡与大屏移除 ratio；健康环改用"在线状态+速度活跃度"前端推导；ratio 的落库/换源方案列入二期备选 |

> 解释口径：决策 #3 按"真缺数据源的项"理解。状态分布五桶/站点分布两项属"数据已在库、仅缺轻量出口"的 S 级扩展，保留在一期（经审查 M-1/M-4 修正口径后实施）。

## 3. Widget → 归属期映射（示意图 13 卡全收口，回应审查 M-3）

| Widget（示意图 data-id） | 归属 | 数据源（一期全部为现有端点/缓存扩展） |
|---|---|---|
| KPI 行（4 卡，恒显于网格外） | 一期 | dashboard 现有六段 + W1 `tasks.enabled` |
| 实例健康 `health` | 一期 | downloaderList（snake_case `downloader_list`）；无 ratio（决策 #4） |
| 速度曲线 `spark` | 一期 | active-torrents 前端 3s 采样累积 |
| 状态分布 `statusPie` | 一期 | W1 `statusBuckets`（M-1 修正口径） |
| 今日流量 `traffic` | 一期 | `/reports/speed/history?range=24h` 分钟级 raw（M-2 修正口径，前端积分） |
| 站点分布 `sites` | 一期 | W1 `siteBuckets`（M-4 定义口径） |
| 热门种子 `hot` | 一期 | active-torrents 前端排序 |
| 定时任务 `tasks` | 一期 | cron 列表 + W1 `tasks.enabled` |
| 最近活动 `activity` | 一期 | dashboard `activities` 现有 |
| 快捷操作 `quick` | 一期 | 纯前端 |
| 链路雷达 `radar` | 一期（W2 清单补入） | downloaderList（纯前端绘制） |
| 吞吐管道 `tubes` | 一期（W2 清单补入） | system 总速度 |
| 实时脉搏 `hero` | 一期（W2 清单补入） | system 总速度 + active-torrents |
| 异常待办 `issues` | **二期**（示意图已标"二期缓行"） | 依赖磁盘捕获/断速出口，见 §4 |

## 4. 一期范围

### W1 后端 S 级扩展（1 会话）

> 前置确认项（实现第一步）：`DashboardStatsJob` 现为零 DB 查询（纯读缓存属性），并入 DB 聚合需确认 job 框架注入 `AsyncSession` 的方式（参照其他 scheduler 任务的 DB 获取模式），确认后再动工。

收敛进现有 `DashboardStatsJob`（60s 缓存，`app/tasks/scheduler/dashboard_stats.py`）与 `GET /api/v1/dashboard` 响应，**前端仍一次请求**：

1. **五桶状态分布 → `torrents.statusBuckets`**（审查 M-1 修正口径）：
   - 桶名对齐 `report_service._status_bucket`：`error / downloading / seeding / paused / other`
   - SQL 用 CASE 表达式内联状态集合（状态值域参考 `torrent_stats_cache.py:32-51` 的 15+ 状态），**`has_tracker_error` 优先判 error**（与报表双输入口径一致），非裸 `GROUP BY status`
   - 验证：定向 pytest 与 `/reports/overview` 五桶计数**对拍一致**
2. **站点分布轻聚合 → `torrents.siteBuckets`**（审查 M-4 定义口径）：
   - 口径：`tracker_host` 去端口分组，计数 = 去重后种子数；Top N + 其他；**显示名直接用 host**（tracker_mapper 仅支持 host 提取，无主域名/站点名映射，示意卡片中的站点别名不在一期范围）
   - 性能：`tracker_host` 无索引、JOIN 行数≈种子×tracker 数，**该聚合降频至 5 分钟**（独立于 60s job 的节流时间戳）
   - 与报表 D14（文件口径+主种去重+多站各计）的差异写入代码注释与接口文档
   - 验证：pytest 覆盖"一种子多 tracker"与辅种副本场景
3. **定时任务启用计数 → `tasks.enabled`**（决策 #1 修正实现）：
   - `SELECT COUNT(*) FROM cron_task WHERE dr=0 AND enabled=true`
   - 现有 `total/running/stopped` 三键保留原语义不动（`running` 即 `task_status=1` 执行态，常态≈0，前端一期不消费）
   - 验证：pytest 钉"KPI enabled 计数 = 任务页启用态列表数"
4. ~~实例分享率 ratio~~ **删除**（决策 #4，Blocker B-2）

不新增表、不新增端点、不改 CommonResponse 结构；响应键名保持现有 snake_case 风格（`downloader_list` 等，前端契约同步）。验证：定向 pytest（缓存 job 扩字段 + 端点响应契约）+ mypy/black/flake8。

### W2 前端仪表盘骨架（1~1.5 会话）

1. `index.vue`（1002 行）拆分为组件族（目录 `views/dashboard/components/`，沿用 torrents/tasks 的 components/ 先例）：
   - `DashboardGrid.vue`（12 列网格 + 编辑模式状态机：拖拽排序/列宽循环 3-4-6-8-12/恢复默认；一期布局持久化仅 localStorage——多标签页不做实时同步，行为注明为"最后保存者生效"；**账号级同步留二期**）
   - `DashWidget.vue`（卡片壳：grip/标题/tag/操作区）
   - `KpiCard.vue` ×4（下载器在线/活跃种子/定时任务已启用/系统总速度；无 delta 芯片，活跃种子显示 下载+做种 拆分芯片）；**KPI 行恒显于网格外，不参与预设/编辑**（与示意图行为一致）
   - widget 卡 12 张（§3 一期清单）：`InstanceHealthCard / SpeedSparkCard / StatusDonutCard / DailyTrafficCard / SiteBarsCard / HotTorrentsCard / CronTaskCard / ActivityTimelineCard / QuickActionsCard / RadarCard / ThroughputTubesCard / HeroPulseCard`
2. 预设档位：`overview / focus / pulse / custom`（custom 自动进入编辑模式），前端常量配置，引用卡全部来自上表一期清单
3. 视觉皮肤：`styles/dashboard-theme.scss` 设计令牌（沿用 `--color-*` 体系）；emoji 全部替换 Lucide 图标
4. 保持 Options API + class-component；数据源仍为单一 `getDashboardData()` + `getActiveTorrents()` 轮询

### W3 图表与实时卡（1 会话）

1. echarts 深路径（复用 `components/charts/EChart.vue` 封装，维持 gz <200KB 预算红线，build 后实测写入验证记录）：
   - 速度曲线（前端 3s 采样累积 60 点，双线渐变面积）
   - 今日流量分时（**审查 M-2 修正口径**：`/reports/speed/history?range=24h` 返回分钟级 raw + 滚动 24h 窗——前端按小时分桶、速度×3600s 积分成字节数、窗口裁剪；**文案用"近 24h"不用"今日"**；Jest 覆盖跨 0 点场景）
   - 状态分布环形图（W1 statusBuckets，五桶含 other）
   - 站点分布横向条形（W1 siteBuckets，显示名=host）
2. 热门种子：active-torrents 前端按速度排序 Top5；实例健康行复用 downloader_list（在线状态+速度活跃度驱动健康环，无 ratio）

### W4 大屏沉浸页（1~1.5 会话）

1. 新路由 `/dashboard/screen`（`titleKey` 登记 + 大屏仅桌面，不配移动路径映射）
2. 全屏组件 `DataScreen.vue`：深色画布变量独立于应用主题（`--screen-*`，不动 `theme-variables.scss` 暗色预留）
3. **大屏 KPI 条对齐一期可交付项**（审查 M-3）：下载速度/上传速度/活跃种子/今日上传（近 24h 口径）/已启用任务/系统运行时长——不含分享率（决策 #4）与异常数（二期）
4. 吞吐波浪（echarts lines 动态系列或 CSS+canvas 正弦）+ 链路雷达（echarts graph 或 canvas）——实现择优在 W4 动工时定，两方案都不新增依赖；活跃任务播报滚动（active-torrents）+ 时钟
5. 3~5s 轮询驱动（复用现有端点；SSE 推送留二期以后另立项）
6. 交互：仪表盘头部入口按钮；Esc/按钮退出；`route query` 持久化参照趣味报告沉浸页先例

### W5 i18n + 测试 + 门禁收尾（1.5 会话，审查 m-6 上调）

1. `i18n/dashboard.ts` zh/en 双语全量新键（预估 60~100+ 键：组件文案/预设名/编辑提示/aria/空态/错误态），过 `i18n-leftover-guard` 与键可达性门禁
2. Jest：DashWidget 壳/预设切换/编辑模式交互（拖拽/列宽/恢复默认）/各图表卡空态与错误态/大屏开关/跨 0 点流量分桶；KPI 与 tasks 文案钉"已启用"口径；预估新增 8~12 套 spec
3. 刷新 `feature_list.json` / `progress.md` / roadmap（views、styles、api 分支行）
4. 全量验证：`typecheck/lint/build` + 全量 Jest 不回退（141 套基线）+ 后端定向 pytest + `./init.sh`

## 5. 二期缓行清单（本期明确不做）

| 项 | 依赖 | 触发条件 |
|---|---|---|
| 异常待办 widget（Tracker 失效/磁盘水位/同步失败/断速聚合端点） | 磁盘捕获需进 downloader 缓存对象（触碰 core，需专项回归）；断速计数从 torrent_speed TTL 队列导出 | 用户需求或磁盘告警立项 |
| 实例分享率 ratio（落库列或调下载器 transfer API 换源） | 决策 #4；Blocker B-2 证据（TorrentInfo 无 uploaded/downloaded） | 需要分享率展示时三选一再决策 |
| 布局账号级持久化（`dashboard_layout` 表 + Alembic + GET/PUT + sanitize） | 新表；决策 #3 | 用户要求跨设备同步时 |
| 任务执行态/next_run_time（APScheduler get_jobs 出口） | 决策 #1 保留启用态口径；执行态字段现成（task_status） | 需要真实执行态时 |
| "较昨日"基线 | 决策 #2 已拒绝新表 | 有历史基线数据源复用时再议 |
| SSE 实时推送通道 | 后端无通道 | 大屏/列表实时性立项时（参考签名去重设计） |

## 6. 风险与约束

| 风险 | 缓解 |
|---|---|
| echarts 包体超预算（<200KB gz 红线） | 全部深路径按需引入；build 后实测写入验证记录 |
| statusBuckets/siteBuckets 与报表口径漂移 | W1 对拍 pytest（五桶 vs `/reports/overview`）；siteBuckets 差异注释 |
| siteBuckets 查询耗时（tracker_host 无索引全表扫） | 降频 5min + TopN 截断；SQLite 部署实测确认（实现时量级验证） |
| DashboardStatsJob 注入 DB 会话方式未知 | W1 第 0 步前置确认，参照既有 scheduler 任务模式 |
| 拖拽在 Element UI 滚动容器内的兼容 | 一期仅原生 HTML5 DnD 排序+列宽循环（示意图已验证形态） |
| localStorage 布局多标签页不一致 | 一期明确"最后保存者生效"行为并写入文案，不做 storage 事件同步 |
| i18n 双语工作量放大 | 文案在 W2/W3 同步落键，不后补；W5 预算已上调 |
| Options API 改造遗漏响应式 | 组件拆分后逐卡 spec 验证数据更新路径 |

## 7. 验收标准（Definition of Done）

- [ ] W1 后端：定向 pytest 通过——statusBuckets 与 `/reports/overview` 对拍一致；siteBuckets 多 tracker/辅种场景；`tasks.enabled` 与任务页启用数一致；`GET /dashboard` 新增三段且缓存刷新节奏符合（60s/5min 双节流）
- [ ] W2~W3：首页按示意图渲染（KPI 行/12 卡/预设四档/编辑模式拖拽与列宽），三主题色切换无样式破损，无 emoji 残留，无 ratio 展示
- [ ] W4：`/dashboard/screen` 沉浸页可进退（Esc），波浪/雷达/播报按轮询数据更新，KPI 条六项与一期数据源一致
- [ ] 文案零硬编码（双语键全配），`i18n-leftover-guard` 通过
- [ ] 前端 typecheck/lint/build + 全量 Jest ≥141 套全绿；后端 mypy/black/flake8 净；`./init.sh` 通过
- [ ] feature_list.json / progress.md / roadmap 同步

---

## 修订记录

- **v1（2026-11-03）**：初稿。
- **v2（2026-11-03）**：按 plan-reviewer 审查修订——Blocker B-1（task_status 语义，决策 #1 实现改 enabled 计数）、B-2（ratio 不可行，新增决策 #4 删除）；Major M-1（五桶 CASE 口径+对拍）、M-2（流量分钟级/滚动窗/积分，文案改"近 24h"）、M-3（新增 §3 widget→归属期映射表，radar/tubes/hero 入 W2，大屏 KPI 对齐）、M-4（siteBuckets 口径定义+降频 5min+显示名=host）；Minor（snake_case 注明、AsyncSession 注入前置确认项、W5 上调 1.5 会话、localStorage 行为注明）。
