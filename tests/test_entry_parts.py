"""入口交出四件的契约

- 装配只交运行时，运行时带清单编译器、中间件挂载点与路由落点
- 凭证声明带段名、token 一格与身份推导
"""

import sys
import tempfile
import unittest
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from finshin_adapter_tg import entry
from finshin_adapter_tg._config import SECTIONS
from finshin_sdk.contracts import (
    EFFECTIVE_PROXY_ITEM,
    AdapterParts,
    BaseAdapter,
    PlanContext,
    SourceConfig,
)
from finshin_sdk.domain.config import ConfigRef
from finshin_sdk.domain.ids import PlatformCode, SourceCode

_PLATFORM = PlatformCode("tg")
_SOURCE = SourceCode("adapter.tg")
_TOKEN = "123456:AA-test-token"


def _view(
    token: str = _TOKEN, proxy: str = "", data_dir: Path | None = None
) -> SourceConfig:
    """按凭证段与生效代理项交值的假视图"""

    def get(item: ConfigRef, _expected: type) -> str:
        if item.section == "credential":
            return token
        if item == EFFECTIVE_PROXY_ITEM:
            return proxy
        raise AssertionError(f"没料到的配置项 {item.dotted}")

    return cast(SourceConfig, SimpleNamespace(get=get, data_dir=data_dir))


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
        probe = parts.source.plan_specs[0]
        self.assertIsNotNone(probe)
        self.assertEqual(
            probe.covers,
            (
                ConfigRef("proxy", "mode"),
                ConfigRef("proxy", "url"),
            ),
        )
        plan = probe.run(
            PlanContext(
                data={
                    "proxy": {
                        "mode": "auto",
                        "url": "http://127.0.0.1:7897",
                    }
                },
                source=_SOURCE,
                credential="123456:AA-test-token",
                system_proxy="http://127.0.0.1:7890",
            )
        )
        self.assertEqual([row.row_id for row in plan.rows], ["cfg", "sys", "direct"])

    def test_parts_hands_over_runtime_only(self) -> None:
        """装配结果带挂载口与编译器"""
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        parts = entry.parts()
        self.assertIsInstance(parts, AdapterParts)
        runtime = parts.assemble(_view(data_dir=Path(holder.name)), _PLATFORM, None)
        self.assertIsInstance(runtime, BaseAdapter)
        self.assertTrue(callable(runtime.router_builder))
        self.assertTrue(callable(runtime.attach_middleware))
        self.assertTrue(hasattr(runtime, "route_sink"))

    def test_parts_hands_over_credential(self) -> None:
        """凭证声明带段名、token 一格与身份推导"""
        credential = entry.parts().credential
        self.assertEqual(credential.section, "credential")
        self.assertEqual(len(credential.fields), 1)
        field = credential.fields[0]
        self.assertEqual(field.key, "token")
        self.assertEqual(field.label, "Bot Token")
        self.assertEqual(
            credential.instance_code({"token": _TOKEN}, _PLATFORM), "tg.123456"
        )
        self.assertEqual(
            credential.instance_code({"token": "not-a-token"}, _PLATFORM), ""
        )


if __name__ == "__main__":
    unittest.main()
