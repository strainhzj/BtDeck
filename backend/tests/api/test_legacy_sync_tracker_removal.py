"""legacy 应急回退同步（sync_add_tracker）污染守卫与移除对账行为测试。

背景（2026-11-30 tracker 域筛选 review 修复批）：
- a1c865e 给 qb 分支补 is_valid_tracker_url 后，若远程回报条目全部被过滤，
  current_tracker_urls 变为空集合，mark_removed 的空集合保护会跳过对账，
  已被远端移除的旧 tracker 行（dr=0）驻留为可命中僵尸行。
- 修复：mark_removed_trackers_batch 增加 allow_empty 逃生口，仅当「远程确有
  回报条目、但全部被守卫过滤」时以权威空集对账；远程无条目仍跳过。
"""

from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.endpoints import torrent_sync
from app.api.endpoints.torrent_helpers import get_torrent_infos
from app.database import Base
from app.torrents.models import TrackerInfo, TorrentInfo
from tests.api.conftest import make_torrent

_POLLUTED_URL = "Tracker({'url': 'https://polluted.example/announce', 'msg': ''})"


@pytest.fixture
def db_session():
    """内存 SQLite（StaticPool），只建本文件用到的两张表。"""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[TorrentInfo.__table__, TrackerInfo.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine, tables=[TrackerInfo.__table__, TorrentInfo.__table__])


def _add_tracker_row(db, torrent, tracker_id, url, host):
    now = datetime(2026, 1, 1, 12, 0, 0)
    db.add(
        TrackerInfo(
            tracker_id=tracker_id,
            torrent_info_id=torrent.info_id,
            tracker_name=url,
            tracker_url=url,
            tracker_host=host,
            create_time=now,
            create_by="tester",
            update_time=now,
            update_by="tester",
            dr=0,
        )
    )
    db.commit()


class TestLegacySyncAddTrackerRemoval:
    def test_all_reported_filtered_marks_stale_rows_removed(self, db_session):
        """远程只回报污染条目 → 旧行按权威空集软删、污染条目不入库、不再命中筛选。"""
        torrent = make_torrent(
            db_session,
            info_id="legacy-all-filtered",
            downloader_id="dl-a",
            hash_="h-legacy-all",
            name="legacy-all-filtered",
            size=1024,
        )
        _add_tracker_row(db_session, torrent, "trk-legacy-old", "https://old.example/announce", "old.example")

        torrent_sync.sync_add_tracker(
            db_session,
            0,
            "update",
            SimpleNamespace(trackers=[{"url": _POLLUTED_URL, "status": 3, "msg": ""}]),
            torrent.info_id,
        )
        db_session.commit()

        rows = db_session.query(TrackerInfo).filter(TrackerInfo.torrent_info_id == torrent.info_id).all()
        assert [(row.tracker_url, row.dr) for row in rows] == [("https://old.example/announce", 1)]
        assert get_torrent_infos(db_session, tracker_domain="old.example", include_trackers=False)["total"] == 0

    def test_no_reported_trackers_keeps_empty_set_guard(self, db_session):
        """远程无任何条目 → 空集合保护仍生效，旧行保持 dr=0。"""
        torrent = make_torrent(
            db_session,
            info_id="legacy-empty-report",
            downloader_id="dl-a",
            hash_="h-legacy-empty",
            name="legacy-empty-report",
            size=1024,
        )
        _add_tracker_row(db_session, torrent, "trk-legacy-keep", "https://keep.example/announce", "keep.example")

        torrent_sync.sync_add_tracker(db_session, 0, "update", SimpleNamespace(trackers=[]), torrent.info_id)
        db_session.commit()

        row = db_session.query(TrackerInfo).filter(TrackerInfo.torrent_info_id == torrent.info_id).one()
        assert (row.tracker_url, row.dr) == ("https://keep.example/announce", 0)
        assert get_torrent_infos(db_session, tracker_domain="keep.example", include_trackers=False)["total"] == 1

    def test_mixed_report_keeps_valid_row_and_writes_host(self, db_session):
        """混合回报：有效条目正常落库（host 带端口），污染条目不入库。"""
        torrent = make_torrent(
            db_session,
            info_id="legacy-mixed-report",
            downloader_id="dl-a",
            hash_="h-legacy-mixed",
            name="legacy-mixed-report",
            size=1024,
        )

        torrent_sync.sync_add_tracker(
            db_session,
            0,
            "update",
            SimpleNamespace(
                trackers=[
                    {"url": "https://new.example:8443/announce", "status": 2, "msg": ""},
                    {"url": _POLLUTED_URL, "status": 3, "msg": ""},
                ]
            ),
            torrent.info_id,
        )
        db_session.commit()

        rows = (
            db_session.query(TrackerInfo)
            .filter(TrackerInfo.torrent_info_id == torrent.info_id, TrackerInfo.dr == 0)
            .all()
        )
        assert [(row.tracker_url, row.tracker_host) for row in rows] == [
            ("https://new.example:8443/announce", "new.example:8443")
        ]
        polluted = db_session.query(TrackerInfo).filter(TrackerInfo.tracker_url == _POLLUTED_URL).all()
        assert polluted == []
        assert get_torrent_infos(db_session, tracker_domain="new.example", include_trackers=False)["total"] == 1
