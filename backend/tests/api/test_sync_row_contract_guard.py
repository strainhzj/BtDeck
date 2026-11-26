# -*- coding: utf-8 -*-
"""同步写路径行构造源码契约守卫（2026-11-26 双层契约错修复批的回归保护）。

【为什么需要本文件】
PG 契约测试（tests/pg_integration/test_pg_sync_row_contract.py）验证的是
「修复后行形态能写入 PG」，行 dict 由测试自造——若未来有人把 torrents_async /
torrent_sync 的行构造改回危险模式（裸 int torrent_id / 裸 done_date aware /
裸 super_seeding bool），PG 契约测试不会红，契约错会静默回归、直到生产再爆
（断供期 510 次 DataError + 207 种子缺失的教训）。

本文件以纯文本扫描锁定**行构造点源码形态**：
1. 正向规则：修复后的安全形态必须存在（helper 调用 / str() 包裹），且次数
   与修复批落点一致——被人删改即红；
2. 反向规则：历史事故的危险模式禁止重现；
3. 金丝雀：全部规则对内置坏样本自检命中，防止守卫本身因源码格式演化而
   空转（参照 tests/core/test_alembic_dialect_guard.py 的金丝雀模式）。

【覆盖位点与根因对应】
- torrents_async.py：qB super_seeding bool→VARCHAR ×3（第一层）、
  TR torrent_id int→VARCHAR ×2（第一层）、TR completed_date aware→naive ×2
  （第二层，executemany 首坏参数abort曾被 torrent_id 掩盖）
- torrent_sync.py 同步版 tr_add_torrents（种子添加流程活跃路径，
  Fix-A 首轮审计漏掉的 legacy 文件）：torrent_id int / added_date aware UTC
  （偏 8h 语义错）/ completed_date aware
- tracker.py：TR tracker 管理的 DB 比较点 int（text() 参数 + ORM where）
"""

from __future__ import annotations

from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]

_TARGETS = {
    "torrents_async": BACKEND_ROOT / "app" / "api" / "endpoints" / "torrents_async.py",
    "torrent_sync": BACKEND_ROOT / "app" / "api" / "endpoints" / "torrent_sync.py",
    "tracker": BACKEND_ROOT / "app" / "api" / "endpoints" / "tracker.py",
}

# 正向规则：(文件, 必须存在且出现次数≥N 的安全形态片段, 修复批次说明)
_POSITIVE_RULES = [
    (
        "torrents_async",
        '"super_seeding": _qb_super_seeding_text(torrent_info),',
        3,
        "第一层：qB super_seeding bool 归一 helper（3 处调用点）",
    ),
    (
        "torrents_async",
        '"torrent_id": str(torrent_info.id),',
        2,
        "第一层：TR torrent_id str 归一（全量 + info_only）",
    ),
    (
        "torrents_async",
        '"completed_date": _tr_datetime_naive_local(torrent_info.done_date),',
        2,
        "第二层：TR completed_date aware 归一（全量 + info_only）",
    ),
    (
        "torrent_sync",
        "torrent_id=str(torrent_info.id),",
        1,
        "第一层：同步版 tr_add_torrents torrent_id str 归一",
    ),
    (
        "torrent_sync",
        "added_date=_tr_datetime_naive_local(torrent_info.added_date),",
        1,
        "第二层：同步版 added_date aware UTC 归一（兼修 psycopg2 偏 8h 语义错）",
    ),
    (
        "torrent_sync",
        "completed_date=_tr_datetime_naive_local(torrent_info.done_date),",
        1,
        "第二层：同步版 completed_date aware 归一",
    ),
    (
        "tracker",
        "torrentInfoModel.torrent_id == str(torrent_info.id),",
        2,
        "第一层：tracker ORM 比较点 str 归一（add/change 两函数）",
    ),
    (
        "tracker",
        '{"torrent_id": str(torrent_info.id), "downloader_id": downloader_id},',
        1,
        "第一层：tracker text() 原生 SQL 参数 str 归一",
    ),
]

