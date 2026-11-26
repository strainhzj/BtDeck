"""真实 PG 同步写行级契约测试（Fix-A/Fix-B 收口，2026-11-26 生产断供修复）。

背景（2026-11-26 生产取证）：切 PG 后 asyncpg 严格类型检查暴露存量
「值类型 vs 列类型」契约错——qB 行把 Python bool 写入 super_seeding(VARCHAR)、
TR 行把 int 写入 torrent_id(VARCHAR)——info sync 整批 DataError、size 回填
断供 4 天（详见记忆 btdeck-pg-size0-sync-batch-failure）。

本文件在真实 PG 16 上锚定四层契约不回退：
1. 修复后行形态（qB super_seeding "0"/"1" 文本、TR torrent_id str、
   enabled=1 int→Boolean 方言层安全）经 bulk_upsert_with_retry 全批 committed；
2. size=0 占位行的 info sync 回填链路（has_torrent_info_changes 判变 →
   bulk update → size 回填成功）；
3. 负例钉死：bool/int 原形态在 asyncpg 下必现 DataError（保护 helper
   归一的必要性）；且经 bulk_upsert_with_retry 时坏行被行级隔离
   （Fix-B）——好行照常提交、坏行不入库，整批不再断供；
4. tracker.py 两函数 DB 比较点：torrent_id 为 str 的行以 str 值查询命中
   （text() 原生 SQL + ORM where 与修复后代码完全同形）；int 参数必现
   DataError（钉死「勿把 int 传回 DB 比较」的契约）。

RPC 参数（change_torrent/get_torrent 需要原生 int id）不在本文件范围。
SQLite 全量回归由既有 regression.yml backend job 覆盖。
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Coroutine, Dict, List

import pytest

# 兄弟模块 fixture 经同目录 conftest.py 再导出（pytest 自动发现，无需显式 import）
from test_pg_smoke import _make_cfg  # noqa: E402

pytestmark = pytest.mark.skipif(
    os.getenv("DB_TYPE", "sqlite") != "postgresql" or not os.getenv("BTDECK_PG_TEST_ADMIN_DSN", ""),
    reason="PG 集成测试需要 DB_TYPE=postgresql + BTDECK_PG_TEST_ADMIN_DSN（CI postgres service）",
)

BASELINE_HEAD = "c9e0f1a2b3c4"


def _init_baseline() -> None:
    from app.core import pg_baseline
    from app.core.model_registry import register_all_models

    register_all_models()
    assert pg_baseline.initialize_pg_baseline(_make_cfg(), BASELINE_HEAD) is True


async def _make_async_session_maker():
    """在 fresh_pg_db 隔离新库上自建 async engine + session 工厂。

    app.database.AsyncSessionLocal 的 engine URL 在模块导入时固化（连 env
    默认库），而 fresh_pg_db 是运行时 monkeypatch settings.DB_NAME 的随机新库；
    build_database_url 每次现读 settings，故此处即时构造指向新库的引擎。
    调用方负责 await engine.dispose()（见 _run_pg_contract_case）。
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.database import build_database_url

    engine = create_async_engine(build_database_url(async_driver=True), pool_pre_ping=True)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, maker


