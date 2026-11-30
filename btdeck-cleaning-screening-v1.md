---
name: btdeck-cleaning-screening-v1
description: 种子清理初筛 v1（2026-11-23）——七桶口径/数量/体积/局限与待用户补充的规则；明细在 /tmp/*.json
metadata:
  type: project
---

种子清理初筛 v1（2026-11-23，用户目标：清理种子，优先级 重复>错种>辅种数量为1，初筛后用户将追加规则）：

- 数据：生产 MCP `torrent_advanced_search` 全量 21,226 行（957 error、99.99% progress=100、category 全空）。拉取脚本 /tmp/btdeck_mcp.py（pullall→/tmp/btdeck_items.json），分析 /tmp/btdeck_screen.py，报告 /tmp/btdeck_cleaning_screening_v1.md，结构化明细 /tmp/btdeck_screening.json。
- 结果：P1-a 明确重复 81 组/307 上传/2.81TiB（纯辅种组=(name,size)同键多副本已排除）；P1-b 整季批包+单集共存 26 组（批包副本 2.44TiB，大户 Girls Band Cry 300G×16、Kimi 205G×13 全 error）；P1-c 同名单集模糊 62 组/276 上传（CR/Baha 每集同名，MCP 无集数数据不判重）；P1-d 辅种组内 error 坏副本 609 行/13.69TiB（零损失最高置信）；P2 error 无健康副本 348 行/6.39TiB（需 UI 看 tracker 消息复核错种）；P3 单副本 4,083 行/20.11TiB（其中单 tracker 3,049）。
- 关键口径：辅种判定=(name,size) 全库同键（与 auxiliary_seed_count_service 语义一致）；归一化剥发布噪声保年份+季集标记；动画括号集数 [05]/[第05话] 必须在剥括号前提取；尾部组名剥离需含字母且核心≥6 字符（保 EBWH-322 类番号）；error 态≠错种实锤。
- 待用户规则：P1-b 留批包还是单集；P1-d 是否直接进待删；P2 删还是逐个复核；P3 阈值（体积/年龄/单tracker）；剧集多整季包并存按重复是否认可。
- 下一步动作：用户确认规则后用 `torrent_mark_pending_delete`（≤100 项/次，confirm+幂等键）打标，不直接删。相关：[[btdeck-unraid-mcp-connection]]
