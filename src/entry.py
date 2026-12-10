"""Telegram 适配器入口

- 交出配置来源、装配、预热与凭证声明
"""

from pathlib import Path

from finshin_sdk.contracts import (
    EFFECTIVE_PROXY_ITEM,
    AdapterParts,
    BaseAdapter,
    ConnectionPlanSpec,
    SourceConfig,
    SourceDeclaration,
)
from finshin_sdk.domain.ids import PlatformCode

from ._config import CREDENTIAL, PROXY_ITEM, PROXY_MODE_ITEM, SECTIONS, TOKEN_ITEM
from ._plan import build_connection_plan
from ._probe import preload_engine


def _assemble(
    view: SourceConfig, platform: PlatformCode, media_dir: Path | None
) -> BaseAdapter:
    """造出 Telegram 的运行时

    - 起主窗不等引擎库，适配器到函数体内才入场
    """
    from ._adapter import TelegramAdapter

    token = view.get(TOKEN_ITEM, str)
    proxy = view.get(EFFECTIVE_PROXY_ITEM, str) or None
    return TelegramAdapter(
        token=token,
        proxy=proxy,
        platform=platform,
        media_dir=media_dir,
        data_dir=view.data_dir,
    )


def parts() -> AdapterParts:
    """交出本适配器入口模块的四件"""
    return AdapterParts(
        source=SourceDeclaration(
            title="Telegram",
            sections=SECTIONS,
            plan_specs=(
                ConnectionPlanSpec(
                    run=build_connection_plan,
                    covers=(PROXY_MODE_ITEM, PROXY_ITEM),
                ),
            ),
        ),
        assemble=_assemble,
        engine_preload=preload_engine,
        credential=CREDENTIAL,
    )
