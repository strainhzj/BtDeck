# -*- coding: utf-8 -*-
"""_tr_datetime_naive_local helper 单测（TR aware datetime 契约修复，2026-11-26）。

transmission_rpc 7.x 的 added_date/done_date 属性返回 aware datetime，写
DateTime（timestamp without time zone）列在 asyncpg 下整行 DataError
（TR 系 ~98% 行隔离的根因）。helper 统一归一 naive 本地（与 _parse_qb_epoch
产物口径一致）；psycopg2 路径同时修正 aware UTC 字面入库偏 8h 的语义问题
（W2 决策 8 同源问题的遗留面收口）。
"""

from datetime import datetime, timedelta, timezone

from app.api.endpoints.torrents_async import _tr_datetime_naive_local


class TestTrDatetimeNaiveLocal:
    def test_none_returns_none(self):
        """done_date 未完成（doneDate=0 → None）：透传 None。"""
        assert _tr_datetime_naive_local(None) is None

    def test_aware_local_converted_to_naive_wall_clock(self):
        """aware +08:00 → naive 本地墙钟（按系统本地时区折算，动态口径兼容任意 TZ 的 CI）。"""
        tz = timezone(timedelta(hours=8))
        aware = datetime(2026, 11, 20, 12, 0, 0, tzinfo=tz)
        result = _tr_datetime_naive_local(aware)
        assert result.tzinfo is None
        # helper 语义 = aware 时刻折算到系统本地墙钟：UTC 时刻（12:00-8h）+ 本地 offset。
        # 不假设系统 TZ=+08:00（CI runner 为 UTC，写死时值必红——2026-11-26 起 11 连败根因）。
        local_offset = datetime.now().astimezone().utcoffset()
        assert result == datetime(2026, 11, 20, 12, 0, 0) - timedelta(hours=8) + local_offset

    def test_aware_utc_converted_to_local_wall_clock(self):
        """aware UTC → naive 本地墙钟（东八区 +8h，与 _parse_qb_epoch 口径一致）。"""
        aware_utc = datetime(2026, 11, 20, 4, 0, 0, tzinfo=timezone.utc)
        result = _tr_datetime_naive_local(aware_utc)
        assert result.tzinfo is None
        local_offset = datetime.now().astimezone().utcoffset()
        assert result == datetime(2026, 11, 20, 4, 0, 0) + local_offset

    def test_naive_input_idempotent(self):
        """naive 输入：astimezone() 视为本地时间，幂等返回同值。"""
        naive = datetime(2026, 11, 20, 12, 0, 0)
        assert _tr_datetime_naive_local(naive) == naive

    def test_result_is_always_naive(self):
        """契约本体：返回值必须无 tzinfo（asyncpg naive 列编码前提）。"""
        tz = timezone(timedelta(hours=-5))
        aware = datetime(2026, 11, 20, 23, 30, 0, tzinfo=tz)
        assert _tr_datetime_naive_local(aware).tzinfo is None

    def test_non_datetime_input_returns_none(self):
        """库升级行为漂移防御：非 datetime 输入（int epoch/str 等）返回 None，
        宁可列 NULL 也不让单行构造崩掉/再爆类型契约错。"""
        assert _tr_datetime_naive_local(1770000000) is None
        assert _tr_datetime_naive_local("2026-11-20") is None
        assert _tr_datetime_naive_local(0) is None
