"""Telegram 交互端口样例测试

- 覆盖容器段反推、分段阈值、发送分派、错误翻译与存在性探测
"""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram.exceptions import TelegramAPIError
from aiogram.methods import SendMessage

from finshin_adapter_tg._interaction import (
    TelegramInteractionPort,
    _split_chunks,
)
from finshin_adapter_tg._internal import media_fetch as media_fetch_mod
from finshin_adapter_tg._internal.fields import chat_id_of
from finshin_adapter_tg._internal.media_marks import MediaMarkStore
from finshin_sdk.domain import ContentKind
from finshin_sdk.domain.ids import (
    ContainerCode,
    MessageId,
    PlatformCode,
    UserId,
)
from finshin_sdk.dto import (
    MessageRefDTO,
    OutboundPayloadDTO,
    PrincipalDTO,
)
from finshin_sdk.exceptions import MessageVanishedError

_SEGMENT = 4000
_PLATFORM = PlatformCode("tg")


def _principal(container: str = "u456", user: str = "456") -> PrincipalDTO:
    return PrincipalDTO(
        platform=_PLATFORM,
        container=ContainerCode(container),
        user=UserId(user),
    )


def _ref(container: str = "u456", message_id: str = "7") -> MessageRefDTO:
    return MessageRefDTO(
        platform=_PLATFORM,
        container=ContainerCode(container),
        message_id=MessageId(message_id),
    )


def _api_error(message: str) -> TelegramAPIError:
    return TelegramAPIError(method=SendMessage(chat_id=1, text="x"), message=message)


class _FakeSent:
    def __init__(self, message_id: int) -> None:
        self.message_id = message_id


class _FakeBot:
    def __init__(
        self, error: Exception | None = None, only: set[str] | None = None
    ) -> None:
        self.error = error
        self.only = only
        self.calls: list[tuple[str, dict]] = []

    def _record(self, name: str, **kwargs: object) -> _FakeSent:
        self.calls.append((name, kwargs))
        if self.error is not None and (self.only is None or name in self.only):
            raise self.error
        return _FakeSent(999)

    async def send_message(self, **kwargs: object) -> _FakeSent:
        return self._record("send_message", **kwargs)

    async def send_photo(self, **kwargs: object) -> _FakeSent:
        return self._record("send_photo", **kwargs)

    async def send_video(self, **kwargs: object) -> _FakeSent:
        return self._record("send_video", **kwargs)

    async def send_animation(self, **kwargs: object) -> _FakeSent:
        return self._record("send_animation", **kwargs)

    async def send_voice(self, **kwargs: object) -> _FakeSent:
        return self._record("send_voice", **kwargs)

    async def send_audio(self, **kwargs: object) -> _FakeSent:
        return self._record("send_audio", **kwargs)

    async def send_document(self, **kwargs: object) -> _FakeSent:
        return self._record("send_document", **kwargs)

    async def edit_message_text(self, **kwargs: object) -> _FakeSent:
        return self._record("edit_message_text", **kwargs)


class TestContainerReverse(unittest.TestCase):
    """容器段反推"""

    def test_group_takes_negative(self) -> None:
        self.assertEqual(chat_id_of(ContainerCode("g100123")), -100123)

    def test_private_takes_user_id(self) -> None:
        self.assertEqual(chat_id_of(ContainerCode("u456")), 456)

    def test_empty_container_rejected(self) -> None:
        with self.assertRaises(ValueError):
            chat_id_of(ContainerCode(""))


class TestChunking(unittest.TestCase):
    """分段切片"""

    def test_boundaries(self) -> None:
        cases = {
            _SEGMENT: 1,
            _SEGMENT + 1: 2,
            _SEGMENT * 2: 2,
            _SEGMENT * 5: 5,
            _SEGMENT * 6: 6,
        }
        for length, expected in cases.items():
            with self.subTest(length=length):
                chunks = _split_chunks("x" * length)
                self.assertEqual(len(chunks), expected)
                self.assertEqual("".join(chunks), "x" * length)


