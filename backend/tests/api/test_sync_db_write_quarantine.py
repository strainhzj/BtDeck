# -*- coding: utf-8 -*-
"""sync_db_write 行级隔离降级单元测试（Fix-B 回归保护，2026-11-26）。

Fix-B 在 457592e 引入（参数编码类确定性错误 → 逐行写入坏行隔离），是第二层
契约错（TR aware datetime）暴露后不致整批断供的止损机制——生产实证隔离了
~2 万坏行的同时保住了全部好行。本文件在 SQLite（内存库）上钉死三层行为：

1. 判定函数单元：_is_param_encode_error（异常链类名，不硬绑定 asyncpg 导入）、
   _root_cause_type_name（日志根因类名，防外层包装名掩盖）、
   _quarantined_row_digest（日志摘要截断）；
2. 降级行为：批写编码错误 → batch_degrade → 逐行写入，坏行隔离计数不入库、
   好行照常提交；WARNING 日志含根因类名（457592e 部署后排查 TR aware
   datetime 时即因 error_type 记外层包装名 DBAPIError 而拖慢定位）；
3. 边界不越权：非编码错误原样上抛不隔离；SQLite 锁冲突仍走既有重试路径
   （最终 ChunkedWriteError），不被隔离逻辑吞掉。

SQLite 方言不产生 DataError 类名（判定零触发）由既有
tests/integration/test_sqlite_sync_contention.py 全绿间接守护。
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.services import sync_db_write
from app.services.sync_db_write import (
    ChunkedWriteError,
    WriteStats,
    _is_param_encode_error,
    _quarantined_row_digest,
    _root_cause_type_name,
    bulk_upsert_with_retry,
)
from app.torrents.models import TorrentInfo


# ==================== 异常模拟（类名判定口径，不依赖 asyncpg 安装） ====================


class DataError(Exception):
    """模拟 asyncpg.exceptions.DataError（类名即契约，链上判定）。"""


class StatementError(Exception):
    """模拟 SQLAlchemy 包装异常（原始驱动异常挂 .orig）。"""


def _statement_error_with_dataerror(msg: str = "invalid input for query argument $14") -> Exception:
    err = StatementError(msg)
    err.orig = DataError(msg)
    return err


def _sqlite_busy() -> Exception:
    err = sqlite3.OperationalError("database is locked")
    err.sqlite_errorcode = 5  # SQLITE_BUSY
    return err


# ==================== 判定函数单元 ====================


class TestIsParamEncodeError:
    def test_statement_error_wrapping_dataerror_matches(self):
        assert _is_param_encode_error(_statement_error_with_dataerror()) is True

    def test_bare_dataerror_matches(self):
        assert _is_param_encode_error(DataError("x")) is True

    def test_cause_chain_matches(self):
        try:
            try:
                raise DataError("deep")
            except DataError as inner:
                raise RuntimeError("outer") from inner
        except RuntimeError as outer:
            assert _is_param_encode_error(outer) is True

    def test_plain_exceptions_do_not_match(self):
        assert _is_param_encode_error(ValueError("x")) is False
        assert _is_param_encode_error(sqlite3.OperationalError("busy")) is False

    def test_cyclic_orig_reference_terminates(self):
        a = StatementError("a")
        b = StatementError("b")
        a.orig = b
        b.orig = a
        assert _is_param_encode_error(a) is False  # 不死循环、不误判


class TestRootCauseTypeName:
    def test_unwraps_to_chained_dataerror(self):
        assert _root_cause_type_name(_statement_error_with_dataerror()) == "DataError"

    def test_asyncpg_style_chain_skips_builtin_tail(self):
        """真实 asyncpg 链 [DBAPIError → DataError → TypeError(builtins)]：
        取驱动层 DataError，既不是外层包装名也不是链尾实现名 TypeError。"""

        class DBAPIError(Exception):
            pass

        err = DBAPIError("wrapped")
        inner = DataError("inner")
        inner.__cause__ = TypeError("can't subtract offset-naive and offset-aware datetimes")
        err.orig = inner
        assert _root_cause_type_name(err) == "DataError"

    def test_no_chain_returns_own_name(self):
        assert _root_cause_type_name(ValueError("x")) == "ValueError"

    def test_cyclic_chain_terminates(self):
        a = StatementError("a")
        b = DataError("b")
        a.orig = b
        b.orig = a
        name = _root_cause_type_name(a)
        assert name in {"StatementError", "DataError"}  # 终止且为链内真实类名


class TestQuarantinedRowDigest:
    def test_hash_takes_priority_and_truncated(self):
        digest = _quarantined_row_digest({"hash": "h" * 40, "torrent_id": "t"})
        assert digest == "hash=" + "h" * 16

    def test_falls_back_to_torrent_id_then_tracker_id(self):
        assert _quarantined_row_digest({"torrent_id": "abc"}) == "torrent_id=abc"
        assert _quarantined_row_digest({"tracker_id": "u"}) == "tracker_id=u"

    def test_no_identifier(self):
        assert _quarantined_row_digest({"name": "x"}) == "row=<no-identifier>"


class TestWriteStatsDefaultCompat:
    def test_quarantined_default_zero(self):
        """既有调用方（含旧序列化快照）零改动兼容。"""
        stats = WriteStats()
        assert stats.quarantined == 0


# ==================== 行为级：降级隔离（真实 SQLite session） ====================


@pytest.fixture
async def sqlite_db():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=[TorrentInfo.__table__]))
    Session = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    session = Session()
    try:
        yield session
    finally:
        await session.close()
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=[TorrentInfo.__table__]))
        await engine.dispose()


def _row(dl_id: str, hash_hex: str) -> dict:
    now = datetime.now()
    return {
        "info_id": f"info-{hash_hex[:12]}",
        "downloader_id": dl_id,
        "downloader_name": "quarantine-probe",
        "torrent_id": hash_hex,
        "hash": hash_hex,
        "name": f"probe {hash_hex[:8]}",
        "save_path": "/d",
        "size": 1024.0,
        "status": "stopped",
        "progress": 0.0,
        "torrent_file": None,
        "added_date": now,
        "completed_date": None,
        "tags": "",
        "category": "",
        "super_seeding": "0",
        "enabled": 1,
        "create_time": now,
        "create_by": "admin",
        "update_time": now,
        "update_by": "admin",
        "dr": 0,
    }


def _install_encode_error_sink(monkeypatch, bad_hash_prefixes=("bad",)):
    """patch _execute_batch_once：含坏前缀 hash 的批抛 DataError 链异常。"""
    real = sync_db_write._execute_batch_once

    async def fake_execute(db, to_insert, to_update, *, model):
        rows = list(to_insert) + list(to_update)
        if rows and any(str(r.get("hash", "")).startswith(bad_hash_prefixes) for r in rows):
            raise _statement_error_with_dataerror()
        return await real(db, to_insert, to_update, model=model)

    monkeypatch.setattr(sync_db_write, "_execute_batch_once", fake_execute)


async def _count_rows(db: AsyncSession, dl_id: str) -> int:
    from sqlalchemy import select

    result = await db.execute(select(TorrentInfo.info_id).where(TorrentInfo.downloader_id == dl_id))
    return len(result.scalars().all())


class TestBatchDegradeQuarantine:
    async def test_bad_rows_quarantined_good_rows_committed_and_logged(self, sqlite_db, monkeypatch):
        _install_encode_error_sink(monkeypatch)
        dl_id = f"dl-{uuid.uuid4().hex[:8]}"
        rows = [_row(dl_id, "good1" + uuid.uuid4().hex), _row(dl_id, "bad1" + uuid.uuid4().hex)]

        warnings_emitted: list[str] = []
        orig_warning = sync_db_write.logger.warning

        def _capture_warning(msg, *args, **kwargs):
            warnings_emitted.append(msg % args if args else str(msg))
            return orig_warning(msg, *args, **kwargs)

        monkeypatch.setattr(sync_db_write.logger, "warning", _capture_warning)
        stats = await bulk_upsert_with_retry(
            sqlite_db, rows, [], model=TorrentInfo, batch_size=1, label="quarantine-unit"
        )

        assert stats.quarantined == 1
        assert stats.committed == 1
        assert stats.scanned == 2
        assert await _count_rows(sqlite_db, dl_id) == 1

        quarantine_lines = [m for m in warnings_emitted if "row_quarantined" in m]
        degrade_lines = [m for m in warnings_emitted if "batch_degrade" in m]
        assert quarantine_lines, "缺 row_quarantined WARNING"
        assert degrade_lines, "缺 batch_degrade WARNING"
        # 根因类名（e45b2d8 前记外层包装名 DBAPIError 掩盖 asyncpg DataError）
        assert "DataError" in quarantine_lines[0]
        assert "DataError" in degrade_lines[0]
        # 日志含行摘要、不含敏感业务值
        assert "row_digest=hash=" in quarantine_lines[0]

    async def test_mixed_batch_size2_covers_intra_batch_and_boundary(self, sqlite_db, monkeypatch):
        _install_encode_error_sink(monkeypatch)
        dl_id = f"dl-{uuid.uuid4().hex[:8]}"
        rows = [
            _row(dl_id, "good1" + uuid.uuid4().hex),
            _row(dl_id, "bad1" + uuid.uuid4().hex),
            _row(dl_id, "good2" + uuid.uuid4().hex),
            _row(dl_id, "bad2" + uuid.uuid4().hex),
            _row(dl_id, "good3" + uuid.uuid4().hex),
        ]
        stats = await bulk_upsert_with_retry(
            sqlite_db, rows, [], model=TorrentInfo, batch_size=2, label="quarantine-unit-mixed"
        )
        assert stats.quarantined == 2
        assert stats.committed == 3
        assert await _count_rows(sqlite_db, dl_id) == 3

    async def test_quarantined_rows_not_written_to_db(self, sqlite_db, monkeypatch):
        _install_encode_error_sink(monkeypatch)
        dl_id = f"dl-{uuid.uuid4().hex[:8]}"
        bad_hash = "bad" + uuid.uuid4().hex
        stats = await bulk_upsert_with_retry(
            sqlite_db, [_row(dl_id, bad_hash)], [], model=TorrentInfo, label="quarantine-unit-bad-only"
        )
        assert stats.quarantined == 1
        assert stats.committed == 0
        from sqlalchemy import select

        result = await sqlite_db.execute(select(TorrentInfo.info_id).where(TorrentInfo.hash == bad_hash))
        assert result.scalars().all() == []  # 坏行确实未入库


class TestNonEncodeErrorNotQuarantined:
    async def test_non_encode_error_raises_without_quarantine(self, sqlite_db, monkeypatch):
        dl_id = f"dl-{uuid.uuid4().hex[:8]}"
        rows = [_row(dl_id, "good1" + uuid.uuid4().hex), _row(dl_id, "bad1" + uuid.uuid4().hex)]

        async def fake_execute(db, to_insert, to_update, *, model):
            all_rows = list(to_insert) + list(to_update)
            if any(str(r.get("hash", "")).startswith("bad") for r in all_rows):
                # 非编码类错误（类名不在白名单）：必须原样上抛，不允许被隔离吞掉
                raise ValueError("programming error must surface")

        monkeypatch.setattr(sync_db_write, "_execute_batch_once", fake_execute)
        with pytest.raises(ValueError, match="programming error must surface"):
            await bulk_upsert_with_retry(sqlite_db, rows, [], model=TorrentInfo, label="non-encode")


class TestSqliteLockConflictUnchanged:
    async def test_lock_conflict_still_follows_existing_retry_path(self, sqlite_db, monkeypatch):
        """锁冲突不被隔离逻辑吞掉：仍走既有重试路径，重试耗尽抛 ChunkedWriteError。"""
        dl_id = f"dl-{uuid.uuid4().hex[:8]}"

        async def fake_execute(db, to_insert, to_update, *, model):
            raise _sqlite_busy()

        monkeypatch.setattr(sync_db_write, "_execute_batch_once", fake_execute)
        with pytest.raises(ChunkedWriteError):
            await bulk_upsert_with_retry(
                sqlite_db,
                [_row(dl_id, uuid.uuid4().hex)],
                [],
                model=TorrentInfo,
                max_retries=2,
                base_delay=0.0,
                label="lock-conflict-unit",
            )
