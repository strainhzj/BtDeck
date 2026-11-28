# -*- coding: utf-8 -*-
"""全量同步反向删除对账单测（Fix 2026-11-28）。

修复背景（生产实证 2026-11-28 对账）：qb 13 / tr_kpan 19 / tr_lpan 3 行 stale——
下载器侧已删、DB 未标 dr，种子列表出现僵尸行。结构缺口：
- qB 仅增量 removed 信号一条删除通道（断供期/重启丢信号即永久 stale），全量快照路径无删除 diff；
- TR 完全没有种子级删除标记逻辑。

修复：_diff_and_mark_full_sync_removed（DB 有效行 hash 集与下载器全集差集 →
复用 _mark_qb_removed_torrents 标 dr=1），挂接三个全量路径调用点。
防御：下载器空集跳过；拟删除数超过 DB 有效行一半跳过（防异常快照误删）。
"""

import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.api.endpoints.torrents_async as mod
from app.api.endpoints.torrents_async import _diff_and_mark_full_sync_removed

DL_ID = "dl-reverse-1"


@pytest.fixture
def mark_mock(monkeypatch):
    mock = AsyncMock()
    mock.return_value = SimpleNamespace(committed=0)
    monkeypatch.setattr(mod, "_mark_qb_removed_torrents", mock)
    return mock


async def test_diff_marks_removed_hashes(mark_mock):
    """差集 = DB 有效行 − 下载器全集：多余 hash 被标记（sorted 传入）。"""
    mark_mock.return_value = SimpleNamespace(committed=2)
    await _diff_and_mark_full_sync_removed(
        None, DL_ID, {"h1", "h2"}, {"h1", "h2", "h3", "h4"}, "tr", label="TR_FULL_SYNC"
    )
    mark_mock.assert_awaited_once_with(None, DL_ID, ["h3", "h4"])


async def test_diff_noop_when_no_removed(mark_mock):
    """无差异（下载器与 DB 一致）不触发写路径。"""
    await _diff_and_mark_full_sync_removed(None, DL_ID, {"h1", "h2"}, {"h1", "h2"}, "qb", label="QB_FULL_SYNC")
    mark_mock.assert_not_awaited()


async def test_diff_skip_on_empty_downloader_set(mark_mock):
    """下载器返回空集：跳过（API 异常静默空列表时宁可漏不误删）。"""
    await _diff_and_mark_full_sync_removed(None, DL_ID, set(), {"h1", "h2"}, "qb", label="QB_FULL_SYNC")
    mark_mock.assert_not_awaited()


async def test_diff_skip_when_over_half(mark_mock):
    """拟删除数超过 DB 有效行一半：疑似异常快照，跳过本轮 diff。"""
    await _diff_and_mark_full_sync_removed(
        None, DL_ID, {"keep1"}, {f"h{i}" for i in range(10)}, "tr", label="TR_FULL_SYNC"
    )
    mark_mock.assert_not_awaited()


async def test_diff_boundary_exactly_half_proceeds(mark_mock):
    """恰好一半（10 行拟删 5）不触发比例防御（> 才跳过）。"""
    mark_mock.return_value = SimpleNamespace(committed=5)
    existing = {f"h{i}" for i in range(10)}
    downloader = {f"h{i}" for i in range(5)}
    await _diff_and_mark_full_sync_removed(None, DL_ID, downloader, existing, "tr", label="TR_FULL_SYNC")
    mark_mock.assert_awaited_once()


def test_reverse_diff_call_sites_guard():
    """源码守卫（仿 test_sync_row_contract_guard 模式）：三个全量路径调用点
    与防御条件必须存在——调用点回退（删 diff 调用）时红灯。

    - qb_add_torrents_async：full_snapshot_taken 分支内调用；
    - tr_add_torrents_async：未走活动窗口过滤（base=全集）时调用；
    - tr_add_torrents_info_only_async：cycle_complete 且非窗口过滤时调用。
    """
    for func in (mod.qb_add_torrents_async, mod.tr_add_torrents_async, mod.tr_add_torrents_info_only_async):
        source = inspect.getsource(func)
        assert "_diff_and_mark_full_sync_removed" in source, f"{func.__name__} 缺少反向删除对账调用"
    # helper 的两道防御（空集 / 超半）存在
    helper_src = inspect.getsource(_diff_and_mark_full_sync_removed)
    assert "下载器返回空集" in helper_src
    assert "* 2 > len(existing_hashes)" in helper_src
