"""相册缓冲

- 同组同人的多条更新并成一条放行，其余等下一次派发
- 放行沿末条更新的事件链走，整组只点一次下游
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, NewType

from aiogram.types import Message, TelegramObject

from finshin_sdk import BaseLogger
from finshin_sdk.domain.ids import ChatId, UserId

from .fields import sender_id

_logger = BaseLogger("Adapter")

# 分发器交下的事件链入口
UpdateHandler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]

MediaGroupId = NewType("MediaGroupId", str)

_AlbumKey = tuple[ChatId, MediaGroupId, UserId]


def _key_of(raw: Message) -> _AlbumKey:
    """按会话、组标识与发言人取缓冲键"""
    return (
        ChatId(str(raw.chat.id)),
        MediaGroupId(str(raw.media_group_id)),
        sender_id(raw),
    )


@dataclass(slots=True)
class AlbumBatch:
    """一组攒齐的相册更新

    - 条目逐条并入，处理函数、事件与附带数据取末条
    """

    items: list[Message]
    handler: UpdateHandler
    event: TelegramObject
    data: dict[str, Any]


class AlbumCollector:
    """相册收集器

    - 只接带组标识的更新，其余由调用方照常放行
    """

    def __init__(
        self,
        on_flush: Callable[[AlbumBatch], Awaitable[None]],
    ) -> None:
        self._on_flush = on_flush
        self._pending: dict[_AlbumKey, AlbumBatch] = {}

    async def collect(
        self,
        raw: Message,
        handler: UpdateHandler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> None:
        """收一条相册更新

        - 每条都挂收口，收口时整组放行
        """
        key = _key_of(raw)
        pending = self._pending.get(key)
        if pending is None:
            pending = AlbumBatch(items=[raw], handler=handler, event=event, data=data)
            self._pending[key] = pending
        else:
            pending.items.append(raw)
            pending.handler = handler
            pending.event = event
            pending.data = data

        self._schedule(key)

    def drop(self) -> None:
        """丢弃在途分组"""
        self._pending.clear()

    def _schedule(self, key: _AlbumKey) -> None:
        """挂一次派发后的收口"""
        asyncio.get_running_loop().call_soon(
            lambda: asyncio.ensure_future(self._flush(key))
        )

    async def _flush(self, key: _AlbumKey) -> None:
        """放行整组"""
        batch = self._pending.pop(key, None)
        if batch is None:
            return
        try:
            await self._on_flush(batch)
        except Exception as e:  # 放行链上的异常已脱离分发器，此处兜住不外溢
            _logger.error("相册放行失败", e)
