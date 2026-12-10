"""事件归一样例测试

- 覆盖作用域、内容种类、命令解析、点名与引用归属、中间件放行
- 覆盖相册并组的锚点选取、逐张留档与整组一次性放行
"""

import asyncio
import sys
import tempfile
import unittest
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram import Bot
from aiogram.types import (
    Animation,
    Audio,
    Chat,
    Dice,
    Document,
    LivePhoto,
    Message,
    MessageEntity,
    PhotoSize,
    Update,
    User,
    Video,
    Voice,
)

from finshin_adapter_tg import _normalize as normalize_mod
from finshin_adapter_tg._event import (
    BotIdentity,
    _entry_of,
    normalize_album,
    normalize_update,
)
from finshin_adapter_tg._internal.album import AlbumCollector
from finshin_adapter_tg._internal.media_marks import MediaMarkStore
from finshin_adapter_tg._normalize import NormalizeMiddleware
from finshin_sdk.contracts import InteractionPort
from finshin_sdk.domain import ChatScope, ContentKind
from finshin_sdk.domain.ids import PlatformCode, UserId
from finshin_sdk.dto import MediaEntryDTO

_PLATFORM = PlatformCode("tg")

_GROUP = Chat(id=-100123, type="supergroup", title="测试群")
_PRIVATE = Chat(id=456, type="private")
_USER = User(id=456, is_bot=False, first_name="三", last_name="张")
_BOT = User(id=777, is_bot=True, first_name="机器人", username="MyBot")
_SELF_BOT = BotIdentity(user_id=UserId("777"), username="MyBot")
_NO_BOT = BotIdentity()


async def _dispatch_pass() -> None:
    """走完一轮派发

    - 已排队的其余条目任务先跑完，收口回调排在它们之后，整组才并成一条
    - 再多让两轮，收口起的协程跑到放行结束
    """
    for _ in range(3):
        await asyncio.sleep(0)


class _FakeBot:
    """只回答自身身份的假 bot

    - 归一化中间件只取 me()
    - 不继承 aiogram 的 Bot：那样会带出真会话，误触的外发悄悄联网，故在注入处 cast
    """

    async def me(self) -> User:
        return _BOT


class _SilentInteraction(InteractionPort):
    """不外发也不探测的假交互端口

    - 归一化中间件只把它塞进处理上下文，本文件无用例外发
    """

    async def send_message(self, principal: Any, content: Any, **_kw: Any) -> None:
        return None

    async def probe_existence(self, target: Any) -> bool:
        return False

    async def fetch_media(self, ref: Any) -> tuple[str, ...]:
        return ()


def _update(chat: Chat = _GROUP, **fields: Any) -> Update:
    """构造仅含一条消息的更新"""
    message = Message(
        message_id=fields.pop("message_id", 7),
        date=fields.pop("date", datetime(2026, 10, 16, 12, 0)),
        chat=chat,
        from_user=fields.pop("from_user", _USER),
        **fields,
    )
    return Update(update_id=1, message=message)


def _event(update: Update, bot: BotIdentity = _NO_BOT) -> Any:
    """归一并断言非空"""
    event = normalize_update(update, _PLATFORM, bot=bot)
    assert event is not None
    return event


def _album_message(message_id: int, caption: str | None = None) -> Message:
    """构造一条相册内消息"""
    photo = PhotoSize(file_id="p", file_unique_id="u", width=1, height=1)
    return Message(
        message_id=message_id,
        date=datetime(2026, 10, 16, 12, 0),
        chat=_GROUP,
        from_user=_USER,
        photo=[photo],
        caption=caption,
        media_group_id="g-1",
    )


