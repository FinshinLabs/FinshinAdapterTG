"""Telegram 适配器入口

- 交出配置来源、装配、预热与凭证声明
"""

from finshin_sdk.contracts import (
    AdapterParts,
    BaseAdapter,
    ProbeSpec,
    SourceDeclaration,
)
from finshin_sdk.domain.ids import PlatformCode

from ._config import PROXY_ITEM, PROXY_MODE_ITEM, SECTIONS
from ._credential import CREDENTIAL
from ._plan import build_connection_plan
from ._probe import preload_engine


def _assemble(token: str, proxy: str | None, platform: PlatformCode) -> BaseAdapter:
    """造出 Telegram 的运行时"""
    # 起主窗不等引擎库，适配器到函数体内才入场
    from ._adapter import TelegramAdapter

    return TelegramAdapter(token=token, proxy=proxy, platform=platform)


def parts() -> AdapterParts:
    """交出本适配器入口模块的四件"""
    return AdapterParts(
        source=SourceDeclaration(
            title="Telegram",
            sections=SECTIONS,
            probes=(
                ProbeSpec(
                    run=build_connection_plan,
                    covers=(PROXY_MODE_ITEM, PROXY_ITEM),
                ),
            ),
        ),
        assemble=_assemble,
        engine_preload=preload_engine,
        credential=CREDENTIAL,
    )
