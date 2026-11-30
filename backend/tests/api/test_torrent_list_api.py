# -*- coding: utf-8 -*-
"""
种子列表查询 GET /api/v1/torrents/getList 的 API 级回归测试

覆盖范围（40 个测试）：
- 认证拒绝 / 空数据
- 基础查询 + 软删除过滤（回收站 deleted_at + 逻辑删除 dr=1）
- status 复合条件（error 命中 has_tracker_error==True）
- 空多选 panic 防护（downloader_id="," / status=","）
- 过滤条件（多选/单值/LIKE/size区间/size单位/completed_date/tracker子查询/字段大小写契约）
- tracker 筛选语义（tracker_like 空结果返回空；tracker_domain ANY 命中 + matched_domain 标记；like 字面量转义）
- 排序（指定字段/默认/非法字段静默忽略）
- 分页（skip/limit / 超范围）
- 参数验证 422（skip/limit/sort_order）

与 duplicate_torrents 测试的关键差异（经独立审查核实）：
- GET + Query params（非 POST JSON body）
- 认证依赖 require_authenticated_user（非 get_current_user）
- list 元素字段是 camelCase（getList 无 response_model + endpoint 不 dump → Pydantic by_alias 输出）
- data 只有 total/list（无 page/pageSize）
- 分页用 skip/limit（非 page/pageSize）
"""

from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.api import api_router
from app.api.endpoints import torrent_crud as torrent_crud_module
from app.api.endpoints.torrent_crud import reset_tracker_domains_cache
from app.auth.dependencies import require_authenticated_user
from app.database import Base, get_db
from app.downloader.models import BtDownloaders
from app.torrents.models import TorrentInfo, TrackerInfo, TrackerKeywordConfig
from tests.api.conftest import make_torrent

URL = "/api/v1/torrents/getList"
TRACKER_DOMAINS_URL = "/api/v1/torrents/tracker-domains"


# ==================== Fixtures ====================