async def _run_pg_contract_case(case: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
    """标准用例骨架：基线建表 → 自建 async engine → 执行用例 → dispose。"""
    _init_baseline()
    engine, maker = await _make_async_session_maker()
    try:
        await case(maker)
    finally:
        await engine.dispose()


def _qb_row(dl_id: str, hash_hex: str, *, super_seeding: Any = "0", size: float = 1024.0) -> Dict[str, Any]:
    """qB 全量同步行 dict（与 torrents_async.qb_add_torrents_async 修复后同形）。

    enabled 保持 int 1（生产原形态；asyncpg 方言 Boolean 类型层转换安全，
    已实证无需修改——本用例同时守护该结论不回退）。
    """
    now = datetime.now()
    return {
        "info_id": f"info-qb-{hash_hex[:12]}",
        "downloader_id": dl_id,
        "downloader_name": "pg-contract-probe",
        "torrent_id": hash_hex,
        "hash": hash_hex,
        "name": f"pg contract probe {hash_hex[:8]}",
        "save_path": "/data/probe",
        "size": size,
        "status": "stopped",
        "progress": 50.0,
        "torrent_file": "/config/qbittorrent/BT_backup/probe.torrent",
        "added_date": now,
        "completed_date": None,
        "tags": "",
        "category": "",
        "super_seeding": super_seeding,
        "enabled": 1,
        "create_time": now,
        "create_by": "admin",
        "update_time": now,
        "update_by": "admin",
        "dr": 0,
    }


def _tr_row(dl_id: str, torrent_id: Any, hash_hex: str, *, size: float = 2048.0) -> Dict[str, Any]:
    """TR 全量同步行 dict（与 torrents_async.tr_add_torrents_async 修复后同形）。

    torrent_id 修复后为 str(torrent_info.id)；传 int 即原始契约错形态（负例用）。
    """
    now = datetime.now()
    return {
        "info_id": f"info-tr-{hash_hex[:12]}",
        "downloader_id": dl_id,
        "downloader_name": "pg-contract-probe",
        "torrent_id": torrent_id,
        "hash": hash_hex,
        "name": f"pg contract probe tr {hash_hex[:8]}",
        "status": "stopped",
        "error_reason": "",
        "save_path": "/var/lib/transmission/downloads",
        "size": size,
        "progress": 0.0,
        "torrent_file": "/var/lib/transmission/probe.torrent",
        "added_date": now,
        "completed_date": None,
        "tags": "",
        "category": "",
        "enabled": 1,
        "create_time": now,
        "create_by": "admin",
        "update_time": now,
        "update_by": "admin",
        "dr": 0,
    }


def _assert_dataerror_in_chain(exc: BaseException) -> None:
    """断言异常链（orig / __cause__）上存在类名为 DataError 的原始异常。

    asyncpg 对「值类型 vs 列类型」契约错抛 exceptions.DataError；SQLAlchemy
    包装为 StatementError 后原始异常挂在 .orig。与 sync_db_write
    _is_param_encode_error 同一判定口径（类名检查，不硬绑定驱动导入）。
    """
    _assert_error_class_in_chain(exc, {"DataError"})


def _assert_db_contract_error_in_chain(exc: BaseException) -> None:
    """断言异常链上存在 asyncpg 确定性 DB 契约错误（DataError 或 UndefinedFunctionError）。"""
    _assert_error_class_in_chain(exc, {"DataError", "UndefinedFunctionError"})


def _assert_error_class_in_chain(exc: BaseException, class_names: set) -> None:
    seen: set = set()
    candidate: BaseException | None = exc
    while candidate is not None and id(candidate) not in seen:
        seen.add(id(candidate))
        if type(candidate).__name__ in class_names:
            return
        candidate = getattr(candidate, "orig", None) or getattr(candidate, "__cause__", None)
    pytest.fail(f"异常链上未找到 asyncpg 契约错误 {sorted(class_names)}: {exc!r}")


class TestFixedRowShapesCommit:
    """契约 1：修复后行形态（qB 文本 super_seeding / TR str torrent_id）全批 committed。"""

    async def test_qb_and_tr_fixed_shapes_commit(self, fresh_pg_db: str) -> None:
        from sqlalchemy import select

        from app.services.sync_db_write import bulk_upsert_with_retry
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            qb_on = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="1")
            qb_off = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="0")
            tr_a = _tr_row(dl_id, str(101), uuid.uuid4().hex)
            tr_b = _tr_row(dl_id, str(102), uuid.uuid4().hex)
            to_insert: List[Dict[str, Any]] = [qb_on, qb_off, tr_a, tr_b]

            async with maker() as session:
                stats = await bulk_upsert_with_retry(
                    session, to_insert, [], model=TorrentInfo, label="pg-row-contract-insert"
                )
                assert stats.committed == 4
                assert stats.quarantined == 0

                rows = (
                    (await session.execute(select(TorrentInfo).where(TorrentInfo.downloader_id == dl_id)))
                    .scalars()
                    .all()
                )
                assert len(rows) == 4
                by_hash = {row.hash: row for row in rows}
                # qB 形态：super_seeding 为 "0"/"1" 文本（与 torrent_crud_service /
                # advanced_search 白名单口径一致）
                assert by_hash[qb_on["hash"]].super_seeding == "1"
                assert by_hash[qb_off["hash"]].super_seeding == "0"
                # TR 形态：torrent_id 为 str（int 原形态已归一）
                assert by_hash[tr_a["hash"]].torrent_id == "101"
                assert isinstance(by_hash[tr_a["hash"]].torrent_id, str)
                assert by_hash[tr_b["hash"]].torrent_id == "102"
                # enabled=1(int) → Boolean 方言层转换安全（已实证结论守护）
                assert bool(by_hash[qb_on["hash"]].enabled) is True

        await _run_pg_contract_case(case)


