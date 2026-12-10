"""媒标存储

- 按会话、消息 id 与位置记下每张媒体的平台句柄
- 同一位置再记一次覆盖句柄，句柄变了即弃旧缓存路径
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from finshin_sdk.domain.ids import ContainerCode, MessageId

# 媒标库文件名与建表、存取语句
_DB_NAME = "media_marks.db"

_TABLE = """\
CREATE TABLE IF NOT EXISTS media_mark (
    container TEXT NOT NULL,
    message_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    mark TEXT NOT NULL DEFAULT '',
    local_path TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (container, message_id, position)
)
"""

_RECORD = """\
INSERT INTO media_mark (container, message_id, position, mark, local_path)
VALUES (?, ?, ?, ?, '')
ON CONFLICT (container, message_id, position) DO UPDATE SET
    local_path = CASE
        WHEN media_mark.mark = excluded.mark THEN media_mark.local_path
        ELSE ''
    END,
    mark = excluded.mark
"""

_REMEMBER = """\
INSERT INTO media_mark (container, message_id, position, mark, local_path)
VALUES (?, ?, ?, '', ?)
ON CONFLICT (container, message_id, position) DO UPDATE SET
    local_path = excluded.local_path
"""

_LOOKUP = """\
SELECT position, mark, local_path FROM media_mark
WHERE container = ? AND message_id = ?
ORDER BY position
"""


@dataclass(frozen=True, slots=True)
class MediaMark:
    """一条媒标记录

    - mark 是平台句柄，local_path 是已取回的本地缓存
    """

    position: int
    mark: str
    local_path: str


class MediaMarkStore:
    """媒标存储

    - 库文件落在数据目录下，目录不存在先建
    - 每次调用单独开连接，用完即关
    """

    def __init__(self, directory: Path) -> None:
        self._path = directory / _DB_NAME
        self._ensure_table()

    def record(
        self,
        container: ContainerCode,
        message_id: MessageId,
        position: int,
        mark: str,
    ) -> None:
        """记下一张媒体的平台句柄

        - 同一位置再记一次覆盖句柄，句柄变了即清掉旧缓存路径
        """
        with self._session() as conn:
            conn.execute(_RECORD, (container, message_id, position, mark))

    def lookup(
        self, container: ContainerCode, message_id: MessageId
    ) -> tuple[MediaMark, ...]:
        """取这条消息各位置的记录，按位置排序"""
        with self._session() as conn:
            rows = conn.execute(_LOOKUP, (container, message_id)).fetchall()
        return tuple(
            MediaMark(position=row[0], mark=row[1], local_path=row[2]) for row in rows
        )

    def remember(
        self,
        container: ContainerCode,
        message_id: MessageId,
        position: int,
        local_path: str,
    ) -> None:
        """就地记下某位置的缓存路径"""
        with self._session() as conn:
            conn.execute(_REMEMBER, (container, message_id, position, local_path))

    def _ensure_table(self) -> None:
        """建好目录与表"""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._session() as conn:
            conn.execute(_TABLE)

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        """开一只连接，退出即提交并关闭"""
        conn = sqlite3.connect(self._path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
