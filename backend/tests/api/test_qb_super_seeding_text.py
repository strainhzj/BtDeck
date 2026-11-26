# -*- coding: utf-8 -*-
"""_qb_super_seeding_text helper 单测（Fix-A 字段归一，2026-11-26）。

qB super_seeding bool → "0"/"1" 文本（VARCHAR 列契约）：PG(asyncpg) 严格
类型检查下 Python bool 写入 VARCHAR 列整批 DataError（生产 info sync 断供
4 天根因）。helper 定义于 app.api.endpoints.torrents_async，本文件钉死
两态归一口径不回退（对齐 torrent_crud_service 的 "0"/"1" 文本口径）。
"""

from types import SimpleNamespace

from app.api.endpoints.torrents_async import _qb_super_seeding_text


class TestQbSuperSeedingText:
    def test_true_returns_one(self):
        """真值形态（对象属性）：bool True → "1"。"""
        torrent = SimpleNamespace(super_seeding=True)
        assert _qb_super_seeding_text(torrent) == "1"

    def test_false_returns_zero(self):
        """假值形态（对象属性）：bool False → "0"。"""
        torrent = SimpleNamespace(super_seeding=False)
        assert _qb_super_seeding_text(torrent) == "0"

    def test_dict_true_returns_one(self):
        """字典形态（qB sync/maindata 转换对象）：{"super_seeding": True} → "1"。"""
        assert _qb_super_seeding_text({"super_seeding": True}) == "1"

    def test_dict_false_returns_zero(self):
        """字典形态：{"super_seeding": False} → "0"。"""
        assert _qb_super_seeding_text({"super_seeding": False}) == "0"

    def test_missing_attr_defaults_zero(self):
        """字段缺失（qB 版本差异/rid 增量载荷）：缺省按 False → "0"。"""
        assert _qb_super_seeding_text(SimpleNamespace()) == "0"
        assert _qb_super_seeding_text({}) == "0"

    def test_none_value_returns_zero(self):
        """None 值：按假值 → "0"。"""
        assert _qb_super_seeding_text(SimpleNamespace(super_seeding=None)) == "0"

    def test_result_is_str_not_bool(self):
        """返回值必须是 str（契约本体）：isinstance 断言钉死。"""
        result = _qb_super_seeding_text(SimpleNamespace(super_seeding=True))
        assert isinstance(result, str)
        assert result in ("0", "1")