class TestSizeZeroBackfill:
    """契约 2：size=0 占位行经 has_torrent_info_changes 判变 → bulk update 回填。"""

    async def test_size_zero_backfilled_by_bulk_update(self, fresh_pg_db: str) -> None:
        from sqlalchemy import select

        from app.services.sync_db_write import bulk_upsert_with_retry, has_torrent_info_changes
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            # 添加种子首命中轮询的占位形态：size=0
            placeholder = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="0", size=0.0)
            async with maker() as session:
                await bulk_upsert_with_retry(
                    session, [placeholder], [], model=TorrentInfo, label="pg-row-contract-placeholder"
                )

                # 10 分钟周期 info sync：远端已返回真实 size，变更检测须判 True
                cached_row = {
                    "info_id": placeholder["info_id"],
                    "size": 0.0,
                    "progress": 50.0,
                    "status": "stopped",
                }
                refreshed = {**placeholder, "size": 123456789.0, "update_time": datetime.now()}
                assert has_torrent_info_changes(cached_row, refreshed) is True

                stats = await bulk_upsert_with_retry(
                    session, [], [refreshed], model=TorrentInfo, label="pg-row-contract-backfill"
                )
                assert stats.committed == 1
                assert stats.quarantined == 0

                row = (
                    await session.execute(select(TorrentInfo).where(TorrentInfo.info_id == placeholder["info_id"]))
                ).scalar_one()
                assert row.size == 123456789.0

        await _run_pg_contract_case(case)


class TestContractViolationQuarantine:
    """契约 3a（Fix-B）：坏行行级隔离——好行照常提交、坏行不入库、整批不再断供。"""

    async def test_bool_and_int_violations_quarantined_good_rows_committed(self, fresh_pg_db: str) -> None:
        from sqlalchemy import select

        from app.services.sync_db_write import bulk_upsert_with_retry
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            good_qb = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="0")
            # 原始契约错形态：qB super_seeding bool（生产 510 次 DataError 中 $15 bool ×270）
            bad_bool = _qb_row(dl_id, uuid.uuid4().hex, super_seeding=True)
            good_tr = _tr_row(dl_id, str(201), uuid.uuid4().hex)
            # 原始契约错形态：TR torrent_id int（$4 int ×240）
            bad_int = _tr_row(dl_id, 202, uuid.uuid4().hex)

            async with maker() as session:
                # Fix-B：不再整批上抛，坏行隔离、好行提交
                stats = await bulk_upsert_with_retry(
                    session,
                    [good_qb, bad_bool, good_tr, bad_int],
                    [],
                    model=TorrentInfo,
                    batch_size=2,  # 强制多批，覆盖批内坏行与批边界两种触发位
                    label="pg-row-contract-quarantine",
                )
                assert stats.quarantined == 2
                assert stats.committed == 2

                rows = (
                    (await session.execute(select(TorrentInfo.hash).where(TorrentInfo.downloader_id == dl_id)))
                    .scalars()
                    .all()
                )
                assert sorted(rows) == sorted([good_qb["hash"], good_tr["hash"]])
                assert bad_bool["hash"] not in rows
                assert bad_int["hash"] not in rows

        await _run_pg_contract_case(case)


