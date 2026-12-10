"""入站事件归一化中间件

- 归一成功即把处理上下文交给下游处理函数
- 相册条先攒进缓冲，整组到点只走一次事件链
"""

from collections.abc import Sequence
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.types import Message, TelegramObject, Update

from finshin_sdk import BaseLogger
from finshin_sdk.contracts import (
    HandlerContext,
    InteractionPort,
)
from finshin_sdk.domain import ContentKind
from finshin_sdk.domain.ids import MessageId, PlatformCode, UserId
from finshin_sdk.dto import InboundEventDTO

from ._event import BotIdentity, normalize_album, normalize_update
from ._internal.album import AlbumBatch, AlbumCollector, UpdateHandler
from ._internal.fields import file_id_of, kind_of
from ._internal.media_marks import MediaMarkStore

_logger = BaseLogger("Adapter")


class NormalizeMiddleware(BaseMiddleware):
    """归一化中间件"""

    def __init__(
        self,
        interaction: InteractionPort,
        bot: Bot,
        platform: PlatformCode,
        *,
        mark_store: MediaMarkStore | None = None,
    ) -> None:
        super().__init__()
        self._interaction = interaction
        self._bot = bot
        self._platform = platform
        self._mark_store = mark_store
        self._albums = AlbumCollector(self._flush_album)

    def drop_albums(self) -> None:
        """丢弃在途相册

        - 停服收尾调用，在途分组不带进下次启动
        """
        self._albums.drop()

    async def __call__(
        self,
        handler: UpdateHandler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """归一并放行"""
        if isinstance(event, Update) and event.message is not None:
            message = event.message
            try:
                bot = await self._bot_identity()
                if message.media_group_id is None:
                    inbound = normalize_update(event, self._platform, bot=bot)
                    if inbound is not None:
                        self._record_marks([message], inbound)
                else:
                    await self._albums.collect(message, handler, event, data)
                    return None
            except Exception as e:
                # 单条畸形更新只记日志，不能中断事件流
                _logger.error("事件归一失败", e)
                inbound = None
            if inbound is not None:
                data["ctx"] = HandlerContext(
                    event=inbound,
                    interaction=self._interaction,
                )

        return await handler(event, data)

    async def _bot_identity(self) -> BotIdentity:
        """取本机器人标识作点名与引用归属的基准"""
        me = await self._bot.me()
        return BotIdentity(user_id=UserId(str(me.id)), username=me.username or "")

    async def _flush_album(self, batch: AlbumBatch) -> None:
        """相册事件归一与放行"""
        inbound = normalize_album(
            batch.items, self._platform, bot=await self._bot_identity()
        )
        if inbound is not None:
            self._record_marks(batch.items, inbound)
            batch.data["ctx"] = HandlerContext(
                event=inbound,
                interaction=self._interaction,
            )
        await batch.handler(batch.event, batch.data)

    def _record_marks(
        self, messages: Sequence[Message], inbound: InboundEventDTO
    ) -> None:
        """把本条与被引的句柄记进媒标库

        - 位置按事件顺序，被引那条固定在第 0 位
        - 记库失败只记日志，不中断事件流
        """
        store = self._mark_store
        if store is None:
            return
        try:
            container = inbound.ref.container
            ordered = sorted(messages, key=lambda item: item.message_id)
            for position, (item, entry) in enumerate(
                zip(ordered, inbound.content.media, strict=False)
            ):
                store.record(
                    container,
                    inbound.ref.message_id,
                    position,
                    file_id_of(item, entry.kind),
                )
            reply = ordered[0].reply_to_message
            if reply is not None:
                reply_kind = kind_of(reply.content_type)
                if reply_kind != ContentKind.TEXT:
                    store.record(
                        container,
                        MessageId(str(reply.message_id)),
                        0,
                        file_id_of(reply, reply_kind),
                    )
        except Exception as e:
            _logger.error("媒标记账失败", e)
