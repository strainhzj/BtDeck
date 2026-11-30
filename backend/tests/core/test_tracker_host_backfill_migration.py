"""tracker_host 存量回填迁移专项（c8b7a6d5e4f3，tracker 域筛选治理批 2026-11-30）。

口径锚点（迁移 docstring / progress 2026-11-30 条目）：
- 范围不含 dr 条件：软删行（dr=1）同样回填（域筛选虽只见 dr=0，数据完整性不分软删）；
- NULL host + 可解析 URL → 回填 netloc（可带端口，与 extract_tracker_host 同源）；
- 'Unknown'/'空串' host 视同缺失：URL 可解析即覆盖为真实 netloc，不可解析保留；
- tracker_url 为空/不可解析（无 scheme 且 urlparse 提不出 netloc）→ 保持原值；
- keyset 分页可重入；downgrade 不恢复（脏数据无恢复价值）。
"""

import sqlite3

from alembic import command

from tests.core.test_db_migration import _make_alembic_config

_PREV_HEAD = "b8c9d0e1a2b3"


def _seed_dirty_trackers(db_path: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.executemany(
            "INSERT INTO tracker_info (tracker_id, torrent_info_id, tracker_name, tracker_url, "
            "tracker_host, dr) VALUES (?, ?, ?, ?, ?, ?)",
            [
                # NULL host + 规范 URL（含端口）→ 回填 netloc
                ("t1", "info-1", "n1", "https://tracker.example.com:8443/announce?key=1", None, 0),
                # NULL host + 规范 URL（无端口）
                ("t2", "info-2", "n2", "http://a.example/announce", None, 0),
                # 'Unknown' 占位 + 规范 URL → 覆盖为真实 netloc
                ("t3", "info-3", "n3", "https://b.example/announce", "Unknown", 0),
                # 空串 host + 规范 URL → 覆盖
                ("t4", "info-4", "n4", "https://c.example/announce", "", 0),
                # NULL host + 空 URL → 保持 NULL
                ("t5", "info-5", "n5", "", None, 0),
                # NULL host + 无 scheme URL（urlparse 提不出 netloc）→ 保持 NULL
                ("t6", "info-6", "n6", "daydream.dmhy.best/announce", None, 0),
                # 软删行（dr=1）同样回填（范围不含 dr 条件）
                ("t7", "info-7", "n7", "https://d.example/announce", None, 1),
                # 已有真实 host → 不动
                ("t8", "info-8", "n8", "https://e.example/announce", "keep.example", 0),
                # 超长 netloc（> VARCHAR(256)）→ 跳过回填保持 NULL（防 PG 重放 22001 回滚）
                ("t9", "info-9", "n9", f"https://{'a' * 250}.com:44/announce", None, 0),
            ],
        )
        conn.commit()
    finally:
        conn.close()


class TestTrackerHostBackfillMigration:
    def test_backfill_fills_host_from_url_and_is_reentrant(self, tmp_path):
        """upgrade 至 b8c9 种脏数据 → upgrade head 回填 → 断言各形态落点；重入不二次改写。"""
        db_path = str(tmp_path / "host_backfill.db")
        cfg = _make_alembic_config(db_path)
        command.upgrade(cfg, _PREV_HEAD)
        _seed_dirty_trackers(db_path)
        command.upgrade(cfg, "head")

        conn = sqlite3.connect(db_path)
        try:
            hosts = dict(conn.execute("SELECT tracker_id, tracker_host FROM tracker_info").fetchall())
        finally:
            conn.close()

        assert hosts["t1"] == "tracker.example.com:8443", hosts
        assert hosts["t2"] == "a.example", hosts
        assert hosts["t3"] == "b.example", hosts
        assert hosts["t4"] == "c.example", hosts
        assert hosts["t5"] is None, "空 URL 行应保持 NULL"
        assert hosts["t6"] is None, "无 scheme URL 提不出 netloc 应保持 NULL"
        assert hosts["t7"] == "d.example", "软删行同样回填"
        assert hosts["t8"] == "keep.example", "已有真实 host 不动"
        assert hosts["t9"] is None, "超长 netloc 行应跳过回填保持 NULL"

    def test_backfill_idempotent_on_repeated_upgrade(self, tmp_path):
        """版本已在 head 后重复 upgrade（应用二次重启形态）不改写数据。"""
        db_path = str(tmp_path / "host_backfill_reentry.db")
        cfg = _make_alembic_config(db_path)
        command.upgrade(cfg, _PREV_HEAD)
        _seed_dirty_trackers(db_path)
        command.upgrade(cfg, "head")

        conn = sqlite3.connect(db_path)
        try:
            before = dict(conn.execute("SELECT tracker_id, tracker_host FROM tracker_info").fetchall())
        finally:
            conn.close()

        command.upgrade(cfg, "head")  # no-op（版本已在 head）

        conn = sqlite3.connect(db_path)
        try:
            after = dict(conn.execute("SELECT tracker_id, tracker_host FROM tracker_info").fetchall())
        finally:
            conn.close()
        assert before == after

    def test_backfill_no_dirty_rows_is_noop(self, tmp_path):
        """无待回填行（干净库直升 head）时迁移直接完成，不产生任何写。"""
        db_path = str(tmp_path / "host_backfill_clean.db")
        cfg = _make_alembic_config(db_path)
        command.upgrade(cfg, _PREV_HEAD)

        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO tracker_info (tracker_id, torrent_info_id, tracker_name, tracker_url, "
                "tracker_host, dr) VALUES ('x1', 'i1', 'n', 'https://f.example/a', 'f.example', 0)"
            )
            conn.commit()
        finally:
            conn.close()

        command.upgrade(cfg, "head")

        conn = sqlite3.connect(db_path)
        try:
            host = conn.execute("SELECT tracker_host FROM tracker_info WHERE tracker_id='x1'").fetchone()[0]
        finally:
            conn.close()
        assert host == "f.example"