class TestSendDispatch(unittest.IsolatedAsyncioTestCase):
    """发送分派"""

    async def asyncSetUp(self) -> None:
        self.bot = _FakeBot()
        self.port = TelegramInteractionPort(self.bot)  # type: ignore[arg-type]

    async def test_text_single_call(self) -> None:
        ref = await self.port.send_message(
            _principal(), OutboundPayloadDTO(kind=ContentKind.TEXT, text="你好")
        )
        name, kwargs = self.bot.calls[0]
        self.assertEqual(name, "send_message")
        self.assertEqual(kwargs["chat_id"], 456)
        self.assertEqual(kwargs["text"], "你好")
        self.assertIsNone(kwargs["reply_to_message_id"])
        assert ref is not None
        self.assertEqual(ref.message_id, "999")

    async def test_long_text_split_with_sleep(self) -> None:
        with patch("finshin_adapter_tg._interaction.asyncio.sleep", new=AsyncMock()):
            await self.port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.TEXT, text="x" * (_SEGMENT * 6)),
            )
        self.assertEqual(len(self.bot.calls), 6)

    async def test_threshold_chunks_do_not_sleep(self) -> None:
        with patch(
            "finshin_adapter_tg._interaction.asyncio.sleep",
            new_callable=AsyncMock,
        ) as sleep:
            await self.port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.TEXT, text="x" * (_SEGMENT * 5)),
            )
        sleep.assert_not_awaited()
        self.assertEqual(len(self.bot.calls), 5)

    async def test_reply_ref_passed(self) -> None:
        await self.port.send_message(
            _principal("g100123", "456"),
            OutboundPayloadDTO(kind=ContentKind.TEXT, text="群答"),
            reply_ref=_ref("g100123", "77"),
        )
        _, kwargs = self.bot.calls[0]
        self.assertEqual(kwargs["chat_id"], -100123)
        self.assertEqual(kwargs["reply_to_message_id"], 77)

    async def test_photo_uses_send_photo_and_caption(self) -> None:
        await self.port.send_message(
            _principal(),
            OutboundPayloadDTO(kind=ContentKind.PHOTO, local_path="a.png", text="图说"),
        )
        name, kwargs = self.bot.calls[0]
        self.assertEqual(name, "send_photo")
        self.assertEqual(kwargs["caption"], "图说")

    async def test_document_uses_send_document(self) -> None:
        await self.port.send_message(
            _principal(),
            OutboundPayloadDTO(
                kind=ContentKind.DOCUMENT,
                local_path="temp/u456.md",
                file_name="记录.md",
                text="附言",
            ),
        )
        name, kwargs = self.bot.calls[0]
        self.assertEqual(name, "send_document")
        self.assertEqual(kwargs["document"].filename, "记录.md")

    async def test_media_without_caption_passes_none(self) -> None:
        await self.port.send_message(
            _principal(), OutboundPayloadDTO(kind=ContentKind.PHOTO, local_path="a.png")
        )
        self.assertIsNone(self.bot.calls[0][1]["caption"])

    async def test_video_animation_audio_take_first_form(self) -> None:
        cases = (
            (ContentKind.VIDEO, "send_video", "video"),
            (ContentKind.ANIMATION, "send_animation", "animation"),
            (ContentKind.AUDIO, "send_voice", "voice"),
        )
        for kind, expected_name, arg in cases:
            with self.subTest(kind=kind):
                await self.port.send_message(
                    _principal(), OutboundPayloadDTO(kind=kind, local_path="a.bin")
                )
                name, kwargs = self.bot.calls[-1]
                self.assertEqual(name, expected_name)
                self.assertIn(arg, kwargs)

    async def test_voice_rejected_takes_audio(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: can't parse OGG entity"), only={"send_voice"}
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        await port.send_message(
            _principal(), OutboundPayloadDTO(kind=ContentKind.AUDIO, local_path="a.mp3")
        )
        self.assertEqual([name for name, _ in bot.calls], ["send_voice", "send_audio"])
        self.assertIn("voice", bot.calls[0][1])
        self.assertIn("audio", bot.calls[1][1])

    async def test_voice_and_audio_rejected_fall_back_to_document(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: file is too big"),
            only={"send_voice", "send_audio"},
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        await port.send_message(
            _principal(), OutboundPayloadDTO(kind=ContentKind.AUDIO, local_path="a.mp3")
        )
        self.assertEqual(
            [name for name, _ in bot.calls],
            ["send_voice", "send_audio", "send_document"],
        )
        self.assertIn("document", bot.calls[-1][1])

    async def test_audio_all_forms_rejected_raises(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: file is too big"),
            only={"send_voice", "send_audio", "send_document"},
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        with self.assertRaises(TelegramAPIError):
            await port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.AUDIO, local_path="a.mp3"),
            )
        self.assertEqual(
            [name for name, _ in bot.calls],
            ["send_voice", "send_audio", "send_document"],
        )

    async def test_animation_rejected_takes_video(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: wrong file type"), only={"send_animation"}
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        await port.send_message(
            _principal(),
            OutboundPayloadDTO(kind=ContentKind.ANIMATION, local_path="a.gif"),
        )
        self.assertEqual(
            [name for name, _ in bot.calls], ["send_animation", "send_video"]
        )
        self.assertIn("video", bot.calls[-1][1])

    async def test_animation_and_video_rejected_fall_back_to_document(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: wrong file type"),
            only={"send_animation", "send_video"},
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        await port.send_message(
            _principal(),
            OutboundPayloadDTO(kind=ContentKind.ANIMATION, local_path="a.gif"),
        )
        self.assertEqual(
            [name for name, _ in bot.calls],
            ["send_animation", "send_video", "send_document"],
        )
        self.assertIn("document", bot.calls[-1][1])

    async def test_oversized_photo_falls_back_to_document(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: file is too big"), only={"send_photo"})
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        await port.send_message(
            _principal(), OutboundPayloadDTO(kind=ContentKind.PHOTO, local_path="a.png")
        )
        self.assertEqual(
            [name for name, _ in bot.calls], ["send_photo", "send_document"]
        )
        self.assertIn("document", bot.calls[-1][1])

    async def test_document_failure_not_retried(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: file is too big"))
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        with self.assertRaises(TelegramAPIError):
            await port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.DOCUMENT, local_path="a.md"),
            )
        self.assertEqual(len(bot.calls), 1)

    async def test_vanished_reply_not_retried_as_document(self) -> None:
        bot = _FakeBot(
            _api_error("Bad Request: message to be replied not found"),
            only={"send_photo"},
        )
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        with self.assertRaises(MessageVanishedError):
            await port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.PHOTO, local_path="a.png"),
                reply_ref=_ref(message_id="77"),
            )
        self.assertEqual(len(bot.calls), 1)

    async def test_unknown_kind_rejected(self) -> None:
        with self.assertRaises(ValueError):
            await self.port.send_message(
                _principal(), OutboundPayloadDTO(kind=ContentKind.UNKNOWN)
            )


class TestErrorTranslation(unittest.IsolatedAsyncioTestCase):
    """发送错误翻译"""

    async def test_vanished_reply_becomes_domain_error(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: message to be replied not found"))
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        with self.assertRaises(MessageVanishedError):
            await port.send_message(
                _principal(),
                OutboundPayloadDTO(kind=ContentKind.TEXT, text="x"),
                reply_ref=_ref(message_id="77"),
            )

    async def test_other_error_rethrown_as_is(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: chat not found"))
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        with self.assertRaises(TelegramAPIError):
            await port.send_message(
                _principal(), OutboundPayloadDTO(kind=ContentKind.TEXT, text="x")
            )


class TestProbeExistence(unittest.IsolatedAsyncioTestCase):
    """存在性探测"""

    async def test_vanished_mark_reports_false(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: message to edit not found"))
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        self.assertFalse(await port.probe_existence(_ref()))

    async def test_other_error_reports_true(self) -> None:
        bot = _FakeBot(_api_error("Bad Request: message can't be edited"))
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        self.assertTrue(await port.probe_existence(_ref("g100123", "8")))

    async def test_edit_accepted_reports_true(self) -> None:
        bot = _FakeBot()
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        self.assertTrue(await port.probe_existence(_ref("g100123", "8")))
        _, kwargs = bot.calls[0]
        self.assertEqual(kwargs["chat_id"], -100123)
        self.assertEqual(kwargs["message_id"], 8)


class _FetchBot:
    """按句柄回字节的假 bot

    - get_file 交出句柄当下载路径，download_file 把对应字节写进目标
    - broken 里的句柄取文件时报错
    """

    def __init__(
        self, payloads: dict[str, bytes], broken: set[str] | None = None
    ) -> None:
        self.payloads = payloads
        self.broken = broken or set()
        self.get_file_calls: list[str] = []

    async def get_file(self, file_id: str) -> Any:
        self.get_file_calls.append(file_id)
        if file_id in self.broken:
            raise _api_error("Bad Request: invalid file_id")
        return SimpleNamespace(file_path=file_id)

    async def download_file(self, file_path: str, destination: Any) -> None:
        destination.write(self.payloads[file_path])


class TestFetchMedia(unittest.IsolatedAsyncioTestCase):
    """取图"""

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.dir = Path(holder.name)
        self.media_dir = self.dir / "media"
        self.store = MediaMarkStore(self.dir)
        note = patch.object(media_fetch_mod._logger, "debug")
        note.start()
        self.addCleanup(note.stop)

    def _port(self, bot: _FetchBot) -> TelegramInteractionPort:
        return TelegramInteractionPort(
            bot,
            media_dir=self.media_dir,
            mark_store=self.store,  # type: ignore[arg-type]
        )

    async def test_existing_path_skips_platform(self) -> None:
        """缓存文件还在就直接回它，不问平台"""
        file = self.dir / "cached.png"
        file.write_bytes(b"data")
        self.store.record("u456", "7", 0, "mark-a")
        self.store.remember("u456", "7", 0, str(file))
        bot = _FetchBot({})
        paths = await self._port(bot).fetch_media(_ref("u456", "7"))
        self.assertEqual(paths, (str(file),))
        self.assertEqual(bot.get_file_calls, [])

    async def test_missing_file_redownloads(self) -> None:
        """缓存文件没了按句柄重新下，缓存名取摘要前十六位且内容正确"""
        payload = b"image-bytes-123"
        self.store.record("u456", "7", 0, "mark-a")
        self.store.remember("u456", "7", 0, str(self.dir / "gone.png"))
        bot = _FetchBot({"mark-a": payload})
        paths = await self._port(bot).fetch_media(_ref("u456", "7"))
        self.assertEqual(bot.get_file_calls, ["mark-a"])
        path = Path(paths[0])
        self.assertTrue(path.exists())
        self.assertEqual(path.read_bytes(), payload)
        self.assertEqual(path.name, hashlib.sha256(payload).hexdigest()[:16])
        self.assertEqual(self.store.lookup("u456", "7")[0].local_path, paths[0])

    async def test_single_failure_returns_empty(self) -> None:
        """单张取不回在该位给空串，其余照常取"""
        payload = b"ok"
        self.store.record("u456", "7", 0, "bad")
        self.store.record("u456", "7", 1, "good")
        bot = _FetchBot({"good": payload}, broken={"bad"})
        paths = await self._port(bot).fetch_media(_ref("u456", "7"))
        self.assertEqual(len(paths), 2)
        self.assertEqual(paths[0], "")
        self.assertTrue(paths[1])
        self.assertTrue(Path(paths[1]).exists())

    async def test_empty_mark_returns_empty(self) -> None:
        """句柄为空时该位给空串，不问平台"""
        self.store.record("u456", "7", 0, "")
        bot = _FetchBot({})
        paths = await self._port(bot).fetch_media(_ref("u456", "7"))
        self.assertEqual(paths, ("",))
        self.assertEqual(bot.get_file_calls, [])

    async def test_no_marks_returns_empty_tuple(self) -> None:
        """整条消息没有媒标即回空元组"""
        bot = _FetchBot({})
        self.assertEqual(await self._port(bot).fetch_media(_ref("u456", "9")), ())

    async def test_none_media_dir_returns_empty_strings(self) -> None:
        """没有缓存目录时有媒标的位置全回空串"""
        self.store.record("u456", "7", 0, "mark-a")
        bot = _FetchBot({"mark-a": b"x"})
        port = TelegramInteractionPort(
            bot,
            media_dir=None,
            mark_store=self.store,  # type: ignore[arg-type]
        )
        paths = await port.fetch_media(_ref("u456", "7"))
        self.assertEqual(paths, ("",))
        self.assertEqual(bot.get_file_calls, [])

    async def test_no_mark_store_returns_empty(self) -> None:
        """没有取图侧即回空元组"""
        bot = _FetchBot({})
        port = TelegramInteractionPort(bot)  # type: ignore[arg-type]
        self.assertEqual(await port.fetch_media(_ref("u456", "7")), ())


if __name__ == "__main__":
    unittest.main()
