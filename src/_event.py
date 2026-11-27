"""入站事件映射

- 把 Telegram 消息与相册转为平台无关事件
- 命令切分、点名与引用归属按 Telegram 协议判定
- 这里只组装事件
- 只认单条消息与整组两种来源
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from aiogram.enums import MessageEntityType
from aiogram.types import Message, Update

from finshin_sdk.domain import ContentKind, is_flag_name, make_container
from finshin_sdk.domain.ids import ChatId, MessageId, PlatformCode, UserId
from finshin_sdk.dto import (
    CommandDTO,
    ContentDTO,
    InboundEventDTO,
    MediaEntryDTO,
    PrincipalDTO,
)

from ._fields import (
    build_ref,
    display_name,
    kind_of,
    reply_text_of,
    scope_of,
    sender_id,
    user_id_of,
)

# 协议串
_COMMAND_PREFIX = "/"
_BOT_PREFIX = "@"
_FLAG_PREFIX = "-"

# Telegram 侧命令名的形状，开关名形状另有平台无关单源
_COMMAND_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")


@dataclass(frozen=True, slots=True)
class BotIdentity:
    """本机器人标识

    - 点名与引用归属的比对基准
    """

    user_id: UserId = UserId("")
    username: str = ""


_UNKNOWN_IDENTITY = BotIdentity()


def _parse_command(text: str) -> CommandDTO:
    """解析命令头与其后的片段

    - 首个空格前的片段算命令头，须写成 /命令名
    - 命令名按 Telegram 字符集校验，带 @ 段判非法
    - 其余片段按原顺序交出，哪一段是开关、哪一段是参数由读清单的那一步绑
    - 短横开头的片段只校验形状，支持哪些开关由插件清单声明
    - 命令名保留原大小写
    """
    if not text.startswith(_COMMAND_PREFIX):
        return CommandDTO()

    pieces = text.split()
    head = pieces[0][len(_COMMAND_PREFIX) :]
    if not _COMMAND_NAME_RE.fullmatch(head):
        return CommandDTO(format_error=True)

    for piece in pieces[1:]:
        if piece.startswith(_FLAG_PREFIX) and not is_flag_name(piece):
            return CommandDTO(format_error=True)

    return CommandDTO(matched=True, head=head, pieces=tuple(pieces[1:]))


def _mentions_bot(message: Message, identity: BotIdentity) -> bool:
    """判定正文是否点名本机器人

    - 用户名点名按文本比对，无用户名的点名按用户标识比对
    """
    if not message.entities or not (identity.username or identity.user_id):
        return False

    for entity in message.entities:
        match entity.type:
            case MessageEntityType.MENTION:
                named = entity.extract_from(message.text or "")
                target = _BOT_PREFIX + identity.username
                if identity.username and named.casefold() == target.casefold():
                    return True
            case MessageEntityType.TEXT_MENTION:
                user = entity.user
                if user is not None and identity.user_id:
                    if user_id_of(user) == identity.user_id:
                        return True
    return False


def _reply_to_bot(reply: Message | None, identity: BotIdentity) -> bool:
    """判定被引用消息是否本机器人发出"""
    if reply is None or reply.from_user is None or not identity.user_id:
        return False
    return user_id_of(reply.from_user) == identity.user_id


def _entry_of(message: Message, kind: ContentKind, slot: int = 0) -> MediaEntryDTO:
    """构造一张媒体的索引条目

    - 媒体不下载，条目报种类、远端标识、消息 id 与该张附文
    """
    file_id = ""
    match kind:
        case ContentKind.PHOTO:
            file_id = message.photo[-1].file_id if message.photo else ""
        case ContentKind.DOCUMENT:
            file_id = message.document.file_id if message.document else ""
        case ContentKind.VIDEO:
            file_id = message.video.file_id if message.video else ""
        case ContentKind.ANIMATION:
            file_id = message.animation.file_id if message.animation else ""
        case ContentKind.AUDIO:
            audio = message.audio or message.voice
            file_id = audio.file_id if audio else ""
    return MediaEntryDTO(
        kind=kind,
        file_id=file_id,
        slot=slot,
        message_id=MessageId(str(message.message_id)),
        caption=message.caption or "",
    )


def _event_of(
    message: Message,
    platform: PlatformCode,
    identity: BotIdentity,
    *,
    text: str,
    command: CommandDTO,
    media: tuple[MediaEntryDTO, ...],
) -> InboundEventDTO:
    """按一条消息组装归一事件外壳

    - 定位锚点与发言人显示名都取这条消息
    - 命令片段由调用方给定，媒体附文不参与解析
    """
    scope = scope_of(message.chat.type)
    user_id = sender_id(message)
    container = make_container(scope, ChatId(str(message.chat.id)), user_id)
    reply = message.reply_to_message

    return InboundEventDTO(
        ref=build_ref(message, container, platform),
        principal=PrincipalDTO(
            platform=platform,
            container=container,
            user=user_id,
        ),
        content=ContentDTO(text=text, media=media),
        scope=scope,
        container_name=message.chat.title or message.chat.first_name or "",
        display_name=display_name(message),
        command=command,
        reply_ref=build_ref(reply, container, platform) if reply is not None else None,
        reply_text=reply_text_of(reply) if reply is not None else "",
        reply_kind=kind_of(reply.content_type)
        if reply is not None
        else ContentKind.TEXT,
        reply_sender_id=sender_id(reply) if reply is not None else UserId(""),
        reply_sender_name=display_name(reply) if reply is not None else "",
        reply_to_bot=_reply_to_bot(reply, identity),
        is_mention_bot=_mentions_bot(message, identity),
        created_at=message.date.timestamp(),
    )


def normalize_update(
    update: Update,
    platform: PlatformCode,
    *,
    identity: BotIdentity = _UNKNOWN_IDENTITY,
) -> InboundEventDTO | None:
    """归一一条更新

    - 非消息更新返回 None
    """
    message = update.message
    if message is None:
        return None

    kind = kind_of(message.content_type)
    media = () if kind == ContentKind.TEXT else (_entry_of(message, kind),)

    return _event_of(
        message,
        platform,
        identity,
        text=message.text or message.caption or "",
        command=_parse_command(message.text or ""),
        media=media,
    )


def normalize_album(
    messages: Sequence[Message],
    platform: PlatformCode,
    *,
    identity: BotIdentity = _UNKNOWN_IDENTITY,
) -> InboundEventDTO | None:
    """并组相册为一条归一事件

    - 锚点取最小消息 id 的那条，外发引用只能挂一张
    - 正文取组内首条附文，逐张附文留在各自条目里
    """
    if not messages:
        return None

    ordered = sorted(messages, key=lambda item: item.message_id)
    media = tuple(
        _entry_of(item, kind_of(item.content_type), slot=index)
        for index, item in enumerate(ordered)
    )
    caption = next((item.caption or "" for item in ordered if item.caption), "")

    return _event_of(
        ordered[0],
        platform,
        identity,
        text=caption,
        command=CommandDTO(),
        media=media,
    )
