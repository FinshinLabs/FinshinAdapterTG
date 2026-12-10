"""Telegram 适配器

- 持有平台会话与事件分发器并托管启停
"""

from pathlib import Path
from typing import Any

from finshin_sdk.contracts import (
    BaseAdapter,
    InteractionPort,
    RouterBuilder,
    RouteSink,
)
from finshin_sdk.domain.ids import PlatformCode

from ._interaction import TelegramInteractionPort
from ._internal.media_marks import MediaMarkStore
from ._internal.session import SSLUnverifiedSession
from ._internal.session import is_link_failure as _is_link_failure
from ._normalize import NormalizeMiddleware


class TelegramAdapter(BaseAdapter):
    """Telegram 适配器

    - 交出事件分发器作路由挂载口、清单编译器与中间件挂载点
    """

    def __init__(
        self,
        token: str,
        *,
        proxy: str | None = None,
        platform: PlatformCode,
        media_dir: Path | None = None,
        data_dir: Path | None = None,
    ) -> None:
        # 起主窗不等引擎库，故重依赖到函数体内才入场
        from aiogram import Bot, Dispatcher

        self._platform = platform
        self._bot = Bot(token=token, session=SSLUnverifiedSession(proxy=proxy))
        self._dispatcher = Dispatcher()
        mark_store = MediaMarkStore(data_dir) if data_dir is not None else None
        self._interaction = TelegramInteractionPort(
            self._bot, media_dir=media_dir, mark_store=mark_store
        )
        self._normalizer = NormalizeMiddleware(
            self._interaction,
            self._bot,
            self._platform,
            mark_store=mark_store,
        )
        self._dispatcher.update.outer_middleware(self._normalizer)

    @property
    def platform(self) -> PlatformCode:
        """平台标识"""
        return self._platform

    @property
    def interaction(self) -> InteractionPort:
        """交互端口"""
        return self._interaction

    @property
    def route_sink(self) -> RouteSink:
        """插件路由的挂载口"""
        return self._dispatcher

    @property
    def router_builder(self) -> RouterBuilder:
        """把路由清单编译成平台路由"""
        from ._router_bridge import build_router

        return build_router

    def attach_middleware(self, middleware: Any) -> None:
        """挂到更新链"""
        self._dispatcher.update.outer_middleware(middleware)

    async def start(self) -> None:
        """启动事件接收"""
        await self._dispatcher.start_polling(self._bot)

    async def stop(self) -> None:
        """停止事件接收

        - 轮询停了再弃在途相册，放行链不带进下次启动
        """
        await self._dispatcher.stop_polling()
        self._normalizer.drop_albums()

    async def close(self) -> None:
        """释放会话连接"""
        await self._bot.session.close()

    def is_link_failure(self, exc: BaseException) -> bool:
        """判定异常属不属于链路故障"""
        return _is_link_failure(exc)