# 反向规则：(文件, 禁止重现的历史事故危险模式, 事故说明)
_NEGATIVE_RULES = [
    (
        "torrents_async",
        '"torrent_id": torrent_info.id,',
        "TR torrent_id 裸 int 写 VARCHAR（断供期 $4 int ×240 的根因）",
    ),
    (
        "torrents_async",
        '"super_seeding": _qb_get_attr(torrent_info, "super_seeding"',
        "qB super_seeding 裸 bool 写 VARCHAR（断供期 $15 bool ×270 的根因）",
    ),
    (
        "torrents_async",
        '"completed_date": torrent_info.done_date if',
        "TR completed_date 裸 aware datetime 写 timestamp-without-tz（457592e 部署后 ~98% 行隔离的根因）",
    ),
    (
        "torrent_sync",
        "torrent_id=torrent_info.id,",
        "同步版 torrent_id 裸 int（psycopg2 str() 自愈掩盖的潜伏契约错）",
    ),
    (
        "torrent_sync",
        "added_date=torrent_info.added_date,",
        "同步版 added_date 裸 aware UTC 属性（偏 8h 语义错 + asyncpg 潜伏契约错）",
    ),
    (
        "torrent_sync",
        "completed_date=torrent_info.done_date",
        "同步版 completed_date 裸 aware datetime",
    ),
    (
        "tracker",
        "torrentInfoModel.torrent_id == torrent_info.id,",
        "tracker ORM 比较点裸 int（PG 报 UndefinedFunctionError varchar=integer）",
    ),
]

# 金丝雀坏样本：历史事故形态原样字符串，用于验证规则集本身有效
_CANARY_BAD_SAMPLES = [
    '"torrent_id": torrent_info.id,',
    '"super_seeding": _qb_get_attr(torrent_info, "super_seeding", False),',
    '"completed_date": torrent_info.done_date if torrent_info.done_date else None,',
    "torrent_id=torrent_info.id,",
    "added_date=torrent_info.added_date,",
    "completed_date=torrent_info.done_date if torrent_info.done_date else None,",
    "torrentInfoModel.torrent_id == torrent_info.id,",
]


def _read(name: str) -> str:
    return _TARGETS[name].read_text(encoding="utf-8")


class TestPositiveRowContractShapes:
    """修复后的安全形态必须存在且次数与修复批落点一致。"""

    @pytest.mark.parametrize(
        "target,snippet,expected_min,reason",
        _POSITIVE_RULES,
        ids=[f"{r[0]}:{r[3][:24]}..." for r in _POSITIVE_RULES],
    )
    def test_safe_shape_present(self, target: str, snippet: str, expected_min: int, reason: str) -> None:
        count = _read(target).count(snippet)
        assert count >= expected_min, (
            f"同步行构造安全形态缺失：{reason}\n目标={_TARGETS[target]}\n"
            f"片段={snippet!r}\n期望≥{expected_min} 处，实际 {count} 处。\n"
            f"该片段是双层契约错修复批的落点，缺失意味着行构造回退到危险形态。"
        )


class TestNegativeDangerousShapes:
    """历史事故危险模式禁止重现（含 psycopg2 自愈掩盖的潜伏形态）。"""

    @pytest.mark.parametrize(
        "target,snippet,reason",
        _NEGATIVE_RULES,
        ids=[f"{r[0]}:{r[2][:24]}..." for r in _NEGATIVE_RULES],
    )
    def test_dangerous_shape_absent(self, target: str, snippet: str, reason: str) -> None:
        assert snippet not in _read(target), (
            f"同步行构造危险模式重现：{reason}\n目标={_TARGETS[target]}\n"
            f"片段={snippet!r}\n"
            f"SQLite/psycopg2 弱类型会掩盖该错，PG(asyncpg) 下整批 DataError 或整行隔离——"
            f"请改用归一 helper（_qb_super_seeding_text / str() / _tr_datetime_naive_local）。"
        )


class TestRuleSetCanary:
    """金丝雀：规则集对历史事故形态原样样本必须全部命中（防守卫空转）。"""

    @pytest.mark.parametrize("bad_sample", _CANARY_BAD_SAMPLES, ids=[s[:32] for s in _CANARY_BAD_SAMPLES])
    def test_canary_bad_sample_is_caught(self, bad_sample: str) -> None:
        hits = [(target, snippet, reason) for target, snippet, reason in _NEGATIVE_RULES if snippet in bad_sample]
        assert hits, (
            f"金丝雀失效：坏样本 {bad_sample!r} 未被任何反向规则命中——"
            f"危险模式清单已与真实事故形态脱节，需要同步更新 _NEGATIVE_RULES。"
        )

    def test_positive_rules_reference_live_helpers(self) -> None:
        """正向规则引用的 helper 必须真实存在于目标模块（防改名后规则悬空）。"""
        torrents_async_src = _read("torrents_async")
        for helper in ("_qb_super_seeding_text", "_tr_datetime_naive_local"):
            assert f"def {helper}(" in torrents_async_src, (
                f"helper {helper} 定义缺失于 torrents_async.py——正向规则引用悬空，" f"归一逻辑可能已被删除。"
            )