class TestRawContractViolationsRaiseDataError:
    """契约 3b（负例钉死）：bool/int 原形态绕过 Fix-B 直写必现 DataError。

    保护两点不回退：helper 归一的必要性（归一前的原始形态确实打不进去）、
    Fix-B 隔离触发条件的真实性（_is_param_encode_error 判定的错误确实会发生）。
    """

    async def test_raw_bool_super_seeding_raises_dataerror(self, fresh_pg_db: str) -> None:
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            bad = _qb_row(dl_id, uuid.uuid4().hex, super_seeding=True)
            async with maker() as session:
                with pytest.raises(Exception) as exc_info:
                    await session.run_sync(lambda s: s.bulk_insert_mappings(TorrentInfo, [bad]))
                _assert_dataerror_in_chain(exc_info.value)
                await session.rollback()

        await _run_pg_contract_case(case)

    async def test_raw_int_torrent_id_raises_dataerror(self, fresh_pg_db: str) -> None:
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            bad = _tr_row(dl_id, 303, uuid.uuid4().hex)
            async with maker() as session:
                with pytest.raises(Exception) as exc_info:
                    await session.run_sync(lambda s: s.bulk_insert_mappings(TorrentInfo, [bad]))
                _assert_dataerror_in_chain(exc_info.value)
                await session.rollback()

        await _run_pg_contract_case(case)


class TestAwareDatetimeContract:
    """契约 5：aware datetime 写 timestamp-without-tz 列（TR done_date 形态）。

    transmission_rpc 7.x done_date 返回 aware 本地 datetime，asyncpg 下写
    DateTime 列必现 DataError（can't subtract offset-naive and offset-aware
    datetimes，$14/completed_date）；断供期同形错被 torrent_id int（$4）
    掩盖（executemany 首坏参数 abort），2026-11-26 修复 torrent_id 后暴露
    为 TR 系 ~98% 行隔离的根因（已完成种子 doneDate 非 0 全中招，未完成行
    None 绕过）。修复形态：_tr_datetime_naive_local 归一 naive 本地。
    """

    async def test_aware_completed_date_quarantined_naive_commits(self, fresh_pg_db: str, caplog) -> None:
        from datetime import datetime, timedelta, timezone

        from sqlalchemy import select

        from app.api.endpoints.torrents_async import _tr_datetime_naive_local
        from app.services.sync_db_write import bulk_upsert_with_retry
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            aware_done = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))

            def row(tag: str, completed: Any) -> Dict[str, Any]:
                base = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="0")
                base["info_id"] = f"info-{tag}"
                base["completed_date"] = completed
                return base

            async with maker() as session:
                # 负例：aware 形态（修复前代码产物）必被隔离，好行不受影响
                with caplog.at_level(logging.WARNING, logger="app.services.sync_db_write"):
                    stats = await bulk_upsert_with_retry(
                        session,
                        [row("aware-bad", aware_done), row("none-ok", None)],
                        [],
                        model=TorrentInfo,
                        label="pg-aware-contract",
                    )
                assert stats.quarantined == 1
                assert stats.committed == 1

                # 隔离日志根因类名生效（e45b2d8 前记外层包装名 DBAPIError 掩盖 asyncpg DataError）
                quarantine_records = [r for r in caplog.records if "row_quarantined" in r.getMessage()]
                assert quarantine_records, "缺 row_quarantined WARNING"
                assert "DataError" in quarantine_records[0].getMessage()

                # 正例：修复后代码形态（helper 归一 naive）正常提交且回读值正确
                fixed = row("aware-fixed", _tr_datetime_naive_local(aware_done))
                assert fixed["completed_date"].tzinfo is None
                stats = await bulk_upsert_with_retry(
                    session, [fixed], [], model=TorrentInfo, label="pg-aware-contract-fixed"
                )
                assert stats.committed == 1
                assert stats.quarantined == 0

                got = (
                    await session.execute(
                        select(TorrentInfo.completed_date).where(TorrentInfo.info_id == "info-aware-fixed")
                    )
                ).scalar_one()
                assert got == aware_done.astimezone().replace(tzinfo=None)

        await _run_pg_contract_case(case)

    async def test_raw_aware_completed_date_raises_dataerror(self, fresh_pg_db: str) -> None:
        from datetime import datetime, timedelta, timezone

        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            aware_done = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))
            bad = _qb_row(dl_id, uuid.uuid4().hex, super_seeding="0")
            bad["completed_date"] = aware_done
            async with maker() as session:
                with pytest.raises(Exception) as exc_info:
                    await session.run_sync(lambda s: s.bulk_insert_mappings(TorrentInfo, [bad]))
                _assert_dataerror_in_chain(exc_info.value)
                await session.rollback()

        await _run_pg_contract_case(case)


