# -*- coding: utf-8 -*-
"""TR 活动窗口 activityDate 归一契约单测（Fix 2026-11-28）。

修复背景（生产实证）：TR 新添加未启动种子 activityDate=0，旧 _coerce_activity_ts
把 0 当有效 epoch 返回 0.0，12h 活动窗口比较（0 < threshold）将其静默过滤——
新增种子不 INSERT，缺口持续到 12h force_full_sync（tr 实际 9837 vs DB 9836
的缺口种子即此形态；RPC 侧 activityDate=0 存量 4846）。

修复契约：非正值（含 0）视同 None → 调用点安全侧「当活跃处理」；
配套：已知常态形态（数值 0）不触发 parse failed warning（防千级日志噪音）。
"""

from datetime import datetime, timezone

from app.api.endpoints.torrents_async import _coerce_activity_ts


class TestCoerceActivityTsZeroContract:
    """非正值→None（安全侧当活跃）的核心契约。"""

    def test_zero_int_returns_none(self):
        assert _coerce_activity_ts(0) is None

    def test_zero_float_returns_none(self):
        assert _coerce_activity_ts(0.0) is None

    def test_negative_returns_none(self):
        assert _coerce_activity_ts(-1) is None
        assert _coerce_activity_ts(-86400.5) is None

    def test_zero_string_returns_none(self):
        assert _coerce_activity_ts("0") is None

    def test_none_returns_none(self):
        assert _coerce_activity_ts(None) is None

    def test_epoch_zero_datetime_returns_none(self):
        assert _coerce_activity_ts(datetime(1970, 1, 1, tzinfo=timezone.utc)) is None

    def test_positive_epoch_preserved(self):
        assert _coerce_activity_ts(1764232681) == 1764232681.0
        assert _coerce_activity_ts(1764232681.5) == 1764232681.5

    def test_positive_string_preserved(self):
        assert _coerce_activity_ts("1764232681") == 1764232681.0

    def test_garbage_string_returns_none(self):
        assert _coerce_activity_ts("not-a-number") is None

    def test_unsupported_type_returns_none(self):
        assert _coerce_activity_ts(object()) is None

    def test_naive_datetime_treated_utc(self):
        dt = datetime(2026, 11, 27, 15, 18, 0)
        assert _coerce_activity_ts(dt) == datetime(2026, 11, 27, 15, 18, tzinfo=timezone.utc).timestamp()


class TestWindowFilterSemantics:
    """窗口过滤行为级（tr_add_torrents_async / tr_add_torrents_info_only_async
    两处内联过滤的同构复现；修复后 activityDate=0 必须被保留）。"""

    @staticmethod
    def _filter(base, now_ts, window_seconds):
        """与 torrents_async 两处过滤点同构的判定（唯一差异为日志分支，不影响集合语义）。"""
        threshold = now_ts - window_seconds
        kept = []
        for activity_ts in base:
            if activity_ts is None:
                kept.append(activity_ts)  # 解析失败/非正值 → 安全侧当活跃
            elif activity_ts >= threshold:
                kept.append(activity_ts)
        return kept

    def test_zero_activity_new_torrent_kept(self):
        now_ts = datetime.now().timestamp()
        window = 43200
        # [0=新增未启动(修复后保留), 1分钟前活跃, 13h前静种(设计内过滤)]
        kept = self._filter([None, now_ts - 60, now_ts - 13 * 3600], now_ts, window)
        assert None in kept  # activityDate=0 → None → 保留（修复点）
        assert now_ts - 60 in kept
        assert now_ts - 13 * 3600 not in kept


def test_zero_activity_form_silences_warning_at_both_call_sites():
    """源码守卫：两处过滤点对数值非正形态（已知常态）静默，仅真解析失败打 warning。

    仿 test_sync_row_contract_guard 源码契约模式：活动窗口过滤轮每 15 分钟
    全量扫描 base，若 activityDate=0 千级存量逐条打 warning 会产生持续日志噪音。
    """
    import app.api.endpoints.torrents_async as mod

    for func in (mod.tr_add_torrents_async, mod.tr_add_torrents_info_only_async):
        import inspect

        source = inspect.getsource(func)
        # 安全侧当活跃 + 数值非正形态静默分支必须同时存在
        assert "treating as active" in source
        assert "isinstance(activity_date, (int, float))" in source
        assert "activity_date <= 0" in source