@pytest.fixture
def db_session():
    """内存 SQLite（StaticPool），建本接口用到的 3 张表。

    convert_to_vo_with_trackers 会逐条查 BtDownloaders 取 downloader_type
    （缺失走默认 qbittorrent，不报错），故必须建 BtDownloaders 表。
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        bind=engine,
        tables=[
            TorrentInfo.__table__,
            TrackerInfo.__table__,
            BtDownloaders.__table__,
            TrackerKeywordConfig.__table__,
        ],
    )
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(
        bind=engine,
        tables=[
            TrackerInfo.__table__,
            TorrentInfo.__table__,
            BtDownloaders.__table__,
            TrackerKeywordConfig.__table__,
        ],
    )


@pytest.fixture
def client(db_session):
    """独立 FastAPI app，覆盖 get_db + require_authenticated_user。

    require_authenticated_user 是 async def，但用同步 lambda 覆盖也能工作
    （FastAPI dependency_overrides 不区分 async/sync）。endpoint 的 _user
    仅作守卫不访问字段，故 SimpleNamespace 内容不重要。
    """
    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[require_authenticated_user] = lambda: SimpleNamespace(username="tester")

    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def _info_ids(body):
    """从响应提取返回的 infoId 集合（camelCase 字段）。"""
    return {item["infoId"] for item in body["data"]["list"]}


# ==================== 组1：认证与空数据 ====================


class TestAuthAndEmpty:
    def test_no_token_returns_401(self, db_session):
        """未覆盖 require_authenticated_user 时 → 401。"""
        app = FastAPI()
        app.include_router(api_router, prefix="/api/v1")

        def override_get_db():
            yield db_session

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.get(URL)
        assert r.status_code == 401

    def test_empty_db_returns_empty_list(self, client):
        """空 DB → code='200', total=0, list=[]。"""
        r = client.get(URL)
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 0
        assert body["data"]["list"] == []


# ==================== 组2：基础查询 + 软删除过滤 ====================


class TestBasicAndSoftDelete:
    def test_basic_list_returns_all_active(self, client, db_session):
        """3 条正常种子 → total=3, 且返回的 infoId 集合精确匹配（强断言，防弱断言假通过）。"""
        for i in range(3):
            make_torrent(
                db_session,
                info_id=f"i{i}",
                downloader_id=f"dl-{i}",
                downloader_name=f"D{i}",
                hash_=f"h{i}",
                name=f"t{i}",
            )
        r = client.get(URL)
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 3
        assert len(body["data"]["list"]) == 3
        assert _info_ids(body) == {"i0", "i1", "i2"}

    def test_error_reason_uses_camel_case_contract(self, client, db_session):
        make_torrent(
            db_session,
            info_id="i-error",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-error",
            name="errored",
            status="error",
            error_reason="No space left on device",
        )

        body = client.get(URL).json()
        item = body["data"]["list"][0]
        assert item["errorReason"] == "No space left on device"
        assert "error_reason" not in item

    def test_recycle_bin_excluded(self, client, db_session):
        """deleted_at 非空的记录被排除（方案B：不同 hash 避免唯一索引冲突）。

        2 条不同 hash 活跃 → total=2 → 把其中 1 条设 deleted_at → total=1（真验证过滤）。
        """
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="t2",
            deleted_at=datetime(2026, 1, 2, 12, 0, 0),
        )

        r = client.get(URL)
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 1  # deleted_at 非空的 i2 被排除
        assert _info_ids(body) == {"i1"}

    def test_dr1_excluded(self, client, db_session):
        """dr=1 的记录被排除（独立于 deleted_at 的过滤维度）。"""
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1", dr=0)
        make_torrent(
            db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="t2", dr=1
        )  # 逻辑删除

        r = client.get(URL)
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 1
        assert _info_ids(body) == {"i1"}


# ==================== 组3：status 复合条件 ====================


class TestStatusCompound:
    """status='error' 命中 status=='error' 或 has_tracker_error==True。"""

    def test_status_single_exact(self, client, db_session):
        """status=seeding → 只返回 status=seeding（断言 name 集合，不只 total）。"""
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h1",
            name="seeding_one",
            status="seeding",
        )
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="paused_one",
            status="paused",
        )

        r = client.get(URL, params={"status": "seeding"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i1"}

    def test_status_error_compound(self, client, db_session):
        """核心：status=downloading + has_tracker_error=True 的种子，status=error 过滤命中它。"""
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h1",
            name="normal_dl",
            status="downloading",
            has_tracker_error=False,
        )
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="tracker_err",
            status="downloading",
            has_tracker_error=True,
        )

        r = client.get(URL, params={"status": "error"})
        body = r.json()
        assert body["code"] == "200"
        # 只有 has_tracker_error=True 的 i2 命中（i1 status=downloading 不命中）
        assert _info_ids(body) == {"i2"}, "status=error 应命中 has_tracker_error=True 的种子"

    def test_status_multi_select(self, client, db_session):
        """status=error,seeding → 同时命中 error 复合 + seeding（断言具体命中集合）。"""
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h1",
            name="hte_one",
            status="downloading",
            has_tracker_error=True,
        )
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="seed_one",
            status="seeding",
        )
        make_torrent(
            db_session,
            info_id="i3",
            downloader_id="dl-c",
            downloader_name="C",
            hash_="h3",
            name="paused_one",
            status="paused",
        )

        r = client.get(URL, params={"status": "error,seeding"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i1", "i2"}  # i1(error复合) + i2(seeding)，i3 不命中


# ==================== 组4：空多选 panic 防护 ====================


class TestEmptyListPanicGuard:
    """downloader_id/status 为 ',' 时空列表防护，不加 IN() 条件。

    断言 code=='200'（异常会返回 code='500' 但 HTTP 仍 200）。
    """

    def test_empty_downloader_id_no_panic(self, client, db_session):
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        r = client.get(URL, params={"downloader_id": ","})
        body = r.json()
        assert body["code"] == "200", f"空列表应走 pass 不加条件，不应 panic: {body.get('msg')}"
        assert body["data"]["total"] == 1

    def test_empty_status_no_panic(self, client, db_session):
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        r = client.get(URL, params={"status": ","})
        body = r.json()
        assert body["code"] == "200", f"空列表应走 pass 不加条件，不应 panic: {body.get('msg')}"
        assert body["data"]["total"] == 1


# ==================== 组5：过滤条件 ====================


class TestFilters:
    def test_downloader_id_multi_select(self, client, db_session):
        """downloader_id='dl-a,dl-b' 多选 → 只含这两 downloader。"""
        make_torrent(db_session, info_id="a1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        make_torrent(db_session, info_id="b1", downloader_id="dl-b", downloader_name="B", hash_="h2", name="t2")
        make_torrent(db_session, info_id="c1", downloader_id="dl-c", downloader_name="C", hash_="h3", name="t3")

        r = client.get(URL, params={"downloader_id": "dl-a,dl-b"})
        body = r.json()
        assert body["code"] == "200"
        ids = {item["downloaderId"] for item in body["data"]["list"]}
        assert ids == {"dl-a", "dl-b"}

    def test_downloader_id_single(self, client, db_session):
        """downloader_id='dl-a' 单值（== 分支）。"""
        make_torrent(db_session, info_id="a1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        make_torrent(db_session, info_id="b1", downloader_id="dl-b", downloader_name="B", hash_="h2", name="t2")

        r = client.get(URL, params={"downloader_id": "dl-a"})
        body = r.json()
        assert body["code"] == "200"
        ids = {item["downloaderId"] for item in body["data"]["list"]}
        assert ids == {"dl-a"}

    def test_name_like_filter(self, client, db_session):
        """name_like='keyword' → 模糊匹配。"""
        make_torrent(
            db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="[keyword] movie"
        )
        make_torrent(
            db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="other thing"
        )

        r = client.get(URL, params={"name_like": "keyword"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i1"}

    def test_downloader_name_like_filter(self, client, db_session):
        """downloader_name_like='Alpha' → 模糊匹配 downloader_name。"""
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="Alpha", hash_="h1", name="t1")
        make_torrent(db_session, info_id="i2", downloader_id="dl-b", downloader_name="Beta", hash_="h2", name="t2")

        r = client.get(URL, params={"downloader_name_like": "Alpha"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i1"}

    def test_size_range_filter(self, client, db_session):
        """size_min=150 + size_max=300 → 区间过滤。"""
        make_torrent(
            db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="small", size=100
        )
        make_torrent(
            db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="mid", size=200
        )
        make_torrent(
            db_session, info_id="i3", downloader_id="dl-c", downloader_name="C", hash_="h3", name="big", size=400
        )

        r = client.get(URL, params={"size_min": "150", "size_max": "300"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i2"}

    def test_size_unit_parsing(self, client, db_session):
        """size_min='1K' → 1024 bytes（单位换算）。"""
        make_torrent(
            db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="tiny", size=500
        )
        make_torrent(
            db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="kilo", size=1024
        )

        r = client.get(URL, params={"size_min": "1K"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i2"}, "1K 应换算为 1024，只命中 size=1024"

    def test_completed_date_range_filter(self, client, db_session):
        """completed_date_min/max 区间过滤。"""
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h1",
            name="early",
            completed_date=datetime(2026, 1, 5, 0, 0, 0),
        )
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="late",
            completed_date=datetime(2026, 3, 5, 0, 0, 0),
        )

        r = client.get(URL, params={"completed_date_min": "2026-02-01", "completed_date_max": "2026-04-01"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i2"}

    def test_tracker_like_filter_hit(self, client, db_session):
        """tracker_like='example' → 子查询命中（关联键是 info_id）。"""
        t1 = make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        make_torrent(db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="t2")

        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add(
            TrackerInfo(
                tracker_id="trk1",
                torrent_info_id=t1.info_id,
                tracker_name="ex",
                tracker_url="http://tracker.example.com/announce",
                create_time=now,
                create_by="tester",
                update_time=now,
                update_by="tester",
                dr=0,
            )
        )
        db_session.commit()

        r = client.get(URL, params={"tracker_like": "example"})
        body = r.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"i1"}

    def test_tracker_like_empty_result_returns_no_torrents(self, client, db_session):
        """tracker_like 子查询空结果时 → 返回空列表（修复前会静默放宽为返回全部）。"""
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        make_torrent(db_session, info_id="i2", downloader_id="dl-b", downloader_name="B", hash_="h2", name="t2")

        r = client.get(URL, params={"tracker_like": "zzznope"})
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 0
        assert body["data"]["list"] == []

    def test_tracker_domain_filter_matches_hostname_without_port(self, client, db_session):
        first = make_torrent(
            db_session,
            info_id="domain-match",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-domain-match",
            name="domain-match",
            size=1024,
        )
        second = make_torrent(
            db_session,
            info_id="domain-other",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h-domain-other",
            name="domain-other",
            size=2048,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add_all(
            [
                TrackerInfo(
                    tracker_id="trk-domain-match",
                    torrent_info_id=first.info_id,
                    tracker_name="match",
                    tracker_url="https://tracker.example.com:8443/announce?key=1",
                    tracker_host="tracker.example.com:8443",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
                TrackerInfo(
                    tracker_id="trk-domain-other",
                    torrent_info_id=second.info_id,
                    tracker_name="other",
                    tracker_url="https://other.example.com/announce",
                    tracker_host="other.example.com",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
            ]
        )
        db_session.commit()

        response = client.get(URL, params={"tracker_domain": "tracker.example.com"})
        body = response.json()

        assert body["code"] == "200"
        assert _info_ids(body) == {"domain-match"}

    def _make_multi_tracker_torrent(self, db_session):
        """构造一个挂 a/b 两站 tracker 的种子（ANY 语义 + matched 标记测试公共数据）。"""
        torrent = make_torrent(
            db_session,
            info_id="multi-tracker",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-multi-tracker",
            name="multi-tracker",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add_all(
            [
                TrackerInfo(
                    tracker_id="trk-a",
                    torrent_info_id=torrent.info_id,
                    tracker_name="a",
                    tracker_url="https://tracker.a.example.com/announce",
                    tracker_host="tracker.a.example.com",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
                TrackerInfo(
                    tracker_id="trk-b",
                    torrent_info_id=torrent.info_id,
                    tracker_name="b",
                    tracker_url="https://tracker.b.example.com:2710/announce",
                    tracker_host="tracker.b.example.com:2710",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
            ]
        )
        db_session.commit()
        return torrent

    @staticmethod
    def _matched_domains_by_url(body):
        """从响应提取 trackerInfo 内 url → matched_domain 的映射（内层保持 snake_case）。"""
        rows = body["data"]["list"][0]["trackerInfo"]
        return {row["tracker_url"]: row.get("matched_domain") for row in rows}

    def test_tracker_domain_marks_matched_tracker_rows(self, client, db_session):
        """ANY 语义：挂 a+b 两站 tracker 的种子筛 a → 整行返回，仅 a 行带 matched_domain 标记。"""
        self._make_multi_tracker_torrent(db_session)

        response = client.get(URL, params={"tracker_domain": "tracker.a.example.com"})
        body = response.json()

        assert body["code"] == "200"
        assert _info_ids(body) == {"multi-tracker"}
        matched = self._matched_domains_by_url(body)
        assert matched["https://tracker.a.example.com/announce"] == "tracker.a.example.com"
        assert matched["https://tracker.b.example.com:2710/announce"] is None

    def test_tracker_domain_multi_select_marks_each_match(self, client, db_session):
        """多选 a,b → 行内两个 tracker 各自标记命中的域名。"""
        self._make_multi_tracker_torrent(db_session)

        response = client.get(URL, params={"tracker_domain": "tracker.a.example.com,tracker.b.example.com"})
        body = response.json()

        assert body["code"] == "200"
        assert _info_ids(body) == {"multi-tracker"}
        matched = self._matched_domains_by_url(body)
        assert matched["https://tracker.a.example.com/announce"] == "tracker.a.example.com"
        assert matched["https://tracker.b.example.com:2710/announce"] == "tracker.b.example.com"

    def test_tracker_domain_url_fallback_retired_null_host_not_matched(self, client, db_session):
        """治理批语义收窄 canary（2026-11-30）：URL 回退六条件退场后，NULL host 行
        即使 tracker_url 命中域名也不再出现在域筛选结果。

        背景：生产实证 URL 臂烧 ~95% 求值耗时只服务 15 行 NULL-host 脏数据；
        写端点已补 tracker_host + 迁移 c8b7a6d5e4f3 存量回填后 NULL host 不应
        再存在——本用例锁定新语义，防止无意回退。"""
        torrent = make_torrent(
            db_session,
            info_id="null-host-canary",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-null-host",
            name="null-host-canary",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        dirty_url = "https://tracker.example.com/announce"
        db_session.add(
            TrackerInfo(
                tracker_id="trk-null-host",
                torrent_info_id=torrent.info_id,
                tracker_name="dirty",
                tracker_url=dirty_url,
                tracker_host=None,
                create_time=now,
                create_by="tester",
                update_time=now,
                update_by="tester",
                dr=0,
            )
        )
        db_session.commit()

        response = client.get(URL, params={"tracker_domain": "tracker.example.com"})
        body = response.json()

        assert body["code"] == "200"
        assert body["data"]["total"] == 0, "NULL host 行不应经 URL 回退命中（治理批语义）"
        assert _info_ids(body) == set()

    def test_tracker_domain_with_port_still_matches_after_governance(self, client, db_session):
        """治理批保留 host 两条件：netloc 带端口形态仍经 "D:端口" 前缀命中。"""
        torrent = make_torrent(
            db_session,
            info_id="port-host-governed",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-port-governed",
            name="port-host-governed",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add(
            TrackerInfo(
                tracker_id="trk-port-governed",
                torrent_info_id=torrent.info_id,
                tracker_name="port",
                tracker_url="https://tracker.example.com:8443/announce?key=1",
                tracker_host="tracker.example.com:8443",
                create_time=now,
                create_by="tester",
                update_time=now,
                update_by="tester",
                dr=0,
            )
        )
        db_session.commit()

        response = client.get(URL, params={"tracker_domain": "tracker.example.com"})
        body = response.json()

        assert body["code"] == "200"
        assert _info_ids(body) == {"port-host-governed"}

    def test_tracker_domain_without_filter_omits_matched_marks(self, client, db_session):
        """未启用 tracker_domain 筛选时 → 所有 tracker 行 matched_domain 均为 None。"""
        self._make_multi_tracker_torrent(db_session)

        response = client.get(URL)
        body = response.json()

        assert body["code"] == "200"
        assert _info_ids(body) == {"multi-tracker"}
        matched = self._matched_domains_by_url(body)
        assert set(matched.values()) == {None}

    def test_with_trackers_false_omits_tracker_details(self, client, db_session):
        """with_trackers=false（移动端列表瘦身）：行内 trackerInfo 为空数组，其余字段不受影响。"""
        self._make_multi_tracker_torrent(db_session)

        slim = client.get(URL, params={"with_trackers": "false"})
        assert slim.json()["code"] == "200"
        slim_row = slim.json()["data"]["list"][0]
        assert _info_ids(slim.json()) == {"multi-tracker"}
        assert slim_row["trackerInfo"] == []
        # 基础字段仍在（瘦身只裁 tracker 明细）
        assert slim_row["name"] == "multi-tracker"

        default = client.get(URL)
        default_row = default.json()["data"]["list"][0]
        assert len(default_row["trackerInfo"]) == 2

    def test_tracker_domain_like_underscore_is_literal(self, client, db_session):
        """like 已转义：筛 myXtracker.example.com 不得经 `_` 单字符通配命中 my_tracker 行。"""
        torrent = make_torrent(
            db_session,
            info_id="underscore-host",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h-underscore",
            name="underscore-host",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add(
            TrackerInfo(
                tracker_id="trk-underscore",
                torrent_info_id=torrent.info_id,
                tracker_name="u",
                tracker_url="https://my_tracker.example.com/announce",
                tracker_host="my_tracker.example.com",
                create_time=now,
                create_by="tester",
                update_time=now,
                update_by="tester",
                dr=0,
            )
        )
        db_session.commit()

        wrong = client.get(URL, params={"tracker_domain": "myXtracker.example.com"})
        assert wrong.json()["code"] == "200"
        assert wrong.json()["data"]["total"] == 0, "转义后 `_` 应按字面量匹配，不得通配命中"

        exact = client.get(URL, params={"tracker_domain": "my_tracker.example.com"})
        body = exact.json()
        assert body["code"] == "200"
        assert _info_ids(body) == {"underscore-host"}
        matched = self._matched_domains_by_url(body)
        assert matched["https://my_tracker.example.com/announce"] == "my_tracker.example.com"

    def test_tracker_domains_endpoint_returns_sorted_synced_domains(self, client, db_session):
        reset_tracker_domains_cache()
        torrent = make_torrent(
            db_session,
            info_id="domain-list",
            downloader_id="dl-a",
            hash_="h-domain-list",
            name="domain-list",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add_all(
            [
                TrackerInfo(
                    tracker_id="trk-domain-z",
                    torrent_info_id=torrent.info_id,
                    tracker_url="https://z.example.com/announce",
                    tracker_host="z.example.com",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
                TrackerInfo(
                    tracker_id="trk-domain-a",
                    torrent_info_id=torrent.info_id,
                    tracker_url="https://a.example.com:9443/announce",
                    tracker_host="a.example.com:9443",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
            ]
        )
        db_session.commit()

        response = client.get(TRACKER_DOMAINS_URL)
        body = response.json()

        assert body["code"] == "200"
        assert body["data"] == ["a.example.com", "z.example.com"]

    def test_tracker_domains_ttl_cache_serves_within_window_and_refreshes_after(self, client, db_session):
        """60s TTL 缓存：窗口内命中缓存（DB 新增不可见），过期后重扫（新域名出现）。"""
        reset_tracker_domains_cache()
        torrent = make_torrent(
            db_session,
            info_id="ttl-cache",
            downloader_id="dl-a",
            hash_="h-ttl-cache",
            name="ttl-cache",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)

        def _add_tracker(tracker_id: str, host: str) -> None:
            db_session.add(
                TrackerInfo(
                    tracker_id=tracker_id,
                    torrent_info_id=torrent.info_id,
                    tracker_url=f"https://{host}/announce",
                    tracker_host=host,
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                )
            )
            db_session.commit()

        _add_tracker("trk-ttl-first", "first.example.com")
        first = client.get(TRACKER_DOMAINS_URL)
        assert first.json()["data"] == ["first.example.com"]

        # 窗口内：DB 新增域名被缓存屏蔽（TTL 语义）
        _add_tracker("trk-ttl-second", "second.example.com")
        cached = client.get(TRACKER_DOMAINS_URL)
        assert cached.json()["data"] == ["first.example.com"]

        # 过期（模拟时间推进）：重扫拿到全部域名
        torrent_crud_module._tracker_domains_cache["at"] = 0.0
        refreshed = client.get(TRACKER_DOMAINS_URL)
        assert refreshed.json()["code"] == "200"
        assert refreshed.json()["data"] == ["first.example.com", "second.example.com"]
        reset_tracker_domains_cache()

    def test_tracker_domains_candidates_come_from_host_only(self, client, db_session):
        """治理批后候选域名与命中面同源（仅 tracker_host）：NULL/'Unknown' host 行不可命中，不得出现在候选。"""
        reset_tracker_domains_cache()
        torrent = make_torrent(
            db_session,
            info_id="domain-candidates",
            downloader_id="dl-a",
            hash_="h-domain-candidates",
            name="domain-candidates",
            size=1024,
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        for tracker_id, tracker_url, tracker_host in [
            ("trk-cand-legacy", "legacy.example:8443/announce", None),  # 无 scheme 旧数据：迁移不回填
            ("trk-cand-unknown", "https://unknown-host.example/announce", "Unknown"),
            ("trk-cand-good", "https://good.example/announce", "good.example"),
        ]:
            db_session.add(
                TrackerInfo(
                    tracker_id=tracker_id,
                    torrent_info_id=torrent.info_id,
                    tracker_name=tracker_url,
                    tracker_url=tracker_url,
                    tracker_host=tracker_host,
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                )
            )
        db_session.commit()

        response = client.get(TRACKER_DOMAINS_URL)
        assert response.json()["data"] == ["good.example"]

        # 锁定语义：不可命中行的域名选中后结果恒空（此前候选与命中面漂移的病灶）
        legacy = client.get(URL, params={"tracker_domain": "legacy.example"})
        assert legacy.json()["data"]["total"] == 0
        matched = client.get(URL, params={"tracker_domain": "good.example"})
        assert matched.json()["data"]["total"] == 1
        reset_tracker_domains_cache()

    def test_single_error_filter_requires_global_content_uniqueness(self, client, db_session):
        make_torrent(
            db_session,
            info_id="single-status-error",
            downloader_id="dl-a",
            hash_="h-single-status-error",
            name="single-status-error",
            size=1024,
            status="error",
        )
        make_torrent(
            db_session,
            info_id="single-tracker-error",
            downloader_id="dl-b",
            hash_="h-single-tracker-error",
            name="single-tracker-error",
            size=2048,
            status="downloading",
            has_tracker_error=True,
        )
        make_torrent(
            db_session,
            info_id="duplicate-error",
            downloader_id="dl-c",
            hash_="h-duplicate-error",
            name="duplicate-content",
            size=4096,
            status="error",
        )
        make_torrent(
            db_session,
            info_id="duplicate-normal",
            downloader_id="dl-d",
            hash_="h-duplicate-normal",
            name="duplicate-content",
            size=4096,
            status="seeding",
        )

        response = client.get(URL, params={"single_error_only": "true"})
        body = response.json()

        assert response.status_code == 200
        assert body["code"] == "200"
        assert _info_ids(body) == {"single-status-error", "single-tracker-error"}

    def test_single_error_filter_uniqueness_ignores_current_tracker_filter(self, client, db_session):
        first = make_torrent(
            db_session,
            info_id="global-duplicate-error",
            downloader_id="dl-a",
            hash_="h-global-duplicate-error",
            name="global-duplicate",
            size=8192,
            status="error",
        )
        second = make_torrent(
            db_session,
            info_id="global-duplicate-normal",
            downloader_id="dl-b",
            hash_="h-global-duplicate-normal",
            name="global-duplicate",
            size=8192,
            status="seeding",
        )
        now = datetime(2026, 1, 1, 12, 0, 0)
        db_session.add_all(
            [
                TrackerInfo(
                    tracker_id="trk-global-a",
                    torrent_info_id=first.info_id,
                    tracker_url="https://only-a.example.com/announce",
                    tracker_host="only-a.example.com",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
                TrackerInfo(
                    tracker_id="trk-global-b",
                    torrent_info_id=second.info_id,
                    tracker_url="https://only-b.example.com/announce",
                    tracker_host="only-b.example.com",
                    create_time=now,
                    create_by="tester",
                    update_time=now,
                    update_by="tester",
                    dr=0,
                ),
            ]
        )
        db_session.commit()

        response = client.get(
            URL,
            params={
                "single_error_only": "true",
                "tracker_domain": "only-a.example.com",
            },
        )
        body = response.json()

        assert response.status_code == 200
        assert body["code"] == "200"
        assert body["data"]["list"] == []


# ==================== 组6：字段大小写契约 ====================


class TestFieldCasingContract:
    """锚定 list 元素字段为 camelCase。

    机制：getList 端点无 response_model + endpoint 不手动 dump，
    Pydantic 默认 by_alias 序列化 TorrentInfoVO（alias_generator=alias_camel）。
    若有人给 getList 加 response_model 或在 endpoint 里 model_dump(by_alias=False)，
    此契约测试会捕获字段风格变化。
    """

    def test_list_elements_use_camel_case(self, client, db_session):
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="Alpha",
            hash_="h1",
            name="test",
            added_date=datetime(2026, 1, 1, 12, 0, 0),
        )
        r = client.get(URL)
        body = r.json()
        item = body["data"]["list"][0]
        # camelCase 字段必须存在
        assert "infoId" in item, "字段应为 camelCase infoId（非 info_id）"
        assert "downloaderName" in item
        assert "addedDate" in item
        # snake_case 字段不应存在
        assert "info_id" not in item
        assert "downloader_name" not in item
        assert item["infoId"] == "i1"
        assert item["downloaderName"] == "Alpha"

    def test_auxiliary_seed_count_is_exposed_as_camel_case(self, client, db_session):
        torrent = make_torrent(
            db_session,
            info_id="aux-1",
            downloader_id="dl-aux",
            downloader_name="Aux",
            hash_="aux-hash",
            name="冰与火之歌S01-S08",
            size=183145798849,
        )
        torrent.auxiliary_seed_count = 31
        db_session.commit()

        body = client.get(URL).json()
        item = next(row for row in body["data"]["list"] if row["infoId"] == "aux-1")

        assert item["auxiliarySeedCount"] == 31
        assert "auxiliary_seed_count" not in item


# ==================== 组7：排序 ====================


class TestSorting:
    def test_sort_by_name_asc(self, client, db_session):
        """sort_by=name + sort_order=asc → 按名称升序（数据全小写保证确定）。"""
        for nm in ["charlie", "alpha", "bravo"]:
            make_torrent(db_session, info_id=nm, downloader_id=f"dl-{nm}", downloader_name=nm, hash_=f"h_{nm}", name=nm)
        r = client.get(URL, params={"sort_by": "name", "sort_order": "asc"})
        body = r.json()
        names = [item["name"] for item in body["data"]["list"]]
        assert names == ["alpha", "bravo", "charlie"]

    def test_sort_by_name_desc(self, client, db_session):
        """sort_by=name + sort_order=desc → 按名称降序（显式锚定 desc 分支，区别于默认值）。"""
        for nm in ["charlie", "alpha", "bravo"]:
            make_torrent(db_session, info_id=nm, downloader_id=f"dl-{nm}", downloader_name=nm, hash_=f"h_{nm}", name=nm)
        r = client.get(URL, params={"sort_by": "name", "sort_order": "desc"})
        body = r.json()
        names = [item["name"] for item in body["data"]["list"]]
        assert names == ["charlie", "bravo", "alpha"], "显式 sort_order=desc 应降序"

    def test_default_sort_added_date_desc(self, client, db_session):
        """不传 sort_by → 默认 added_date 倒序（added_date 差异 ≥1月）。"""
        make_torrent(
            db_session,
            info_id="i1",
            downloader_id="dl-a",
            downloader_name="A",
            hash_="h1",
            name="old",
            added_date=datetime(2026, 1, 1, 0, 0, 0),
        )
        make_torrent(
            db_session,
            info_id="i2",
            downloader_id="dl-b",
            downloader_name="B",
            hash_="h2",
            name="new",
            added_date=datetime(2026, 6, 1, 0, 0, 0),
        )
        r = client.get(URL)
        body = r.json()
        ids = [item["infoId"] for item in body["data"]["list"]]
        assert ids == ["i2", "i1"], "默认应按 added_date 倒序（新的在前）"

    def test_sort_by_invalid_field_ignored(self, client, db_session):
        """sort_by=nonexistent → code='200' 不报错（静默忽略，不断言顺序）。"""
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        r = client.get(URL, params={"sort_by": "nonexistent_field"})
        body = r.json()
        assert body["code"] == "200", "非法 sort_by 应静默忽略不报错"


# ==================== 组8：分页 ====================


class TestPagination:
    def test_skip_limit_pagination(self, client, db_session):
        """5 条，skip=2 + limit=2 → list 2 条, total=5，且返回的是跳过最新 2 条后的中间 2 条。

        数据 added_date 按天递增（i0=1月1日 ... i4=1月5日），默认排序 added_date desc。
        skip=2 跳过最新的 i4/i3，limit=2 返回 i2/i1（i0 被 limit 截断）。
        断言具体 infoId 集合，锁定 skip 真的生效（而非返回任意 2 条）。
        """
        for i in range(5):
            make_torrent(
                db_session,
                info_id=f"i{i}",
                downloader_id=f"dl-{i}",
                downloader_name=f"D{i}",
                hash_=f"h{i}",
                name=f"t{i}",
                added_date=datetime(2026, 1, i + 1, 0, 0, 0),
            )
        r = client.get(URL, params={"skip": 2, "limit": 2})
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 5
        assert len(body["data"]["list"]) == 2
        # 锁定具体返回页（skip 跳过 i4/i3，limit 取 i2/i1）
        assert _info_ids(body) == {"i2", "i1"}

    def test_skip_beyond_range(self, client, db_session):
        """skip 超范围 → list=[] 但 total 正确。"""
        make_torrent(db_session, info_id="i1", downloader_id="dl-a", downloader_name="A", hash_="h1", name="t1")
        r = client.get(URL, params={"skip": 99, "limit": 20})
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["total"] == 1
        assert body["data"]["list"] == []


# ==================== 组9：参数验证 422 ====================


class TestParamValidation:
    def test_skip_negative_returns_422(self, client):
        r = client.get(URL, params={"skip": -1})
        assert r.status_code == 422

    def test_limit_over_max_returns_422(self, client):
        r = client.get(URL, params={"limit": 100001})
        assert r.status_code == 422

    def test_limit_max_boundary_is_allowed(self, client):
        r = client.get(URL, params={"limit": 100000})
        body = r.json()
        assert body["code"] == "200"
        assert body["data"]["pageSize"] == 100000

    def test_invalid_sort_order_returns_422(self, client):
        r = client.get(URL, params={"sort_order": "invalid"})
        assert r.status_code == 422
