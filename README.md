# BtDeck — 自托管多下载器全栈控制台

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Release](https://img.shields.io/badge/Release-v1.0.7-blue)](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.7)
[![Online Demo](https://img.shields.io/badge/Online%20Demo-demo.btdeck.cc-2ea44f)](https://demo.btdeck.cc/)
[![Python](https://img.shields.io/badge/python-3.12+-brightgreen)](https://python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.140-green)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/vue-2.6.12-brightgreen)](https://vuejs.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?logo=docker)](https://hub.docker.com/r/strainthomas/btdeck-backend)

**简体中文** | [English](./README_EN.md)

**BtDeck** 是一个自托管（self-hosted）的 BitTorrent 多下载器全栈控制台：把 qBittorrent 与 Transmission 统一纳入同一个 Web 控制台，一站式解决多客户端种子分散管理、磁盘孤儿文件堆积、大量种子场景下的性能与安全运维等痛点。内置 MCP 服务，Claude Desktop、Cursor 等 AI 工具可直接接入管理。

## 在线 Demo

免登录在线体验：**[demo.btdeck.cc](https://demo.btdeck.cc/)**

## 截图预览

<!-- 截图补充方式：将图片放入 docs/images/ 后，把下表"占位路径"替换为 ![说明](docs/images/xxx.png) 即可。 -->

| 展示内容 | 占位路径 | 建议规格 |
|---|---|---|
| 桌面仪表盘 | `docs/images/dashboard.png` | ≥1280×720，PNG 或 GIF |
| 种子列表 / 孤儿文件管理 | `docs/images/torrents-orphan.png` | ≥1280×720 |
| 统计报表 / MCP 服务 | `docs/images/statistics-mcp.png` | ≥1280×720 |
| 移动端界面（PWA / 安卓） | `docs/images/mobile.png`（可 2–4 张并排） | 竖屏约 9:19 |

## 核心功能

**多客户端与种子管理**

- qBittorrent / Transmission 混合接入：多个下载器统一在一个界面管理，支持批量操作、分组与标签、辅种（cross-seed）数量展示
- 下载状态自动刷新（约 5 秒轮询），速度与进度一目了然
- 孤儿文件治理：自动扫描不属于任何下载器的磁盘文件，硬链接甄别、置信度标记与忽视名单辅助判断，删除前先进隔离区，误删可从回收站恢复
- 种子详情：文件 / 节点页签（排序与模糊搜索）、Tracker 消息查看、单种转移与保存路径修改

**搜索与自动化**

- 高级搜索与查询模板：常用条件保存为模板一键套用，系统内置常用预设
- Tracker 异常识别：种子列表「Tracker 异常」标签一眼定位汇报出错的种子并可查看错误原因；Tracker 关键词与批量重宣告
- RSS 订阅自动下载：BtDeck 自建引擎 / qBittorrent 原生代理双模式；关键词包含/排除（支持正则）；定时错峰刷新 + 每源自定义间隔，命中自动推送下载器
- 定时任务体系：任务超时强杀、真取消与下载器级熔断

**MCP 服务（AI 智能体接入）**

- 内置 MCP（Model Context Protocol）服务，Claude Desktop、Cursor 等 AI 工具可直接连接 BtDeck 进行管理
- 内置六项工具：仪表盘查询、高级搜索、查询模板创建、种子等级标记、定时任务触发、添加种子
- 登录账号 / 独立 API Key 双认证（密钥可查看与轮换）；只读 / 写入 / 高风险三级风险分级，全局总开关 + 逐能力开关
- Tracker 地址与服务器路径自动脱敏，AI 侧不会拿到隐私信息

**统计报表**

- 「统计」中心：总览 / 趋势 / 做种 / Tracker 四大页签共 13 项正式报表
- 独立沉浸式趣味报告：火种预警、成就勋章、年度报告、白嫖慈善榜
- 文件优先口径：辅种种子不计入库存，分享率支持按种子 / 按文件双口径；速度历史趋势可查

**安全、性能与多端**

- 安全认证：JWT + TOTP 二次验证；SM4 国密算法加密敏感数据
- 大种子量内存优化：10 万种子同步内存峰值从约 270MB 降至 36MB（实测口径见 [`backend/app/version.py`](./backend/app/version.py) v1.0.6 发布说明）
- 运维排查：`/health/diagnosis` 一键导出故障诊断快照
- 多端覆盖：桌面 Web（中英双语）、移动 Web（PWA）、安卓 App 双模式（伴侣模式证书指纹钉扎 / 本机服务端模式）、Windows EXE / Linux DEB&RPM / Docker

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12+ / FastAPI 0.140 / SQLAlchemy 2.0 / SQLite |
| 前端 | Vue 2.6 / TypeScript / Element UI / Vuex |
| 移动端 | Android App（双模式）/ PWA |
| 部署 | Docker Compose / PyInstaller / Inno Setup / fpm |

## 快速开始

### Docker Compose 一键启动（推荐）

```bash
git clone https://github.com/strainhzj/BtDeck.git
cd BtDeck
docker compose up -d --build
```

访问 http://localhost:8080（默认 8080，可用环境变量 `BTDECK_PORT` 调整）。

> **首次登录**：默认账号 `admin` / `admin`，系统会强制要求修改密码。
> **安全加固**（公网/跨网络部署必做）：复制 `.env.example` 为 `.env`，按注释设置
> `DEV=false` + `SECRET_KEY` + `ALLOWED_HOSTS` 三件套（缺一容器拒绝启动），
> 并启用 TLS——参考 `deploy/nginx-tls.conf.example`（默认纯 HTTP 部署下
> 登录口令与 token 明文传输，可被网络嗅探）。

### 其他安装方式

<details>
<summary><strong>Windows EXE / Linux DEB&amp;RPM / 源码运行</strong>（点击展开）</summary>

**预编译安装包**：从 [GitHub Releases](https://github.com/strainhzj/BtDeck/releases) 下载 Windows 安装版 / 便携 EXE 与 Linux DEB / RPM（官方制品附带 SHA256 校验文件）。

**Android APK**：需自行构建，见下文[安装包构建](#安装包构建)。

**从源码运行（开发）**：

```bash
# 后端
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 5001

# 前端
cd frontend
npm install
npm run serve
```

| 服务 | 地址 |
|------|------|
| 前端 | http://localhost:8080 |
| API | http://localhost:5001 |
| API 文档 | http://localhost:5001/docs |

</details>

## 版本历史

| 版本 | 主题 | 发布日期 | 状态 |
|------|------|----------|------|
| v1.0.8 | PostgreSQL 双数据库与迁移 + 仪表盘改造 + 同步链路修复 | - | 发布准备中 |
| v1.0.7 | MCP 服务接入 + 统计报表中心 + RSS 订阅自动下载 + 双语收口 | 2026-10-27 | 已发布 |
| v1.0.6 | 安卓客户端 + 移动端全面移动化 + 桌面中英双语 + 发布工程加固 | 2026-09-21 | 已发布 |
| v1.0.5 | 孤儿文件管理 + 查询模板 + 安全加固 + 大量问题修复 | 2026-08-21 | 已发布 |
| v1.0.4 | 实时速度监控 + 通知中心 + 活动种子筛选 | 2026-06-05 | 已发布 |
| v1.1.0 | 自动化运维 | - | 计划中 |

> 产品发布号以 [`release/release-config.json`](./release/release-config.json) 为唯一输入（含 `backend/app/version.py` 等六处由发布门禁强制一致）；`feature_list.json` 与 `PLANS/` 中的 v1.0.x 为内部里程碑编号，与发布号相互独立。

### v1.0.7 更新亮点（2026-10-27）

- **MCP 服务与 AI 智能体接入（新增）** - 内置 MCP（Model Context Protocol）服务，Claude Desktop、Cursor 等 AI 工具可直接连接 BtDeck 进行管理；全局总开关 + 逐能力开关，风险分级（只读/写入/高风险）与能力说明一目了然；统一认证支持登录账号与独立服务密钥（API Key）两种方式，密钥支持查看与轮换；内置六项工具：仪表盘查询、高级搜索、查询模板创建、种子等级标记、定时任务触发、添加种子；Tracker 地址与服务器路径自动脱敏，AI 侧不会拿到隐私信息
- **统计报表中心（新增）** - 新增顶级菜单「统计」：总览、趋势、做种、Tracker 四大页签共 13 项正式报表；独立沉浸式「趣味报告」：火种预警、成就勋章、年度报告、白嫖慈善榜；报表采用文件优先口径：辅种种子（名称与大小相同、仅 Tracker 不同）不计入库存，分享率支持按种子/按文件双口径；速度时间采样常驻任务，历史速度趋势可查
- **RSS 订阅自动下载（新增）** - 全新 RSS 订阅功能，双模式可选：BtDeck 自建引擎 / qBittorrent 原生 RSS 代理；自动下载规则支持关键词包含/排除（支持正则）、目标下载器、保存路径与标签，保存即回填匹配推送；定时错峰刷新 + 每源自定义刷新间隔，命中文章自动推送下载器
- **桌面中英双语全量收口** - MCP 等新增页面与提示全部纳入中英双语；后端错误改用稳定错误码（reasonCode）+ 固定文案，两种语言下提示一致可读
- **界面与交互** - 系统设置页改为左侧垂直导航；添加种子弹窗全新设计：拖拽上传、下载器在线状态徽章、路径建议富展示、跳过校验警示卡，三端共用；查询模板菜单归入「种子管理」组
- **删除安全** - 等级 1 删除时若下载器离线，追加二次确认，可选择仅删除 BtDeck 记录、保留数据文件与下载器侧任务
- **稳定性修复** - 修复 qBittorrent 5.0+ Tracker 地址采集污染（SDK 对象属性误触发导致 tracker 异常拼接）并提供存量数据清理能力；批量添加种子收口并发通道；新增通用种子定位服务，添加链路即时刷新 Tracker
- **工程与工具链** - 全链统一 Python 3.12（Docker / CI / 打包）；前端依赖瘦身，npm 包减少约 90 个；发布门禁体系全面落地（版本一致性、制品等价、安装生命周期、SBOM 安全扫描）

> 完整更新日志以 [`backend/app/version.py`](./backend/app/version.py) 为准，另见 [GitHub Release v1.0.7](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.7)。本次升级包含数据库结构变更（RSS 订阅、速度采样、种子哈希归一等），首次启动时自动完成迁移。

### v1.0.6 更新亮点（2026-09-21）

- **安卓客户端（新增）** - 全新 BtDeck 安卓 App：既可作为「伴侣模式」连接并管理远程 BtDeck 服务器（服务器连接向导、健康探测、凭据记忆与会话恢复、证书指纹钉扎校验防中间人），也可切换为「本机服务端模式」在手机上直接运行完整后端与前端，无需电脑即可随时启停（启动预热优化后约 3~5 秒可用）；全程移动端界面，支持应用内文件选择、返回导航与品牌化 UI
- **移动端网页版** - 手机浏览器访问自动进入全新移动版：仪表盘、种子列表与详情、下载器监控、Tracker 关键词、查询模板、回收站、审计日志、孤儿文件、系统设置等页面全部移动化；支持 PWA 安装、手势操作（标签页滑动切换、抽屉手势）、下拉刷新、无限滚动与空态引导；高级搜索重构为移动原生交互（摘要卡片 + 底部条件编辑弹层）
- **桌面中英双语** - 桌面 Web 全量支持中文/英文切换（登录页与顶栏入口，自动识别浏览器语言并记住偏好）；查询模板内置预设、通知事件、表单校验错误等随语言本地化
- **性能与稳定性** - 大规模种子场景内存治理：10 万种子同步内存峰值从约 270MB 降至 36MB，Tracker 重宣告从全量加载降至 5MB；安卓本机服务端内存稳态从 2.2GB 降至 400~700MB；定时任务超时强杀、真取消与下载器级熔断；修复断速种子状态振荡、批量添加偶发数据库锁死等多项缺陷
- **安装包与部署** - 四类制品（Windows EXE/安装版、DEB、RPM、Docker 镜像）统一版本号与构建溯源，健康接口可查产品版本与源码提交；Linux 单二进制同时兼容 Debian 12 与 Rocky Linux 9，DEB/RPM 升级不再中断服务
- **运维与排查** - 新增故障诊断导出（`/health/diagnosis`）一键导出状态快照；Docker 镜像统一 UTC 时区与构建身份标签
- **种子管理增强** - 种子详情新增文件/节点页签（排序与模糊搜索）；移动端支持辅种数量展示、单种转移、修改保存路径、添加种子「跳过校验」选项

> 完整更新日志以 [`backend/app/version.py`](./backend/app/version.py) 为准，另见 [GitHub Release v1.0.6](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.6)。

### v1.0.5 更新摘要（2026-08-21）

- 孤儿文件管理、查询模板、种子列表增强（「Tracker 异常」标签、列宽自由拖动、多下载器/多状态组合筛选）、账号安全加固、多下载器同步性能优化，并新增 Windows / Linux 桌面安装包。
- 修复 qBittorrent 下载/做种状态显示颠倒、做种数据统计错误、回收站网络路径文件清理失败等一批缺陷。

> 完整更新日志见 [GitHub Release v1.0.5](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.5) 与 [`backend/app/version.py`](./backend/app/version.py)。

详见 [PLANS/](./PLANS/)。

## 代码路线图

本项目在 `docs/roadmap/` 下维护一份**渐进式披露的多文件代码路线图**，用于快速定位模块职责、调用关系与架构约定（不修改源码，纯只读索引）。

- **入口**：[docs/roadmap/README.md](./docs/roadmap/README.md) ⇄ [CLAUDE.md](./CLAUDE.md) / [AGENTS.md](./AGENTS.md)
- **三层结构**：① 模块路由（根 README）→ ② 分支文件清单（各分支 README）→ ③ 源文件方法签名详情（单文件 .md）
- **跨切专题**（调用链 / 约定 / 风险 / 测试覆盖）：[docs/roadmap/perspectives/](./docs/roadmap/perspectives/)
- **覆盖范围**：backend（api/services/core/models/tasks 等 8 分支）+ frontend（entry/api/views/store 等 6 分支）+ deploy + tests
- **第三层样例**：[torrent_crud.py 路线图](./docs/roadmap/backend/api/endpoints/torrent_crud.md)（其余源文件待后续按"模式 B"增量补齐）

## 项目结构

```
BtDeck/
├── backend/                  # FastAPI 后端
│   ├── app/
│   │   ├── api/             # API 路由
│   │   ├── models/          # 数据库模型
│   │   ├── schemas/         # Pydantic 模型
│   │   ├── services/        # 业务逻辑
│   │   └── main.py          # 应用入口
│   ├── alembic/             # 数据库迁移
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                 # Vue.js 前端
│   ├── src/
│   │   ├── api/             # API 接口
│   │   ├── components/      # 组件
│   │   ├── router/          # 路由
│   │   ├── store/           # Vuex 状态管理
│   │   └── views/           # 页面
│   ├── Dockerfile.prod
│   └── package.json
├── android/                  # 安卓 App（伴侣模式 / 本机服务端双模式）
├── deploy/                   # 部署与打包
│   ├── btdeck.spec          # PyInstaller 配置
│   ├── btdeck.iss           # Inno Setup (Windows)
│   ├── build-linux.sh       # Linux 构建脚本
│   ├── build-windows.bat    # Windows 构建脚本
│   ├── build-android.bat    # Android APK 构建脚本
│   └── btdeck.service       # systemd 服务
├── build-packages.bat        # Windows EXE + Android APK 统一入口
├── docker-compose.yml        # 全栈 Docker 部署
├── CLAUDE.md                 # 开发指导
├── AGENTS.md                 # 全栈工作流路由
└── docs/
    └── roadmap/              # 代码路线图（三层渐进式披露）
```

## 安装包构建

### Windows EXE / 安装包

```bat
deploy\build-windows.bat
```

始终生成 `dist\btdeck.exe` 便携版；安装 Inno Setup 且 `ISCC` 可用时，额外生成 Windows 安装包（版本号自动取自 `release/release-config.json`）。

### Android APK

```bat
deploy\build-android.bat
```

默认运行 JVM 单测并生成两个 debug APK 到 `android\dist\`：严格版
`btdeck-companion-0.2.5-strict-debug.apk` 与局域网明文测试版
`btdeck-companion-0.2.5-lan-cleartext-debug.apk`。只构建单个变体可使用
`deploy\build-android.bat --strict-only` 或 `--lan-only`。

### EXE + APK 统一构建

```bat
build-packages.bat
```

也可使用 `build-packages.bat --windows`、`--android`、
`--android-strict-only` 或 `--android-lan-only` 选择目标。

### Linux

```bash
cd deploy
chmod +x build-linux.sh
./build-linux.sh
```

生成 `dist/BtDeck-v<版本>-linux-amd64.deb` 和 `.rpm`（版本号动态读取 `release/release-config.json`，兼容 Debian 12 与 Rocky Linux 9）。

### Docker 镜像

```bash
./build-images.sh
```

仅构建本地镜像（`btdeck-backend:latest` / `btdeck-frontend:latest`，版本号从 `feature_list.json` 自动读取），不推送至镜像仓库。完成后执行 `docker compose up -d` 启动。

## 开发文档

- [CLAUDE.md](./CLAUDE.md) - 全栈开发指导
- [backend/CLAUDE.md](./backend/CLAUDE.md) - 后端开发规范
- [frontend/CLAUDE.md](./frontend/CLAUDE.md) - 前端开发规范

## 许可证

[GNU General Public License v3.0](./LICENSE)
