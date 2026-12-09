"""照片远端标识缓存

- 按本地文件身份记下远端标识，同一份文件重发时按标识发
"""

from pathlib import Path

# 记下条数上限，超出即淘汰最先记进来的那条
_MAX_ENTRIES = 64

# 一份本地文件的身份：路径、改动时刻与字节数
_FileKey = tuple[str, int, int]


class PhotoIdCache:
    """按本地文件身份记下远端标识

    - 进程级一份，重启即空表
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
