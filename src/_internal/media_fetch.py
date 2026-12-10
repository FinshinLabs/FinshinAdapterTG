"""媒体取回

- 按媒标记下的句柄取字节，写进媒体缓存
- 单张取不回只记日志，在该位给空串
"""

import sqlite3
from pathlib import Path
from tempfile import SpooledTemporaryFile
from typing import TYPE_CHECKING, BinaryIO, cast

from aiogram.exceptions import TelegramAPIError

from finshin_sdk import BaseLogger, write_media_cache
from finshin_sdk.dto import MessageRefDTO

from .media_marks import MediaMark, MediaMarkStore

if TYPE_CHECKING:
    from aiogram import Bot

_logger = BaseLogger("Adapter")

# 读盘分段，字节
_CHUNK_SIZE = 65536


class MediaFetcher:
    """按媒标取图

    - 已有缓存文件直接用，没有才问平台要
    - 单张失败在该位给空串，不抛错
    """

    def __init__(
        self, bot: "Bot", media_dir: Path | None, mark_store: MediaMarkStore
    ) -> None:
        self._bot = bot
        self._media_dir = media_dir
        self._mark_store = mark_store

    async def fetch(self, ref: MessageRefDTO) -> tuple[str, ...]:
        """取这条消息各位置的本地缓存路径

        - 顺序同媒标记账的位置
        - 没有媒标即空元组，没有缓存目录时每位给空串
        """
        rows = self._mark_store.lookup(ref.container, ref.message_id)
        if not rows:
            return ()
        media_dir = self._media_dir
        if media_dir is None:
            return tuple("" for _ in rows)
        return tuple([await self._fetch_one(ref, row, media_dir) for row in rows])

    async def _fetch_one(
        self, ref: MessageRefDTO, row: MediaMark, media_dir: Path
    ) -> str:
        """取一张

        - 缓存文件还在就用它，否则按句柄重新下载
        """
        if row.local_path and Path(row.local_path).exists():
            return row.local_path
        if not row.mark:
            _logger.debug(f"媒标为空，跳过 {ref.dotted}#{row.position}")
            return ""
        try:
            path = await self._download(row.mark, media_dir)
        except (TelegramAPIError, OSError) as exc:
            _logger.debug(f"取图失败 {ref.dotted}#{row.position}：{exc}")
            return ""
        if not path:
            _logger.debug(f"取图失败 {ref.dotted}#{row.position}：无下载路径")
            return ""
        try:
            self._mark_store.remember(ref.container, ref.message_id, row.position, path)
        except sqlite3.Error as exc:
            _logger.debug(f"缓存路径记不回 {ref.dotted}#{row.position}：{exc}")
        return path

    async def _download(self, mark: str, media_dir: Path) -> str:
        """按句柄下载字节并写缓存，回缓存路径"""
        remote = await self._bot.get_file(mark)
        file_path = remote.file_path
        if file_path is None:
            return ""
        with SpooledTemporaryFile() as spool:
            await self._bot.download_file(file_path, destination=cast(BinaryIO, spool))
            spool.seek(0)
            chunks = iter(lambda: spool.read(_CHUNK_SIZE), b"")
            name = write_media_cache(media_dir, chunks)
        return str(media_dir / name)
