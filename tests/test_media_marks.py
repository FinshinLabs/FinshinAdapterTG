"""媒标存储用例测试

- 覆盖记、查、覆盖与重开仍在
- 覆盖句柄变了清缓存路径、句柄没变保留缓存路径
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from finshin_adapter_tg._internal.media_marks import MediaMarkStore


class TestMediaMarkStore(unittest.TestCase):
    """媒标存储"""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.dir = Path(holder.name)

    def test_record_then_lookup(self) -> None:
        store = MediaMarkStore(self.dir)
        store.record("u456", "7", 0, "mark-a")
        rows = store.lookup("u456", "7")
        self.assertEqual(
            [(r.position, r.mark, r.local_path) for r in rows],
            [(0, "mark-a", "")],
        )

    def test_lookup_orders_by_position(self) -> None:
        store = MediaMarkStore(self.dir)
        store.record("u456", "7", 2, "c")
        store.record("u456", "7", 0, "a")
        store.record("u456", "7", 1, "b")
        self.assertEqual([r.position for r in store.lookup("u456", "7")], [0, 1, 2])

    def test_same_mark_keeps_local_path(self) -> None:
        store = MediaMarkStore(self.dir)
        store.record("u456", "7", 0, "mark-a")
        store.remember("u456", "7", 0, "/x/y")
        store.record("u456", "7", 0, "mark-a")
        self.assertEqual(store.lookup("u456", "7")[0].local_path, "/x/y")

    def test_changed_mark_clears_local_path(self) -> None:
        store = MediaMarkStore(self.dir)
        store.record("u456", "7", 0, "mark-a")
        store.remember("u456", "7", 0, "/x/y")
        store.record("u456", "7", 0, "mark-b")
        row = store.lookup("u456", "7")[0]
        self.assertEqual((row.mark, row.local_path), ("mark-b", ""))

    def test_missing_message_empty(self) -> None:
        store = MediaMarkStore(self.dir)
        self.assertEqual(store.lookup("u456", "9"), ())

    def test_persists_after_reopen(self) -> None:
        MediaMarkStore(self.dir).record("u456", "7", 0, "mark-a")
        rows = MediaMarkStore(self.dir).lookup("u456", "7")
        self.assertEqual(rows[0].mark, "mark-a")

    def test_creates_missing_directory(self) -> None:
        nested = self.dir / "a" / "b"
        MediaMarkStore(nested).record("u456", "7", 0, "mark-a")
        self.assertTrue((nested / "media_marks.db").exists())


if __name__ == "__main__":
    unittest.main()