class TestScopeAndContent(unittest.TestCase):
    """作用域与内容归一"""

    def test_private_text(self) -> None:
        event = _event(_update(chat=_PRIVATE, text="你好"))
        self.assertEqual(event.scope, ChatScope.PRIVATE)
        self.assertEqual(event.content.text, "你好")
        self.assertEqual(event.content.media, ())
        self.assertEqual(event.principal.container, "u456")
        self.assertEqual(event.principal.dotted, "tg.u456.456")
        self.assertEqual(event.ref.dotted, "tg.u456.7")

    def test_group_container_and_name(self) -> None:
        event = _event(_update(text="在吗"))
        self.assertEqual(event.scope, ChatScope.GROUP)
        self.assertEqual(event.principal.container, "g100123")
        self.assertEqual(event.container_name, "测试群")
        self.assertEqual(event.display_name, "三 张")

    def test_photo_takes_caption(self) -> None:
        photo = PhotoSize(file_id="p", file_unique_id="u", width=90, height=90)
        big = PhotoSize(file_id="big", file_unique_id="u", width=800, height=600)
        event = _event(_update(photo=[photo, big], caption="附言"))
        self.assertEqual(event.content.text, "附言")
        entry = event.content.media[0]
        self.assertEqual(entry.kind, ContentKind.PHOTO)
        self.assertEqual(entry.message_id, "7")
        self.assertEqual(entry.caption, "附言")
        self.assertEqual(entry.local_path, "")
        self.assertEqual(entry.size_bytes, 0)

    def test_document_caption_keeps_text_only(self) -> None:
        """正文只交附文原文，种类在媒体条目里"""
        document = Document(file_id="d", file_unique_id="du")
        event = _event(_update(document=document, caption="说明书"))
        self.assertEqual(event.content.text, "说明书")
        self.assertEqual([m.kind for m in event.content.media], [ContentKind.DOCUMENT])
        self.assertEqual(event.content.media[0].message_id, "7")

    def test_media_kind_mapping(self) -> None:
        """各媒体种类按内容类型归一，条目只带种类、消息 id 与附文"""
        cases: tuple[tuple[dict[str, Any], ContentKind], ...] = (
            (
                {
                    "video": Video(
                        file_id="v",
                        file_unique_id="vu",
                        width=1,
                        height=1,
                        duration=1,
                    )
                },
                ContentKind.VIDEO,
            ),
            (
                {"audio": Audio(file_id="a", file_unique_id="au", duration=1)},
                ContentKind.AUDIO,
            ),
            (
                {"voice": Voice(file_id="voice", file_unique_id="voiceu", duration=1)},
                ContentKind.AUDIO,
            ),
            (
                {
                    "animation": Animation(
                        file_id="anim",
                        file_unique_id="animu",
                        width=1,
                        height=1,
                        duration=1,
                    )
                },
                ContentKind.ANIMATION,
            ),
        )
        for media_fields, expected in cases:
            with self.subTest(kind=expected):
                event = _event(_update(**media_fields))
                entry = event.content.media[0]
                self.assertEqual(entry.kind, expected)
                self.assertEqual(entry.message_id, "7")
                self.assertEqual(entry.local_path, "")
                self.assertEqual(entry.size_bytes, 0)

    def test_entry_carries_five_fields_only(self) -> None:
        """条目字段为种类、缓存路径、字节数、消息 id 与附文"""
        message = Message(
            message_id=7,
            date=datetime(2026, 10, 16, 12, 0),
            chat=_GROUP,
            from_user=_USER,
            photo=[],
        )
        entry = _entry_of(message, ContentKind.PHOTO)
        self.assertEqual(
            [field.name for field in fields(MediaEntryDTO)],
            ["kind", "local_path", "size_bytes", "message_id", "caption"],
        )
        self.assertEqual(entry.kind, ContentKind.PHOTO)
        self.assertEqual(entry.local_path, "")
        self.assertEqual(entry.size_bytes, 0)
        self.assertEqual(entry.message_id, "7")
        self.assertEqual(entry.caption, "")

    def test_media_without_caption_has_no_text(self) -> None:
        """没附文的纯图归一后仍是没正文"""
        photo = PhotoSize(file_id="p", file_unique_id="u", width=1, height=1)
        event = _event(_update(photo=[photo]))
        self.assertEqual(event.content.text, "")
        self.assertEqual([m.kind for m in event.content.media], [ContentKind.PHOTO])

    def test_service_message_still_yields_event(self) -> None:
        event = _event(_update(new_chat_title="改名了"))
        self.assertEqual(event.content.text, "")
        self.assertEqual([m.kind for m in event.content.media], ["unknown"])

    def test_animation_wins_over_document(self) -> None:
        animation = Animation(
            file_id="a", file_unique_id="au", width=1, height=1, duration=1
        )
        document = Document(file_id="d", file_unique_id="du")
        event = _event(_update(animation=animation, document=document))
        self.assertEqual([m.kind for m in event.content.media], [ContentKind.ANIMATION])

    def test_live_photo_is_unknown(self) -> None:
        live = LivePhoto(
            file_id="l", file_unique_id="lu", width=1, height=1, duration=2
        )
        event = _event(_update(live_photo=live, caption="live"))
        self.assertEqual([m.kind for m in event.content.media], [ContentKind.UNKNOWN])
        self.assertEqual(event.content.text, "live")

    def test_dice_is_unknown_media(self) -> None:
        event = _event(_update(dice=Dice(value=3, emoji="🎲")))
        self.assertEqual([m.kind for m in event.content.media], [ContentKind.UNKNOWN])

    def test_non_message_update_returns_none(self) -> None:
        self.assertIsNone(normalize_update(Update(update_id=1), _PLATFORM))


