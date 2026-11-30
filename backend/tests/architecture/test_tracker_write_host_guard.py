"""源码守卫：tracker.py 四写端点必须落 tracker_host（tracker 域筛选治理批 2026-11-30）。

背景：qb/tr_add_torrents_tracker 与 qb/tr_change_torrents_tracker 四处构造
TrackerInfo 时曾省略 tracker_host → 落库 NULL。生产实证（P2 探针）这些 NULL 行
是域筛选 URL 回退臂仅存的命中面（烧 ~95% 求值耗时服务 15 行）；治理批写端点
修复 + 迁移 c8b7a6d5e4f3 存量回填后 URL 臂退场——本守卫防止写端点回退重新
打开 NULL 口子（URL 臂已删，NULL host 行将永久不可被域筛选命中）。

形态参考：4115f9b 回归保护批的 inspect.getsource 源码守卫先例。
"""

import inspect

from app.api.endpoints import tracker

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
