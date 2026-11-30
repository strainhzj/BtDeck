"""torrent_info 部分复合信息流索引（PG 切换性能修复批 2026-11-29）

Revision ID: b8c9d0e1a2b3
Revises: d5e6f7a8b9c0
Create Date: 2026-11-29

生产实证（2026-11-29 两轮只读 EXPLAIN）：/torrents/getList 默认路径在 PG 上
无索引支撑——WHERE dr=0 AND deleted_at IS NULL + ORDER BY added_date DESC,
info_id, downloader_id, downloader_name（分页稳定兜底键）需全表 Seq Scan+排序：
count 11.6ms、首页 12.9ms、深分页 OFFSET 5000 external merge 溢盘 39-44ms
（work_mem=4MB，2.1 万行 × 1382B 行宽）。本索引精确匹配该过滤+排序，
本地真 PG16 基准：首页 6.6ms→0.012ms（Index Scan，零排序）、深分页
16.3ms→0.72ms（零溢盘）。SQLite 同式 partial index（3.8+ 支持 DESC 索引列），
查询计划对拍由 tests/core/test_db_migration.py 守护。

- upgrade：表存在性守卫（最小重放库无 torrent_info 时跳过）；同名索引已存在
  （生产 2026-11-29 已低峰 CONCURRENTLY 预建，迁移名与手工 DDL 逐字一致）
  幂等跳过。反射异常时按「存在」保守处理（误判存在仅跳过重建；误判不存在
  会 CREATE 撞同名索引阻断启动）。
- downgrade：删索引（表存在守卫 + 缺索引守卫；反射失败保守走 drop 路径，
  真不存在时 drop 报错暴露问题而非静默留下 schema/version 漂移）。
"""

import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1a2b3"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None

_INDEX_NAME = "ix_torrent_info_feed"
_TABLE_NAME = "torrent_info"


def _table_exists(bind) -> bool:
    """表存在性守卫；inspect 不可用时按「不存在」处理（无表即无处建索引，与
    d5e6f7a8b9c0 `_inspect_safe(..., fallback=False)` 先例同口径）。"""
    try:
        return sa.inspect(bind).has_table(_TABLE_NAME)
    except Exception:  # noqa: BLE001 - 假连接/测试替身
        return False


def _index_exists(bind) -> bool:
    """同名索引是否已存在；inspect 不可用时按「存在」保守处理。

    保守方向选择（2026-11-29 验收加固）：误判为存在→仅跳过重建（可人工补建，
    无数据风险）；误判为不存在→CREATE INDEX 撞同名索引报错阻断应用启动
    （SQLite/PG 均实测 already exists）。因此反射异常时必须取「存在」。
    """
    try:
        inspector = sa.inspect(bind)
        return any(idx.get("name") == _INDEX_NAME for idx in inspector.get_indexes(_TABLE_NAME))
    except Exception:  # noqa: BLE001 - 反射失败不得猜测为「不存在」
        return True


def upgrade() -> None:
    bind = op.get_bind()
    if not _table_exists(bind):
        # 表存在性守卫（最小重放库/守卫测试场景）：无表则索引亦无处附着。
        return
    if _index_exists(bind):
        # 幂等跳过：生产已预建同名索引（CONCURRENTLY），迁移不再重建。
        return
    op.create_index(
        _INDEX_NAME,
        _TABLE_NAME,
        [sa.text("added_date DESC"), "info_id", "downloader_id", "downloader_name"],
        unique=False,
        sqlite_where=sa.text("dr = 0 AND deleted_at IS NULL"),
        postgresql_where=sa.text("dr = 0 AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if not _table_exists(bind):
        return
    # 反射失败时 _index_exists 保守返 True → 走 drop 路径；若索引真不存在
    # drop_index 会报错暴露问题（而非静默留下 schema/version 漂移）。
    if not _index_exists(bind):
        return
    op.drop_index(_INDEX_NAME, table_name=_TABLE_NAME)