class TestCommandParsing(unittest.TestCase):
    """命令解析"""

    def test_plain_command(self) -> None:
        event = _event(_update(text="/history"))
        self.assertTrue(event.command.matched)
        self.assertEqual((event.command.head, event.command.pieces), ("history", ()))

    def test_pieces_keep_order_and_spaces(self) -> None:
        """片段保持先后，命令名里的空格不并进名字"""
        cases = (
            ("/history -h 20", ("history", ("-h", "20"))),
            ("/hist ory -h", ("hist", ("ory", "-h"))),
        )
        for text, want in cases:
            with self.subTest(text=text):
                event = _event(_update(text=text))
                self.assertTrue(event.command.matched)
                self.assertEqual((event.command.head, event.command.pieces), want)

    def test_double_space_keeps_one_gap(self) -> None:
        event = _event(_update(text="/history  -h   20"))
        self.assertEqual(event.command.pieces, ("-h", "20"))

    def test_mention_is_format_error(self) -> None:
        for text in ("/history@mybot -h", "/history@Fool"):
            with self.subTest(text=text):
                event = _event(_update(text=text))
                self.assertFalse(event.command.matched)
                self.assertTrue(event.command.format_error)

    def test_bad_command_shapes_are_format_error(self) -> None:
        """命令名后缺内容、单横线或数字开关、斜杠后隔空格都算写法错"""
        for text in (
            "/history -",
            "/history --x",
            "/history -9x",
            "/history -1",
            "/ history",
            "/",
            "/@mybot",
            "/-x",
        ):
            with self.subTest(text=text):
                event = _event(_update(text=text))
                self.assertFalse(event.command.matched)
                self.assertTrue(event.command.format_error)

    def test_unknown_flag_keeps_shape(self) -> None:
        event = _event(_update(text="/history -x"))
        self.assertTrue(event.command.matched)
        self.assertEqual(event.command.pieces, ("-x",))

    def test_case_preserved(self) -> None:
        event = _event(_update(text="/HISTORY"))
        self.assertEqual(event.command.head, "HISTORY")

    def test_plain_text_is_not_command(self) -> None:
        event = _event(_update(text="你好 /history"))
        self.assertFalse(event.command.matched)
        self.assertFalse(event.command.format_error)


class TestMentionAndReply(unittest.TestCase):
    """点名与引用归属"""

    def _mention_event(self, text: str, length: int, offset: int = 0) -> Any:
        """按 mention 实体归一并回传事件"""
        entity = MessageEntity(type="mention", offset=offset, length=length)
        return _event(_update(text=text, entities=[entity]), _SELF_BOT)

    def test_mention_bot_identity(self) -> None:
        """点名本机即算提到，点名别的机器人不算"""
        cases = (("@MyBot 在吗", True), ("@Other 在吗", False))
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(self._mention_event(text, 6).is_mention_bot, want)

    def test_mention_uses_utf16_offset(self) -> None:
        self.assertTrue(
            self._mention_event("🎉🎉 @MyBot 在吗", 6, offset=5).is_mention_bot
        )

    def test_text_mention_hits_bot_id(self) -> None:
        entity = MessageEntity(type="text_mention", offset=0, length=2, user=_BOT)
        event = _event(_update(text="点了你", entities=[entity]), _SELF_BOT)
        self.assertTrue(event.is_mention_bot)

    def test_identity_unknown_marks_nothing(self) -> None:
        event = _event(_update(text="@MyBot 在吗"))
        self.assertFalse(event.is_mention_bot)

    def test_reply_to_bot_marked(self) -> None:
        quoted = Message(
            message_id=3,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_BOT,
            text="我答过的话",
        )
        event = _event(_update(text="接着说", reply_to_message=quoted), _SELF_BOT)
        self.assertTrue(event.reply_to_bot)
        self.assertEqual(event.reply_text, "我答过的话")

    def test_reply_from_user_not_marked(self) -> None:
        quoted = Message(
            message_id=3,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            text="他人发言",
        )
        event = _event(_update(text="追问", reply_to_message=quoted), _SELF_BOT)
        self.assertFalse(event.reply_to_bot)


