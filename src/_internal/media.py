"""媒体外发

- 按内容种类逐级换形态
- 照片远端标识按本地文件身份缓存
"""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile, Message

from finshin_sdk import BaseLogger
from finshin_sdk.domain import ContentKind
from finshin_sdk.dto import MessageRefDTO, OutboundPayloadDTO, PrincipalDTO

from .errors import guard_send
from .fields import build_ref, chat_id_of, file_id_of, reply_id_of

if TYPE_CHECKING:
    from aiogram import Bot

_logger = BaseLogger("Adapter")

# 记下条数上限，超出即淘汰最先记进来的那条
_MAX_ENTRIES = 64

# 一份本地文件的身份：路径、改动时刻与字节数
_FileKey = tuple[str, int, int]


class PhotoIdCache:
    """按本地文件身份记下远端标识

    - 每个适配器实例一份，重启即空表
    """

    def __init__(self) -> None:
        self._ids: dict[_FileKey, str] = {}

    def key_of(self, local_path: str) -> _FileKey | None:
        """按文件现状算出身份键

        - 重画即改时刻与字节数，旧标识自然失效
        - 文件取不到即没有键，这次外发不参与缓存
        """
        try:
            info = Path(local_path).stat()
        except OSError:
            return None
        return (local_path, info.st_mtime_ns, info.st_size)

    def take(self, key: _FileKey) -> str | None:
        """取文件已记下的标识"""
        return self._ids.get(key)

    def remember(self, key: _FileKey, file_id: str) -> None:
        """记下这份文件的标识"""
        if len(self._ids) >= _MAX_ENTRIES and key not in self._ids:
            self._ids.pop(next(iter(self._ids)))
        self._ids[key] = file_id

    def drop(self, key: _FileKey) -> None:
        """扔掉一条平台拒认的标识"""
        self._ids.pop(key, None)


@dataclass(frozen=True)
class _Step:
    """一级外发形态"""

    name: str
    arg: str
    photo: bool = False


_DOCUMENT_STEP = _Step("send_document", "document")

# 每种内容按序试的形态步表
_STEPS: dict[ContentKind, tuple[_Step, ...]] = {
    ContentKind.PHOTO: (_Step("send_photo", "photo", photo=True), _DOCUMENT_STEP),
    ContentKind.VIDEO: (_Step("send_video", "video"), _DOCUMENT_STEP),
    ContentKind.ANIMATION: (
        _Step("send_animation", "animation"),
        _Step("send_video", "video"),
        _DOCUMENT_STEP,
    ),
    ContentKind.AUDIO: (
        _Step("send_voice", "voice"),
        _Step("send_audio", "audio"),
        _DOCUMENT_STEP,
    ),
}


def _photo_id_of(sent: Message) -> str | None:
    """从发送回执取照片的远端标识

    - 回执没带照片即没有标识可记
    """
    return file_id_of(sent, ContentKind.PHOTO) or None


class MediaSender:
    """媒体外发

    - 一份已上传标识表配一只端口，跨平台实例之间不共用
    """

    def __init__(self, bot: "Bot", photo_ids: PhotoIdCache) -> None:
        self._bot = bot
        self._photo_ids = photo_ids

    async def send(
        self,
        principal: PrincipalDTO,
        content: OutboundPayloadDTO,
        *,
        reply_ref: MessageRefDTO | None,
    ) -> MessageRefDTO | None:
        """发送媒体

        - 同一份照片重复外发时按已记下的标识发，文件体只传一次
        - 形态被拒即按内容种类的下一级形态重试，末级按文件发
        - 文件名缺省取路径末段
        - 引用原消息已删属目标失效，不换形态重发
        """
        file = FSInputFile(content.local_path, filename=content.file_name or None)
        caption = content.text or None
        chat_id = chat_id_of(principal.container)
        reply_id = reply_id_of(reply_ref)
        photo_key = (
            self._photo_ids.key_of(content.local_path)
            if content.kind == ContentKind.PHOTO
            else None
        )
        steps = _STEPS.get(content.kind, (_DOCUMENT_STEP,))
        last = len(steps) - 1
        index = 0
        while True:
            try:
                sent = await guard_send(
                    self._attempt(
                        steps[index], file, caption, chat_id, reply_id, photo_key
                    ),
                    reply_ref,
                )
            except TelegramAPIError:
                if index == last:
                    raise
                index += 1
                continue
            return build_ref(sent, principal.container, principal.platform)

    async def _attempt(
        self,
        step: _Step,
        file: FSInputFile,
        caption: str | None,
        chat_id: int,
        reply_id: int | None,
        photo_key: _FileKey | None,
    ) -> Message:
        """按一级形态发一次"""
        if step.photo:
            return await self._photo(file, caption, chat_id, reply_id, photo_key)
        send = getattr(self._bot, step.name)
        return await send(
            chat_id=chat_id,
            caption=caption,
            reply_to_message_id=reply_id,
            **{step.arg: file},
        )

    async def _photo(
        self,
        file: FSInputFile,
        caption: str | None,
        chat_id: int,
        reply_id: int | None,
        photo_key: _FileKey | None,
    ) -> Message:
        """发送照片

        - 没记过标识即上传本体，从回执记下标识
        """
        stored = self._photo_ids.take(photo_key) if photo_key is not None else None
        body_sent = stored is None
        try:
            sent = await self._post(
                file if stored is None else stored, caption, chat_id, reply_id
            )
        except TelegramAPIError:
            if stored is None or photo_key is None:
                raise
            self._photo_ids.drop(photo_key)
            sent = await self._post(file, caption, chat_id, reply_id)
            body_sent = True
        if photo_key is None:
            return sent
        file_id = _photo_id_of(sent)
        if file_id is not None:
            self._photo_ids.remember(photo_key, file_id)
            _logger.debug(f"照片{'上传本体' if body_sent else '按标识重发'}：{file_id}")
        return sent

    async def _post(
        self,
        photo: FSInputFile | str,
        caption: str | None,
        chat_id: int,
        reply_id: int | None,
    ) -> Message:
        """提交一次照片请求"""
        return await self._bot.send_photo(
            chat_id=chat_id,
            photo=photo,
            caption=caption,
            reply_to_message_id=reply_id,
        )