class TestTrackerDbComparisonPoints:
    """契约 4：tracker.py 两函数 DB 比较点（str 形态命中 / int 形态必现 DataError）。

    与修复后代码完全同形：
    - tr_change_torrents_tracker：text() 原生 SQL ``torrent_id=:torrent_id`` 参数 str
    - tr_add_torrents_tracker / tr_change_torrents_tracker：ORM where ``==`` str
    TR RPC 调用（change_torrent/get_torrent）需要原生 int id，不在本文件范围。
    """

    async def test_str_torrent_id_hits_text_sql_and_orm(self, fresh_pg_db: str) -> None:
        from sqlalchemy import select, text

        from app.services.sync_db_write import bulk_upsert_with_retry
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            row = _tr_row(dl_id, "424242", uuid.uuid4().hex)
            async with maker() as session:
                await bulk_upsert_with_retry(session, [row], [], model=TorrentInfo, label="pg-tracker-comp-seed")

                # 同形 1：text() 原生 SQL（tr_change_torrents_tracker 修复后形态）
                hit = (
                    await session.execute(
                        text(
                            "select info_id from torrent_info "
                            "where torrent_id=:torrent_id and downloader_id=:downloader_id"
                        ),
                        {"torrent_id": "424242", "downloader_id": dl_id},
                    )
                ).scalar_one_or_none()
                assert hit == row["info_id"]

                # 同形 2：ORM where（tr_add_torrents_tracker 修复后形态）
                hit_orm = (
                    await session.execute(
                        select(TorrentInfo.info_id).where(
                            TorrentInfo.torrent_id == "424242",
                            TorrentInfo.downloader_id == dl_id,
                        )
                    )
                ).scalar_one_or_none()
                assert hit_orm == row["info_id"]

        await _run_pg_contract_case(case)

    async def test_int_torrent_id_param_raises_dataerror(self, fresh_pg_db: str) -> None:
        from sqlalchemy import select, text

        from app.services.sync_db_write import bulk_upsert_with_retry
        from app.torrents.models import TorrentInfo

        async def case(maker: Any) -> None:
            dl_id = f"pg_dl_{uuid.uuid4().hex[:8]}"
            row = _tr_row(dl_id, "515151", uuid.uuid4().hex)
            async with maker() as session:
                await bulk_upsert_with_retry(session, [row], [], model=TorrentInfo, label="pg-tracker-neg-seed")

                # 负例 1：text() 参数 int（修复前的生产事故形态）必现 DataError
                with pytest.raises(Exception) as exc_info:
                    await session.execute(
                        text(
                            "select info_id from torrent_info "
                            "where torrent_id=:torrent_id and downloader_id=:downloader_id"
                        ),
                        {"torrent_id": 515151, "downloader_id": dl_id},
                    )
                _assert_dataerror_in_chain(exc_info.value)
                await session.rollback()

                # 负例 2：ORM 比较 int 同理必现确定性错误。签名与写路径不同：
                # ORM where 编译为 ``varchar = integer`` → UndefinedFunctionError
                # （operator 不存在）；写路径 bulk 参数化绑定才是 DataError（生产
                # 510 次 DataError 全部来自 sync 写路径）。查询路径错误原有行为
                # 直接上抛，无隔离需求；此处钉死「勿把 int 传回 DB 比较」契约。
                with pytest.raises(Exception) as exc_info_orm:
                    await session.execute(
                        select(TorrentInfo.info_id).where(
                            TorrentInfo.torrent_id == 515151,
                            TorrentInfo.downloader_id == dl_id,
                        )
                    )
                _assert_db_contract_error_in_chain(exc_info_orm.value)
                await session.rollback()

        await _run_pg_contract_case(case)
