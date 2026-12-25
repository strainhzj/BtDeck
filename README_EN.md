# BtDeck — Self-Hosted Multi-Downloader Console

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Release](https://img.shields.io/badge/Release-v1.0.7-blue)](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.7)
[![Online Demo](https://img.shields.io/badge/Online%20Demo-demo.btdeck.cc-2ea44f)](https://demo.btdeck.cc/)
[![Python](https://img.shields.io/badge/python-3.12+-brightgreen)](https://python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.140-green)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/vue-2.6.12-brightgreen)](https://vuejs.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose%20Ready-2496ED?logo=docker)](https://hub.docker.com/r/strainthomas/btdeck-backend)

[简体中文](./README.md) | **English**

**BtDeck** is a self-hosted full-stack console for multiple BitTorrent clients: it brings qBittorrent and Transmission together in a single web console, solving scattered torrent management across clients, disk-hogging orphan files, and performance/security operations at large torrent counts. A built-in MCP server lets AI tools such as Claude Desktop and Cursor connect and manage BtDeck directly.

## Online Demo

Try it online without login: **[demo.btdeck.cc](https://demo.btdeck.cc/)**

## Screenshots

<!-- To add screenshots: place images under docs/images/, then replace the "placeholder path" cells below with ![caption](docs/images/xxx.png). -->

| Content | Placeholder path | Suggested size |
|---|---|---|
| Desktop dashboard | `docs/images/dashboard.png` | ≥1280×720, PNG or GIF |
| Torrent list / orphan file management | `docs/images/torrents-orphan.png` | ≥1280×720 |
| Statistics / MCP service | `docs/images/statistics-mcp.png` | ≥1280×720 |
| Mobile UI (PWA / Android) | `docs/images/mobile.png` (2–4 shots side by side) | Portrait ~9:19 |

## Core Features

**Multi-client & torrent management**

- Mixed qBittorrent / Transmission management: multiple downloaders unified in one UI, with batch operations, groups & tags, and cross-seed count badges
- Automatic status refresh (~5s polling) keeps speeds and progress at a glance
- Orphan file governance: automatically scans files that belong to no downloader; hardlink detection, confidence badges and ignore lists aid judgment; files go to a quarantine zone before deletion and are recoverable from the recycle bin
- Torrent details: Files / Peers tabs (sorting and fuzzy search), tracker message viewer, single-torrent transfer and save-path changes

**Search & automation**

- Advanced search & query templates: save frequently used conditions as one-click templates, with built-in system presets
- Tracker anomaly detection: a "Tracker error" tag on the torrent list instantly flags torrents whose tracker reporting failed, with error details one click away; tracker keywords and batch reannounce
- RSS auto-download: dual mode — BtDeck's own engine or qBittorrent native RSS proxy; include/exclude keywords with regex support; staggered scheduled refresh with per-feed intervals; matched items are pushed to downloaders automatically
- Cron task system: task timeout force-kill, true cancellation, and downloader-level circuit breakers

**MCP server (AI agent access)**

- Built-in MCP (Model Context Protocol) service — Claude Desktop, Cursor and other AI tools can connect to BtDeck and manage it directly
- Six built-in tools: dashboard query, advanced search, query-template creation, torrent label marking, cron task trigger, torrent add
- Unified auth via login account or a dedicated API key (viewable and rotatable); risk grading (read / write / high) with a global switch plus per-capability switches
- Tracker URLs and server paths are automatically redacted — AI never sees private information

**Statistics & reports**

- "Statistics" center: Overview / Trends / Seeding / Trackers tabs with 13 formal reports
- Separate immersive fun report: fire-seed warning, achievement badges, yearly report, free-rider leaderboard
- File-first caliber: cross-seed duplicates (same name & size, different trackers) are not double-counted; ratio supports per-torrent and per-file calibers; historical speed trends available

**Security, performance & multi-platform**

- Secure authentication: JWT + TOTP two-factor verification; sensitive data encrypted with the SM4 cipher
- Memory optimization at scale: 100k-torrent sync peak memory reduced from ~270MB to 36MB (measured figures per the v1.0.6 release notes in [`backend/app/version.py`](./backend/app/version.py))
- Operations: `/health/diagnosis` exports a fault-diagnosis snapshot in one click
- Multi-platform: desktop web (CN/EN bilingual), mobile web (PWA), dual-mode Android app (companion mode with certificate pinning / on-device server mode), Windows EXE / Linux DEB&RPM / Docker

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+ / FastAPI 0.140 / SQLAlchemy 2.0 / SQLite |
| Frontend | Vue 2.6 / TypeScript / Element UI / Vuex |
| Mobile | Android app (dual mode) / PWA |
| Deployment | Docker Compose / PyInstaller / Inno Setup / fpm |

## Quick Start

### Docker Compose (Recommended)

```bash
git clone https://github.com/strainhzj/BtDeck.git
cd BtDeck
docker compose up -d --build
```

Visit http://localhost:8080 (default 8080; adjust via the `BTDECK_PORT` environment variable).

> **First login**: default credentials `admin` / `admin`; the system will force a password change.
> **Security hardening** (mandatory for public/cross-network deployments): copy `.env.example` to `.env` and, per the comments, set the triple `DEV=false` + `SECRET_KEY` + `ALLOWED_HOSTS` (the container refuses to start if any is missing), and enable TLS — see `deploy/nginx-tls.conf.example` (with the default plain-HTTP deployment, login credentials and tokens travel in cleartext and can be sniffed).

### Other Installation Options

<details>
<summary><strong>Windows EXE / Linux DEB&amp;RPM / Run from source</strong> (click to expand)</summary>

**Prebuilt packages**: download the Windows installer / portable EXE and Linux DEB / RPM from [GitHub Releases](https://github.com/strainhzj/BtDeck/releases) (official artifacts include a SHA256 checksum file).

**Android APK**: build it yourself — see [Package Building](#package-building) below.

**Run from source (development)**:

```bash
# Backend
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 5001

# Frontend
cd frontend
npm install
npm run serve
```

| Service | Address |
|------|------|
| Frontend | http://localhost:8080 |
| API | http://localhost:5001 |
| API docs | http://localhost:5001/docs |

</details>

## Version History

| Version | Theme | Release Date | Status |
|------|------|----------|------|
| v1.0.8 | PostgreSQL dual-database & migration + dashboard redesign + sync-chain fixes | - | Release in prep |
| v1.0.7 | MCP server + statistics center + RSS auto-download + bilingual completion | 2026-10-27 | Released |
| v1.0.6 | Android client + full mobile web + desktop bilingual (CN/EN) + release engineering hardening | 2026-09-21 | Released |
| v1.0.5 | Orphan file management + query templates + security hardening + many fixes | 2026-08-21 | Released |
| v1.0.4 | Real-time speed monitoring + notification center + active torrent filtering | 2026-06-05 | Released |
| v1.1.0 | Automated operations | - | Planned |

> The product release number is sourced solely from [`release/release-config.json`](./release/release-config.json) (six places including `backend/app/version.py` are enforced consistent by release gates). The v1.0.x numbers in `feature_list.json` and `PLANS/` are internal milestone numbers, independent of release numbers.

### v1.0.7 Highlights (2026-10-27)

- **MCP server for AI agents (new)** - Built-in MCP (Model Context Protocol) service: Claude Desktop, Cursor and other AI tools can connect to BtDeck and manage it directly; global switch plus per-capability switches with clear risk grading (read/write/high) and capability descriptions; unified auth via login account or a dedicated API key (viewable and rotatable); six built-in tools — dashboard query, advanced search, query-template creation, torrent label marking, cron task trigger, torrent add; tracker URLs and server paths are automatically redacted so AI never sees private info
- **Statistics center (new)** - New top-level "Statistics" menu: Overview / Trends / Seeding / Trackers tabs with 13 formal reports; separate immersive fun report — fire-seed warning, achievement badges, yearly report, free-rider leaderboard; file-first caliber: cross-seed duplicates (same name & size, different trackers only) are not counted into inventory, with per-torrent and per-file ratio calibers; a resident speed-sampling task enables historical speed trends
- **RSS auto-download (new)** - Brand-new RSS subscriptions with dual mode: BtDeck's own engine or the qBittorrent native RSS proxy; auto-download rules with include/exclude keywords (regex supported), target downloader, save path and tags — matched items are backfilled and pushed on save; staggered scheduled refresh + per-feed custom intervals
- **Desktop bilingual completion** - All new pages and messages (MCP etc.) included in CN/EN; backend API errors now use stable error codes (reasonCode) + fixed messages, consistent and readable in both languages
- **UI & interaction** - Settings page rebuilt with a vertical left navigation; brand-new add-torrent dialog: drag & drop upload, downloader online badges, rich path suggestions, skip-verification warning card — shared by all three clients; query templates moved into the "Torrent Management" menu group
- **Deletion safety** - When deleting at level 1 with the downloader offline, an extra confirmation is added, allowing deletion of BtDeck records only while keeping data files and downloader-side tasks
- **Stability fixes** - Fixed qBittorrent 5.0+ tracker URL collection pollution (SDK object attribute misuse causing corrupted tracker concatenation) with existing-data cleanup; bulk-add concurrency tightened; new generic torrent-locate service refreshes trackers immediately on the add path
- **Engineering & toolchain** - Python 3.12 unified across Docker/CI/packaging; frontend dependency slimming (~90 npm packages removed); release gate system fully in place (version consistency, artifact equivalence, install lifecycle, SBOM security scanning)

> The complete changelog is maintained in [`backend/app/version.py`](./backend/app/version.py); see also [GitHub Release v1.0.7](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.7). This upgrade includes database schema changes (RSS subscriptions, speed sampling, torrent-hash normalization, etc.) that run automatically on first startup.

### v1.0.6 Highlights (2026-09-21)

- **Android client (new)** - A brand-new BtDeck Android app: in "companion mode" it connects to and manages a remote BtDeck server (connection wizard, health probing, credential memory, session restore, certificate-fingerprint pinning against MITM); switch to "on-device server mode" to run the full backend and frontend directly on the phone, ready in ~3–5 seconds after warm-up optimization; fully mobile UI with in-app file picking, back navigation, and branded visuals
- **Mobile web** - Phone browsers automatically enter the new mobile UI: dashboard, torrent list & details, downloader monitoring, tracker keywords, query templates, recycle bin, audit logs, orphan files, and system settings are all mobilized; PWA install, gestures, pull-to-refresh, infinite scrolling, and empty-state guidance; advanced search rebuilt with native mobile interactions
- **Desktop bilingual (Chinese/English)** - The desktop web fully supports Chinese/English switching (login page and top-bar toggles, automatic browser-language detection with preference memory); query template presets, notification events, and form validation errors are localized
- **Performance & stability** - Memory governance at scale: 100k-torrent sync peak memory down from ~270MB to 36MB, tracker reannounce down to 5MB from full load; Android on-device server steady-state memory down from 2.2GB to 400–700MB; cron-task timeout force-kill, true cancellation, and downloader-level circuit breakers
- **Packages & deployment** - All four artifact types (Windows EXE/installer, DEB, RPM, Docker images) share unified version numbers and build provenance, queryable via the health endpoint; the single Linux binary supports both Debian 12 and Rocky Linux 9, and DEB/RPM upgrades no longer interrupt service
- **Operations & troubleshooting** - New fault-diagnosis export (`/health/diagnosis`); Docker images standardized on UTC timezone and build-identity labels
- **Torrent management enhancements** - Torrent details gain Files/Peers tabs (sorting and fuzzy search); mobile support for cross-seed count badges, single-torrent transfer, save-path changes, and a "skip verification" option when adding torrents

> The complete changelog is maintained in [`backend/app/version.py`](./backend/app/version.py); see also [GitHub Release v1.0.6](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.6).

### v1.0.5 Summary (2026-08-21)

- Orphan file management, query templates, torrent list enhancements ("Tracker error" tag, freely draggable column widths, combined multi-downloader/multi-status filters), account security hardening, multi-downloader sync performance, plus new Windows / Linux desktop installers.
- Fixed a batch of defects: qBittorrent download/seed status swap, seeding statistics errors, recycle-bin cleanup failures on network paths, and more.

> Full changelog: [GitHub Release v1.0.5](https://github.com/strainhzj/BtDeck/releases/tag/v1.0.5) and [`backend/app/version.py`](./backend/app/version.py).

See [PLANS/](./PLANS/) for details.

## Code Roadmap

This project maintains a **progressively disclosed multi-file code roadmap** under `docs/roadmap/` for quickly locating module responsibilities, call relationships, and architecture conventions (read-only index; no source changes).

- **Entry**: [docs/roadmap/README.md](./docs/roadmap/README.md) ⇄ [CLAUDE.md](./CLAUDE.md) / [AGENTS.md](./AGENTS.md) (Chinese)
- **Three layers**: ① module routing (root README) → ② branch file lists (per-branch READMEs) → ③ source-file method-signature details (single-file .md)
- **Cross-cutting perspectives** (call chains / conventions / risks / test coverage): [docs/roadmap/perspectives/](./docs/roadmap/perspectives/)
- **Coverage**: backend (api/services/core/models/tasks, 8 branches) + frontend (entry/api/views/store, 6 branches) + deploy + tests
- **Layer-3 sample**: [torrent_crud.py roadmap](./docs/roadmap/backend/api/endpoints/torrent_crud.md) (remaining source files to be added incrementally per "mode B")

## Project Structure

```
BtDeck/
├── backend/                  # FastAPI backend
│   ├── app/
│   │   ├── api/             # API routes
│   │   ├── models/          # Database models
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── services/        # Business logic
│   │   └── main.py          # Application entry
│   ├── alembic/             # Database migrations
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/                 # Vue.js frontend
│   ├── src/
│   │   ├── api/             # API clients
│   │   ├── components/      # Components
│   │   ├── router/          # Router
│   │   ├── store/           # Vuex state management
│   │   └── views/           # Pages
│   ├── Dockerfile.prod
│   └── package.json
├── android/                  # Android app (companion / on-device server dual mode)
├── deploy/                   # Deployment & packaging
│   ├── btdeck.spec          # PyInstaller config
│   ├── btdeck.iss           # Inno Setup (Windows)
│   ├── build-linux.sh       # Linux build script
│   ├── build-windows.bat    # Windows build script
│   ├── build-android.bat    # Android APK build script
│   └── btdeck.service       # systemd service
├── build-packages.bat        # Unified entry: Windows EXE + Android APK
├── docker-compose.yml        # Full-stack Docker deployment
├── CLAUDE.md                 # Development guide (Chinese)
├── AGENTS.md                 # Full-stack workflow routing (Chinese)
└── docs/
    └── roadmap/              # Code roadmap (three-layer progressive disclosure)
```

## Package Building

### Windows EXE / Installer

```bat
deploy\build-windows.bat
```

Always produces the portable `dist\btdeck.exe`; when Inno Setup is installed and `ISCC` is available, it additionally produces the Windows setup EXE (version read automatically from `release/release-config.json`).

### Android APK

```bat
deploy\build-android.bat
```

By default runs JVM unit tests and produces two debug APKs in `android\dist\`: the strict build `btdeck-companion-0.2.5-strict-debug.apk` and the LAN cleartext test build `btdeck-companion-0.2.5-lan-cleartext-debug.apk`. To build a single variant, use `deploy\build-android.bat --strict-only` or `--lan-only`.

### Unified EXE + APK Build

```bat
build-packages.bat
```

You can also select targets with `build-packages.bat --windows`, `--android`, `--android-strict-only`, or `--android-lan-only`.

### Linux

```bash
cd deploy
chmod +x build-linux.sh
./build-linux.sh
```

Produces `dist/BtDeck-v<version>-linux-amd64.deb` and `.rpm` (version read dynamically from `release/release-config.json`; supports both Debian 12 and Rocky Linux 9).

### Docker Images

```bash
./build-images.sh
```

Builds local images only (`btdeck-backend:latest` / `btdeck-frontend:latest`, version read automatically from `feature_list.json`) without pushing to a registry. Run `docker compose up -d` afterwards to start.

## Development Documentation

- [CLAUDE.md](./CLAUDE.md) - Full-stack development guide (Chinese)
- [backend/CLAUDE.md](./backend/CLAUDE.md) - Backend development conventions (Chinese)
- [frontend/CLAUDE.md](./frontend/CLAUDE.md) - Frontend development conventions (Chinese)

## License

[GNU General Public License v3.0](./LICENSE)
