"""TG 迁移计划用例

- 代理段旧键改名，说明子表不碰
- 新键已在时保留新键并删旧键
- 别的来源与段不动
"""

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

_REPO = Path(__file__).resolve().parents[1]
_HOST = _REPO.parents[2]
for _path in (_REPO / "src", _HOST / "src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from finshin_adapter_tg import migration
from finshin_sdk.migration import (
    ConfigChange,
    MigrationInstance,
    load_version_modules,
)
from system import apply_plan
from system._migration_runner._runner import _Instance

(_VERSION,) = load_version_modules(migration, migration.VERSIONS)
_PLAN = _VERSION.MIGRATIONS


def _instance(document: dict[str, Any]) -> MigrationInstance:
    """把配置表挂到临时根下"""
    return cast(
        MigrationInstance,
        _Instance(root=Path(tempfile.gettempdir()), document=document),
    )


def _apply(document: dict[str, Any]) -> tuple[bool, list[str]]:
    """跑整份计划并收集报告行"""
    lines: list[str] = []
    changed = apply_plan(_instance(document), _PLAN, lines.append)
    return changed, lines


class TestProxyKeys(unittest.TestCase):
    """代理键改名"""

    def test_renames_keys_and_keeps_notes(self) -> None:
        """旧键在值表里换成新键，说明子表整块保留"""
        document: dict[str, Any] = {
            "source": [
                {
                    "id": "adapter.tg",
                    "proxy": {
                        "proxy_mode": "auto",
                        "proxy": "socks5://127.0.0.1:1080",
                        "notes": {
                            "proxy_mode": "模式说明",
                            "proxy": "地址说明",
                        },
                    },
                }
            ]
        }

        changed, lines = _apply(document)

        self.assertTrue(changed)
        proxy = document["source"][0]["proxy"]
        self.assertEqual(proxy["mode"], "auto")
        self.assertEqual(proxy["url"], "socks5://127.0.0.1:1080")
        self.assertEqual(proxy["notes"]["proxy_mode"], "模式说明")
        self.assertEqual(proxy["notes"]["proxy"], "地址说明")
        self.assertNotIn("proxy_mode", proxy)
        self.assertNotIn("proxy", proxy)
        self.assertTrue(any("->" in line for line in lines))

    def test_new_values_win(self) -> None:
        """新键已在时保留新键，旧键照样删掉"""
        document: dict[str, Any] = {
            "source": [
                {
                    "id": "adapter.tg",
                    "proxy": {
                        "proxy_mode": "auto",
                        "mode": "manual",
                        "proxy": "socks5://old",
                        "url": "socks5://new",
                        "notes": {"proxy": "旧说明", "url": "新说明"},
                    },
                }
            ]
        }

        changed, lines = _apply(document)

        self.assertTrue(changed)
        proxy = document["source"][0]["proxy"]
        self.assertEqual(proxy["mode"], "manual")
        self.assertEqual(proxy["url"], "socks5://new")
        self.assertEqual(proxy["notes"]["url"], "新说明")
        self.assertNotIn("proxy_mode", proxy)
        self.assertNotIn("proxy", proxy)
        self.assertTrue(any("旧键已删" in line for line in lines))

    def test_notes_only_key_does_nothing(self) -> None:
        """值表没有旧键而说明子表有时不动"""
        document: dict[str, Any] = {
            "source": [
                {
                    "id": "adapter.tg",
                    "proxy": {"mode": "auto", "notes": {"proxy": "说明"}},
                }
            ]
        }

        self.assertEqual(_apply(document), (False, []))
        self.assertEqual(document["source"][0]["proxy"]["notes"], {"proxy": "说明"})

    def test_other_sources_and_sections_untouched(self) -> None:
        """别的来源与同来源别的段原样不动"""
        document: dict[str, Any] = {
            "source": [
                {
                    "id": "adapter.tg",
                    "proxy": {"proxy": "socks5://old", "mode": "auto"},
                    "bot": {"proxy": "keep"},
                },
                {"id": "plugin.ai", "api": {"proxy": "keep"}},
            ]
        }

        changed, _ = _apply(document)

        self.assertTrue(changed)
        sources = {block["id"]: block for block in document["source"]}
        self.assertEqual(sources["adapter.tg"]["bot"]["proxy"], "keep")
        self.assertEqual(sources["plugin.ai"]["api"]["proxy"], "keep")
        self.assertEqual(sources["adapter.tg"]["proxy"]["url"], "socks5://old")

    def test_without_old_keys_does_nothing(self) -> None:
        """没有旧键即整份不动"""
        document: dict[str, Any] = {
            "source": [
                {"id": "adapter.tg", "proxy": {"mode": "auto", "url": "socks5://x"}}
            ]
        }
        expected = {
            "source": [
                {"id": "adapter.tg", "proxy": {"mode": "auto", "url": "socks5://x"}}
            ]
        }

        self.assertEqual(_apply(document), (False, []))
        self.assertEqual(document, expected)


class TestShape(unittest.TestCase):
    """计划条数与条目类型"""

    def test_plan_has_two_config_changes(self) -> None:
        """计划共两条，均为配置变更声明"""
        self.assertEqual(len(_PLAN), 2)
        for change in _PLAN:
            self.assertIsInstance(change, ConfigChange)


if __name__ == "__main__":
    unittest.main()