class TestReply(unittest.TestCase):
    """引用取数"""

    def test_reply_ref_and_text(self) -> None:
        quoted = Message(
            message_id=3,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            text="被引用的提问",
        )
        event = _event(_update(text="接着说", reply_to_message=quoted))
        assert event.reply_ref is not None
        self.assertEqual(event.reply_ref.message_id, "3")
        self.assertEqual(event.reply_text, "被引用的提问")

    def test_reply_caption_used(self) -> None:
        photo = PhotoSize(file_id="p", file_unique_id="u", width=1, height=1)
        quoted = Message(
            message_id=4,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            photo=[photo],
            caption="图说",
        )
        event = _event(_update(text="?", reply_to_message=quoted))
        self.assertEqual(event.reply_text, "图说")

    def test_reply_media_without_caption_keeps_kind(self) -> None:
        """被引用的图片没附文时正文空，种类单交一格"""
        photo = PhotoSize(file_id="p", file_unique_id="u", width=1, height=1)
        quoted = Message(
            message_id=4,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            photo=[photo],
        )
        event = _event(_update(text="这啥", reply_to_message=quoted))
        self.assertEqual(event.reply_text, "")
        self.assertEqual(event.reply_kind, ContentKind.PHOTO)

    def test_reply_unknown_media_keeps_kind(self) -> None:
        """未收录种类也交出种类，占位由读的人拼"""
        live = LivePhoto(
            file_id="l", file_unique_id="lu", width=1, height=1, duration=2
        )
        quoted = Message(
            message_id=5,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            live_photo=live,
        )
        event = _event(_update(text="这啥", reply_to_message=quoted))
        self.assertEqual(event.reply_text, "")
        self.assertEqual(event.reply_kind, ContentKind.UNKNOWN)

    def test_without_reply(self) -> None:
        event = _event(_update(text="你好"))
        self.assertIsNone(event.reply_ref)
        self.assertEqual(event.reply_text, "")
        self.assertEqual(event.reply_media, ())

    def test_reply_with_media_carries_entry(self) -> None:
        """被引带媒体时 reply_media 给一条，取被引那条的 id 与附文"""
        photo = PhotoSize(file_id="p", file_unique_id="u", width=1, height=1)
        quoted = Message(
            message_id=4,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            photo=[photo],
            caption="图说",
        )
        event = _event(_update(text="?", reply_to_message=quoted))
        self.assertEqual(len(event.reply_media), 1)
        entry = event.reply_media[0]
        self.assertEqual(entry.kind, ContentKind.PHOTO)
        self.assertEqual(entry.message_id, "4")
        self.assertEqual(entry.caption, "图说")
        self.assertEqual(entry.local_path, "")

    def test_reply_text_has_no_media(self) -> None:
        quoted = Message(
            message_id=3,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            text="纯文字",
        )
        event = _event(_update(text="?", reply_to_message=quoted))
        self.assertEqual(event.reply_media, ())


class TestAnonymousSender(unittest.TestCase):
    """匿名与频道代发"""

    def test_sender_chat_used(self) -> None:
        sender = Chat(id=-100999, type="channel", title="频道名")
        event = _event(_update(from_user=None, sender_chat=sender, text="广播"))
        self.assertEqual(event.display_name, "频道名")
        self.assertEqual(event.principal.user, "unknown")
        self.assertEqual(event.principal.container, "g100123")

    def test_no_sender_at_all(self) -> None:
        event = _event(_update(from_user=None, text="系统"))
        self.assertEqual(event.display_name, "")


