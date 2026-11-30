"""tracker_host 存量脏数据回填（tracker 域筛选治理批）

Revision ID: c8b7a6d5e4f3
Revises: b8c9d0e1a2b3
Create Date: 2026-11-30

背景与实证（2026-11-29/30 生产只读取证 + R3 bench）：
- 生产 tracker_info 有 310 行 dr=0 的 tracker_host IS NULL 脏数据（另有 'Unknown'
  占位形态），URL 域名筛选的 URL 子串回退六条件为此烧掉 ~95% 求值耗时（986ms 中
  ~940ms）却只服务 15 行（占 0.67%）；非 NULL host 行的 URL-only 救回 = 0 行。
- 写端点修复（tracker.py qb/tr add/change 四处补 tracker_host=extract_tracker_host）
  已在本批先行落地——NULL 从此不再新增，本迁移一次性回填存量。
- 回填后 URL 臂无剩余命中面，应用侧查询同步删除 URL 六条件（同批提交），
  tracker 域筛选生产耗时 986ms → ~47ms（B3 实测 host-only 形态）。

回填规则（与 extract_tracker_host 同源语义，迁移内独立实现避免应用层演进漂移）：
- 对 tracker_host IS NULL / '' / 'Unknown' 的行（dr 不限，含软删），从 tracker_url
  提取 netloc 回填；tracker_url 为空/不可解析时保持原值（NULL 留 NULL）。
- 'Unknown' 视同缺失重推：URL 可解析即覆盖为真实 netloc，不可解析保留 'Unknown'
  （与同步路径 extract_tracker_host 的占位语义一致）。
- Python 逐行回填（sqlalchemy Row → extract → executemany UPDATE），双方言零差异；
  分批 2000 行提交，可重入（重复执行幂等：已回填行不再满足 WHERE 条件）。
- upgrade 幂等：无待回填行时直接完成。downgrade：不恢复（脏数据无恢复价值，
  与历史数据修复迁移先例一致——原始值本为 NULL/占位）。

2026-11-30 review 修复批：netloc 超过 tracker_host VARCHAR(256) 的行跳过回填
保持原值——此前形态会使 PostgreSQL 重放 upgrade 时 22001 回滚整个事务
（实测 257 字符 authority 即触发，阻断启动）。生产已应用（311 行全部可写、
无超长形态），本守卫只影响未来重放；被跳过行与 NULL/'Unknown' 行同为
不可命中语义。
"""

import logging
from urllib.parse import urlparse

import sqlalchemy as sa
from alembic import op

revision = "c8b7a6d5e4f3"
down_revision = "b8c9d0e1a2b3"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")

_BATCH_SIZE = 2000
_TARGET_TABLE = "tracker_info"
_PLACEHOLDER_HOSTS = ("unknown", "")  # lower 后比较；NULL 单独处理
_HOST_COLUMN_WIDTH = 256  # 对齐 tracker_info.tracker_host String(256)


def _extract_netloc(tracker_url: str) -> str:
    """与 app.core.tracker_mapper.extract_tracker_host 同源（netloc 优先，可带端口）。"""
    try:
        parsed = urlparse(tracker_url)
        return parsed.netloc or parsed.hostname or ""
    except Exception:  # noqa: BLE001 - 不可解析 URL 保持原值
        return ""


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(_TARGET_TABLE):
        return

    total = 0
    skipped_overlong = 0
    last_id = ""
    while True:
        rows = bind.execute(
            sa.text(
                "SELECT tracker_id, tracker_url FROM tracker_info "
                "WHERE (tracker_host IS NULL OR lower(tracker_host) IN ('unknown', '')) "
                "AND tracker_id > :last ORDER BY tracker_id LIMIT :lim"
            ),
            {"lim": _BATCH_SIZE, "last": last_id},
        ).fetchall()
        if not rows:
            break
        updates = []
        for tracker_id, tracker_url in rows:
            last_id = max(last_id, str(tracker_id))
            if not tracker_url:
                continue  # 无 URL 可推，保持原值（keyset 分页保证不重取）
            netloc = _extract_netloc(str(tracker_url))
            if not netloc:
                continue
            if len(netloc) > _HOST_COLUMN_WIDTH:
                # 超长 netloc 硬写会使 PostgreSQL 22001 并回滚整个 upgrade；
                # 跳过回填保持原值（与 NULL/'Unknown' 同为不可命中语义）。
                skipped_overlong += 1
                continue
            updates.append({"tid": tracker_id, "host": netloc})
        if updates:
            bind.execute(
                sa.text(
                    "UPDATE tracker_info SET tracker_host = :host, update_time = CURRENT_TIMESTAMP "
                    "WHERE tracker_id = :tid"
                ),
                updates,
            )
        total += len(updates)
        if len(rows) < _BATCH_SIZE:
            break
    logger.info("tracker_host 回填完成：%d 行（超长跳过 %d 行）", total, skipped_overlong)


def downgrade() -> None:
    # 脏数据回填不可逆也不必逆：原始值为 NULL/'Unknown' 占位，无恢复价值。
    pass
