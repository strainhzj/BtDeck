"""源码守卫：tracker.py 四写端点必须落 tracker_host（tracker 域筛选治理批 2026-11-30）。

背景：qb/tr_add_torrents_tracker 与 qb/tr_change_torrents_tracker 四处构造
TrackerInfo 时曾省略 tracker_host → 落库 NULL。生产实证（P2 探针）这些 NULL 行
是域筛选 URL 回退臂仅存的命中面（烧 ~95% 求值耗时服务 15 行）；治理批写端点
修复 + 迁移 c8b7a6d5e4f3 存量回填后 URL 臂退场——本守卫防止写端点回退重新
打开 NULL 口子（URL 臂已删，NULL host 行将永久不可被域筛选命中）。

形态参考：4115f9b 回归保护批的 inspect.getsource 源码守卫先例。
"""

import inspect

from app.api.endpoints import torrent_sync, tracker

_GUARDED_FUNCTIONS = (
    "qb_add_torrents_tracker",
    "tr_add_torrents_tracker",
    "qb_change_torrents_tracker",
    "tr_change_torrents_tracker",
)


def test_tracker_write_endpoints_fill_tracker_host():
    """四个 TrackerInfo 写端点必须以 tracker_host=extract_tracker_host(...) 落 host。"""
    for name in _GUARDED_FUNCTIONS:
        fn = getattr(tracker, name, None)
        assert fn is not None, f"tracker.{name} 不存在（函数被重命名？请同步更新守卫）"
        src = inspect.getsource(fn)
        assert "tracker_host=extract_tracker_host(" in src, (
            f"{name} 未写 tracker_host（NULL 口子回退——域筛选 URL 臂已退场，" "NULL host 行将永久不可被域名筛选命中）"
        )


def test_legacy_sync_add_tracker_filters_polluted_urls():
    """legacy 应急回退同步路径的 qb 分支必须拦截污染 URL。

    背景：torrent_sync.sync_add_tracker 是主链路收编（
    SYNC_CANONICAL_COORDINATOR_ENABLED=True）后的应急回退实现；132aad6
    污染根修只守卫了 torrents_async 采集循环与 tracker.py 读回入库，
    遗漏本分支——若回退开关被翻转，qB 内存量 Tracker repr 条目会重新
    入库（tracker_host='Unknown'，域筛选不可命中）。生产 103 行冻结
    存量即该形态历史入留（2026-11-30 探针实证）。守卫断言守卫调用
    存在而非值来源（构造器省略形态 grep 不可见先例）。
    """
    src = inspect.getsource(torrent_sync.sync_add_tracker)
    assert "is_valid_tracker_url(" in src, (
        "sync_add_tracker 缺少 is_valid_tracker_url 守卫（应急回退路径"
        "可重新引入 Tracker repr 污染行，tracker_host='Unknown'）"
    )
    # 全部回报被守卫过滤时必须以 allow_empty 逃生口做移除对账（防不可命中的
    # 僵尸行驻留，2026-11-30 review 修复批）；空集合保护默认值不得移除。
    assert "allow_empty=" in src, "sync_add_tracker 缺少 allow_empty 逃生口（全过滤回报无法清理旧 tracker 行）"