class TestNormalizeMiddleware(unittest.IsolatedAsyncioTestCase):
    """归一化中间件"""

    async def _run(self, event: Update) -> Any:
        """走一遍中间件并回传下游收到的 data"""
        seen: dict[str, Any] = {}

        async def _next(evt: Any, data: dict[str, Any]) -> str:
            seen.update(data)
            return "passed"

        middleware = NormalizeMiddleware(
            _SilentInteraction(), bot=cast(Bot, _FakeBot()), platform=_PLATFORM
        )
        result = await middleware(_next, event, {})
        self.assertEqual(result, "passed")
        return seen

    async def test_injects_ctx_only(self) -> None:
        seen = await self._run(_update(chat=_PRIVATE, text="你好"))
        self.assertEqual(set(seen), {"ctx"})
        self.assertEqual(seen["ctx"].event.content.text, "你好")

    async def test_ctx_carries_bot_identity(self) -> None:
        entity = MessageEntity(type="mention", offset=0, length=6)
        seen = await self._run(_update(text="@MyBot 在吗", entities=[entity]))
        self.assertTrue(seen["ctx"].event.is_mention_bot)

    async def test_non_message_update_not_injected(self) -> None:
        seen = await self._run(Update(update_id=1))
        self.assertEqual(seen, {})

    async def test_normalize_error_still_passes_through(self) -> None:
        with (
            patch.object(normalize_mod._logger, "error"),
            patch.object(
                normalize_mod, "normalize_update", side_effect=RuntimeError("boom")
            ),
        ):
            seen = await self._run(_update(text="你好"))
        self.assertEqual(seen, {})


class TestAlbumMerge(unittest.TestCase):
    """相册并组"""

    def test_anchor_first_item(self) -> None:
        """锚点与正文取最小消息 id 的那条"""
        event = normalize_album(
            [
                _album_message(12),
                _album_message(10, "图集"),
                _album_message(11, "次张"),
            ],
            _PLATFORM,
        )
        assert event is not None
        self.assertEqual(event.ref.message_id, "10")
        self.assertEqual(event.content.text, "图集")
        self.assertEqual(event.content.media[0].caption, "图集")
        self.assertEqual(event.display_name, "三 张")

    def test_every_item_keeps_id_and_caption(self) -> None:
        """逐张留消息 id 与自带附文，缺附文填空串，顺序按消息 id"""
        event = normalize_album(
            [_album_message(10, "图集"), _album_message(11)], _PLATFORM
        )
        assert event is not None
        media = event.content.media
        self.assertEqual([m.message_id for m in media], ["10", "11"])
        self.assertEqual([m.caption for m in media], ["图集", ""])
        self.assertEqual([m.local_path for m in media], ["", ""])
        self.assertEqual(
            [m.kind for m in media], [ContentKind.PHOTO, ContentKind.PHOTO]
        )

    def test_caption_not_parsed_as_command(self) -> None:
        """附文里的斜杠头不当命令"""
        event = normalize_album([_album_message(10, "/help")], _PLATFORM)
        assert event is not None
        self.assertFalse(event.command.matched)
        self.assertFalse(event.command.format_error)

    def test_empty_group(self) -> None:
        self.assertIsNone(normalize_album([], _PLATFORM))


