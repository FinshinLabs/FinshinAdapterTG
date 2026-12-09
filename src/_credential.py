"""Telegram 凭证声明

- 交出凭证段、token 一格与身份推导
"""

import re
from collections.abc import Mapping

from finshin_sdk.contracts import CredentialField, CredentialSpec
from finshin_sdk.domain import make_profile_key
from finshin_sdk.domain.config import ConfigRef
from finshin_sdk.domain.ids import PlatformCode

# Bot token 结构 bot_id:secret，冒号前即机器人数字 ID，重生成 token 不变
TOKEN_PATTERN = re.compile(r"(\d+):[A-Za-z0-9_-]+")

_TOKEN_KEY = "token"


def _instance_code(values: Mapping[str, str], platform: PlatformCode) -> str:
    """从 token 推导身份码

    - 结构非法返回空串
    """
    match = TOKEN_PATTERN.fullmatch(values.get(_TOKEN_KEY, "").strip())
    return make_profile_key(platform, match.group(1)) if match else ""


CREDENTIAL = CredentialSpec(
    section="credential",
    fields=(
        CredentialField(
            key=_TOKEN_KEY,
            label="Bot Token",
            desc="从 @BotFather 获取，形如 123456:ABCDEF",
            invalid="Token 格式不正确\n应形如 123456:ABCDEF",
        ),
    ),
    instance_code=_instance_code,
)

# 宿主按此项从凭证段取 token，装配与错误定位共用这一处
TOKEN_ITEM = ConfigRef(CREDENTIAL.section, CREDENTIAL.fields[0].key)
