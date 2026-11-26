# -*- coding: utf-8 -*-
"""同步行 dict 字段类型契约行为审计（2026-11-26 双层契约错修复批）。

【定位】源码守卫（test_sync_row_contract_guard.py）钉死「构造点写法」，
PG 契约测试（test_pg_sync_row_contract.py）钉死「数据层语义」——本文件补
中间层：**真实同步函数产出的行 dict 字段类型**。用与生产下载器返回形态
一致的 fake 种子（transmission_rpc 的 Status 枚举 / aware datetime 属性 /
epoch fields、qBittorrent 的 bool super_seeding / epoch 字段）驱动
qb/tr_add_torrents_info_only_async，捕获 bulk_upsert_with_retry 输入，
断言四类契约字段（super_seeding / torrent_id / added_date / completed_date）
的 Python 类型与值域——任何一行类型漂移立即红，无需等真 PG。

【形态保真要点】
- TR status 用库真实 Status(str, Enum) 枚举（既有 fake 的 int 6 是失真形态：
  convert_transmission_status 对未命中 key 原样返回，枚举/str 行为不同）；
- TR done_date/added_date 用 aware datetime（库属性真实形态，第二层契约错
  根因），fields["addedDate"] 用 epoch int（async 路径走 _parse_qb_epoch）；
- qB super_seeding 用 bool True（第一层契约错根因形态）。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.database import Base
from app.torrents.models import TorrentInfo
from app.api.endpoints import torrents_async

# transmission_rpc 真实状态枚举（str 子类）；测试环境与生产同库版本
from transmission_rpc.torrent import Status as TrStatus

ADDED_DT = datetime(2026, 1, 1, 12, 0, 0)
ADDED_TS = int(ADDED_DT.timestamp())
DONE_AWARE = datetime(2026, 2, 3, 8, 30, 0, tzinfo=timezone(timedelta(hours=8)))


@pytest.fixture
async def info_db():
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


def _downloader(nickname: str) -> SimpleNamespace:
    return SimpleNamespace(
        downloader_id=f"dl-{nickname}",
        nickname=nickname,
        host="localhost",
        port=8080,
        username="admin",
        password="secret",
    )


# ==================== TR 形态（transmission_rpc 真实属性） ====================


def _tr_seed(i: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=i,  # 生产形态：int（第一层契约错根因字段）
        hashString=f"trh{i:040x}",
        name=f"tr-probe-{i}",
        status=TrStatus("seeding"),  # 生产形态：Status(str, Enum) 枚举
        error=0,
        error_string="",
        download_dir="/downloads",
        total_size=4096,  # int → Float 列（方言层自愈，已实证）
        percent_done=0.5,
        torrent_file="/downloads/tr-probe.torrent",
        added_date=datetime(2026, 1, 1, 4, 0, 0, tzinfo=timezone.utc),  # aware（库属性形态）
        fields={"addedDate": ADDED_TS},  # async 路径实际取值源：epoch int
        done_date=DONE_AWARE,  # aware 本地（第二层契约错根因形态）
        labels=[],
        ratio=1.5,
        seed_ratio_limit=2.0,
    )


def _make_tr_client(seeds):
    by_id = {s.id: s for s in seeds}
    client = SimpleNamespace()

    def get_torrents(**kwargs):
        ids = kwargs.get("ids")
        if ids is None:
            return list(by_id.values())
        return [by_id[i] for i in ids]

    client.get_torrents = get_torrents
    return client


class TestTrInfoSyncRowShapes:
    async def test_tr_row_field_type_contract(self, info_db, monkeypatch):
        monkeypatch.setattr(settings, "INFO_SYNC_MAX_TORRENTS_PER_RUN", 100)
        monkeypatch.setattr(settings, "INFO_SYNC_RUN_BUDGET_SECONDS", 600.0)

        client = _make_tr_client([_tr_seed(101)])
        with (
            patch.dict(torrents_async._TR_FULL_SYNC_DONE, {}, clear=True),
            patch.dict(torrents_async._TR_LAST_FULL_SYNC, {}, clear=True),
            patch.object(torrents_async, "bulk_upsert_with_retry", new=AsyncMock()) as bulk_mock,
        ):
            await torrents_async.tr_add_torrents_info_only_async(info_db, [_downloader("tr")], client=client)

        inserted = bulk_mock.await_args.args[1]
        assert len(inserted) == 1
        row = inserted[0]
        # 第一层契约：torrent_id 必须 str（裸 int 在 asyncpg 下整批 DataError）
        assert row["torrent_id"] == "101"
        assert isinstance(row["torrent_id"], str)
        # 第二层契约：completed_date 必须 naive（aware 在 asyncpg 下整行 DataError）
        assert row["completed_date"] is not None
        assert row["completed_date"].tzinfo is None
        assert row["completed_date"] == DONE_AWARE.astimezone().replace(tzinfo=None)
        # added_date 走 _parse_qb_epoch（epoch → naive 本地）
        assert row["added_date"] is not None
        assert row["added_date"].tzinfo is None
        # status：str 子类枚举经 TRANSMISSION_STATUS_MAP 命中归一为纯 str
        assert row["status"] == "seeding"
        assert not hasattr(row["status"], "value") or isinstance(row["status"], str)
        assert isinstance(row["status"], str)

    async def test_tr_incomplete_torrent_completed_date_is_none(self, info_db, monkeypatch):
        """未完成种子 doneDate=0 → 库返回 None → completed_date 透传 None。"""
        monkeypatch.setattr(settings, "INFO_SYNC_MAX_TORRENTS_PER_RUN", 100)
        monkeypatch.setattr(settings, "INFO_SYNC_RUN_BUDGET_SECONDS", 600.0)

        seed = _tr_seed(102)
        seed.done_date = None
        client = _make_tr_client([seed])
        with (
            patch.dict(torrents_async._TR_FULL_SYNC_DONE, {}, clear=True),
            patch.dict(torrents_async._TR_LAST_FULL_SYNC, {}, clear=True),
            patch.object(torrents_async, "bulk_upsert_with_retry", new=AsyncMock()) as bulk_mock,
        ):
            await torrents_async.tr_add_torrents_info_only_async(info_db, [_downloader("tr")], client=client)

        row = bulk_mock.await_args.args[1][0]
        assert row["completed_date"] is None


# ==================== qB 形态（qBittorrent 真实属性） ====================


def _qb_seed(hash_: str) -> SimpleNamespace:
    return SimpleNamespace(
        hash=hash_,
        name=f"qb-probe-{hash_[:8]}",
        save_path="/downloads",
        total_size=4096,
        progress=0.5,
        state="stalledUP",
        added_on=ADDED_TS,
        completion_on=0,
        ratio=1.5,
        ratio_limit=2.0,
        tags="PT",
        category="电影",
        super_seeding=True,  # 生产形态：bool（第一层契约错根因形态）
    )


class TestQbInfoSyncRowShapes:
    async def test_qb_row_super_seeding_text_contract(self, info_db, monkeypatch):
        monkeypatch.setattr(settings, "INFO_SYNC_MAX_TORRENTS_PER_RUN", 100)
        monkeypatch.setattr(settings, "INFO_SYNC_RUN_BUDGET_SECONDS", 600.0)

        client = SimpleNamespace()

        def torrents_info(**kwargs):
            return [_qb_seed(f"qbh{uuid.uuid4().hex[:16]}")]

        client.torrents_info = torrents_info
        with (
            patch.object(torrents_async, "QB_USE_INCREMENTAL_SYNC", False),
            patch.dict(torrents_async._QB_LAST_FULL_SYNC, {}, clear=True),
            patch.object(torrents_async, "bulk_upsert_with_retry", new=AsyncMock()) as bulk_mock,
        ):
            await torrents_async.qb_add_torrents_info_only_async(info_db, [_downloader("qb")], client=client)

        inserted = bulk_mock.await_args.args[1]
        assert len(inserted) == 1
        row = inserted[0]
        # 第一层契约：super_seeding 必须 "0"/"1" 文本（裸 bool 在 asyncpg 下整批 DataError）
        assert row["super_seeding"] == "1"
        assert isinstance(row["super_seeding"], str)
        assert row["super_seeding"] in ("0", "1")
        # torrent_id 用 hash（str），status 经 qB 映射为 str
        assert isinstance(row["torrent_id"], str)
        assert isinstance(row["status"], str)
        # 时间字段 naive 本地（_parse_qb_epoch）
        assert row["added_date"].tzinfo is None