class TestAlbumMiddleware(unittest.IsolatedAsyncioTestCase):
    """相册条的中间件放行"""

    def setUp(self) -> None:
        self.seen: dict[str, Any] = {}
        self.events: list[Any] = []

    async def _next(self, evt: Any, data: dict[str, Any]) -> str:
        """下游收口，记下放行用的事件与 data"""
        self.seen.update(data)
        self.events.append(evt)
        return "passed"

    def _middleware(self) -> NormalizeMiddleware:
        """建中间件，收口由派发驱动"""
        middleware = NormalizeMiddleware(
            _SilentInteraction(), bot=cast(Bot, _FakeBot()), platform=_PLATFORM
        )
        middleware._albums = AlbumCollector(middleware._flush_album)
        return middleware

    async def test_single_item_held_back(self) -> None:
        """首条不单独放行"""
        middleware = self._middleware()
        result = await middleware(self._next, _update(media_group_id="g1"), {})
        self.assertIsNone(result)
        self.assertEqual(self.seen, {})
        self.assertEqual(self.events, [])

    async def test_group_delivered_once(self) -> None:
        """整组一次派发只走一次事件链"""
        middleware = self._middleware()
        await middleware(self._next, _update(message_id=10, media_group_id="g1"), {})
        await middleware(self._next, _update(message_id=11, media_group_id="g1"), {})
        await _dispatch_pass()

        self.assertEqual(len(self.events), 1)
        assert self.events[0].message is not None
        self.assertEqual(self.events[0].message.message_id, 11)
        event = self.seen["ctx"].event
        self.assertEqual([m.message_id for m in event.content.media], ["10", "11"])
        self.assertEqual(event.ref.message_id, "10")

    async def test_dropped_group_never_delivered(self) -> None:
        """弃组后不放行"""
        middleware = self._middleware()
        await middleware(self._next, _update(media_group_id="g1"), {})
        middleware.drop_albums()
        await _dispatch_pass()

        self.assertEqual(self.events, [])
        self.assertEqual(self.seen, {})


class TestMediaMarkRecording(unittest.IsolatedAsyncioTestCase):
    """入站记媒标"""

    def _store(self) -> MediaMarkStore:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        return MediaMarkStore(Path(holder.name))

    async def _run(self, store: MediaMarkStore, update: Update) -> None:
        """带媒标库走一遍中间件"""

        async def _next(evt: Any, data: dict[str, Any]) -> str:
            return "passed"

        middleware = NormalizeMiddleware(
            _SilentInteraction(),
            bot=cast(Bot, _FakeBot()),
            platform=_PLATFORM,
            mark_store=store,
        )
        self.assertEqual(await middleware(_next, update, {}), "passed")

    async def test_own_media_mark_recorded(self) -> None:
        """本条媒体按位置记下句柄"""
        store = self._store()
        photo = PhotoSize(file_id="ownfile", file_unique_id="u", width=1, height=1)
        await self._run(store, _update(photo=[photo]))
        rows = store.lookup("g100123", "7")
        self.assertEqual([(r.position, r.mark) for r in rows], [(0, "ownfile")])

    async def test_reply_media_mark_recorded(self) -> None:
        """被引媒体记在被引那条的消息 id 第 0 位"""
        store = self._store()
        photo = PhotoSize(file_id="replyfile", file_unique_id="u", width=1, height=1)
        quoted = Message(
            message_id=3,
            date=datetime(2026, 10, 16, 11, 0),
            chat=_GROUP,
            from_user=_USER,
            photo=[photo],
            caption="被引图",
        )
        await self._run(store, _update(text="看这个", reply_to_message=quoted))
        rows = store.lookup("g100123", "3")
        self.assertEqual([(r.position, r.mark) for r in rows], [(0, "replyfile")])

    async def test_text_message_records_nothing(self) -> None:
        """纯文字不记任何媒标"""
        store = self._store()
        await self._run(store, _update(text="你好"))
        self.assertEqual(store.lookup("g100123", "7"), ())

    async def test_album_marks_recorded_under_anchor(self) -> None:
        """相册整组按消息 id 排序，记在锚点消息 id 下"""
        store = self._store()

        async def _next(evt: Any, data: dict[str, Any]) -> str:
            return "passed"

        middleware = NormalizeMiddleware(
            _SilentInteraction(),
            bot=cast(Bot, _FakeBot()),
            platform=_PLATFORM,
            mark_store=store,
        )
        middleware._albums = AlbumCollector(middleware._flush_album)
        later = PhotoSize(file_id="p12", file_unique_id="u12", width=1, height=1)
        earlier = PhotoSize(file_id="p10", file_unique_id="u10", width=1, height=1)
        await middleware(
            _next, _update(message_id=12, media_group_id="g1", photo=[later]), {}
        )
        await middleware(
            _next, _update(message_id=10, media_group_id="g1", photo=[earlier]), {}
        )
        await _dispatch_pass()

        rows = store.lookup("g100123", "10")
        self.assertEqual([(r.position, r.mark) for r in rows], [(0, "p10"), (1, "p12")])


if __name__ == "__main__":
    unittest.main()
