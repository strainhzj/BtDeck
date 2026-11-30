---
name: btdeck-unraid-mcp-connection
description: piagent→unraid 生产 BtDeck MCP 连接——项目级 .pi/mcp.json（网关拒 HTTP）、端点验证事实、待接服务密钥
metadata:
  type: project
---

piagent（本沙箱环境）→ unraid 生产 BtDeck MCP 连接（2026-11-23 配置中）：

- **端点**：`http://192.168.5.51:5001/mcp/`（路径 A：后端端口直连；frontend nginx 无 /mcp/ 条目，走 8080 会落 SPA fallback）。**已实测**：initialize 200 + `serverInfo {name: BtDeck, version: 1.30.0}`；无令牌 tools/list 返回 `AUTH_REQUIRED`（非 SERVICE_DISABLED）→ **生产全局开关已是开的**，能力开关由用户自行控制。
- **配置落点（pi 原生项目级，非网关）**：`/srv/workspaces/BtDeck/.pi/mcp.json` → `mcpServers.btdeck`（url + description，认证头待补）。**pi-web MCP 网关 install 拒非 loopback 的 http URL**（强制 HTTPS，unraid 纯 HTTP 不可用），故走原生层；工具名将为 `mcp__btdeck__*`。
- **沙箱放行**：项目 `.pi/sandbox.json` allowedDomains 增 `192.168.5.51`（union 合并；会话启动时快照，**改动后新会话才生效**——旧会话 curl 仍 403）。宿主侧 sessiond `no_proxy` 本就含 192.168.0.0/16，pi 进程（宿主侧）连 MCP 不受沙箱代理限制。
- **认证**：服务密钥 `btdmcp_*`（生产 UI 生成，等用户提供后写入 .pi/mcp.json headers，`Authorization: Bearer <key>`；JWT 60min TTL 不可用于长连）。`.pi/` 已加入 .gitignore（2026-11-23，未提交）防密钥入库。
- **待确认**：项目信任（trust.json 宿主侧被沙箱 mask 不可见）——若下个会话出现 BtDeck 信任提示，批准一次即可让 .pi/mcp.json 生效。**当前会话不会注入 btdeck 工具**（配置启动时快照），需新会话。子代理（worker 等）工具集受限、无 MCP，不能用于验证注入。
- 验证方法：新会话看 `mcp__btdeck__*` 是否出现并调用（预期 SERVICE_DISABLED/空工具列表=链路通）；或带密钥 curl tools/list。相关：[[btdeck-zcode-mcp-connection]]、[[btdeck-mcp-sdk-selection]]、[[btdeck-deploy-env]]
