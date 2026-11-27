"""入口交出四件的契约

- 装配只交运行时，运行时带清单编译器、中间件挂载点与路由落点
- 凭证声明带输入框名与身份推导
"""

import sys
import unittest
from dataclasses import fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from finshin_adapter_tg import entry  # noqa: E402
from finshin_adapter_tg._config import SECTIONS  # noqa: E402
from finshin_sdk.contracts import (  # noqa: E402
    AdapterParts,
    BaseAdapter,
    ProbeContext,
)
from finshin_sdk.domain.config import ConfigRef  # noqa: E402
from finshin_sdk.domain.ids import PlatformCode, SourceCode  # noqa: E402

_PLATFORM = PlatformCode("tg")
_SOURCE = SourceCode("adapter.tg")


class TestEntryParts(unittest.TestCase):
    """入口模块的装配契约"""

    def test_parts_hands_over_source(self) -> None:
        """来源声明带标题、配置段与可调用探针"""
        parts = entry.parts()
        self.assertEqual(
            tuple(field.name for field in fields(parts)),
            ("source", "assemble", "engine_preload", "credential"),
        )
        self.assertEqual(parts.source.title, "Telegram")
        self.assertEqual(parts.source.sections, SECTIONS)
        for name in ("title", "sections", "plan_for"):
            self.assertFalse(hasattr(parts, name))
        probe = parts.source.probes[0]
        self.assertIsNotNone(probe)
        self.assertEqual(
            probe.covers,
            (
                ConfigRef("proxy", "mode"),
                ConfigRef("proxy", "url"),
            ),
        )
        plan = probe.run(
            ProbeContext(
                data={
                    "proxy": {
                        "mode": "auto",
                        "url": "http://127.0.0.1:7897",
                    }
                },
                identity=_SOURCE,
                credential="123456:AA-test-token",
                system_proxy="http://127.0.0.1:7890",
            )
        )
        self.assertEqual([row.row_id for row in plan.rows], ["cfg", "sys", "direct"])

    def test_parts_hands_over_runtime_only(self) -> None:
        """装配结果带挂载口与编译器"""
        parts = entry.parts()
        self.assertIsInstance(parts, AdapterParts)
        runtime = parts.assemble("123456:AA-test-token", None, _PLATFORM)
        self.assertIsInstance(runtime, BaseAdapter)
        self.assertTrue(callable(runtime.router_builder))
        self.assertTrue(callable(runtime.attach_middleware))
        self.assertTrue(hasattr(runtime, "route_sink"))

    def test_parts_hands_over_credential(self) -> None:
        """凭证声明带输入框名与身份推导"""
        credential = entry.parts().credential
        self.assertEqual(credential.label, "Bot Token")
        self.assertEqual(credential.item.section, "credential")
        self.assertEqual(credential.item.key, "token")
        self.assertEqual(
            credential.identity("123456:AA-test-token", _PLATFORM), "tg.123456"
        )
        self.assertEqual(credential.identity("not-a-token", _PLATFORM), "")


if __name__ == "__main__":
    unittest.main()
