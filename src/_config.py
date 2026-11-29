"""Telegram 配置段

- 交出代理模式与代理地址两项
- 代理地址的显隐由字段级条件声明，窗口不点名字段
"""

from enum import StrEnum

from finshin_sdk.contracts import (
    FieldCondition,
    FieldSpec,
    SectionSpec,
)
from finshin_sdk.domain.config import ConfigRef


class ProxyMode(StrEnum):
    """代理模式"""

    AUTO = "auto"
    CFG = "cfg"
    SYS = "sys"
    DIRECT = "direct"


_PROXY_MODE_LABELS = {
    ProxyMode.AUTO: "自动（配置→系统→直连）",
    ProxyMode.CFG: "仅配置代理",
    ProxyMode.SYS: "仅系统代理",
    ProxyMode.DIRECT: "仅直连（代理软件开 TUN 时选这个）",
}

# 两项的完整身份，探测覆盖与错误键都从这里取
PROXY_MODE_ITEM = ConfigRef("proxy", "mode")
PROXY_ITEM = ConfigRef("proxy", "url")

# 段表，入口件只交 SECTIONS
_PROXY_SECTION = SectionSpec(
    section=PROXY_ITEM.section,
    title="连接与代理",
    fields=(
        FieldSpec(
            section=PROXY_MODE_ITEM.section,
            key=PROXY_MODE_ITEM.key,
            value_type=str,
            default=ProxyMode.AUTO,
            label="代理模式",
            desc="自动档三路逐项尝试，单路档只走选定一路",
            options=tuple(ProxyMode),
            option_labels=tuple(_PROXY_MODE_LABELS[mode] for mode in ProxyMode),
        ),
        FieldSpec(
            section=PROXY_ITEM.section,
            key=PROXY_ITEM.key,
            value_type=str,
            default="",
            label="代理",
            desc="从代理软件获取填写",
            visible_when=(
                FieldCondition(PROXY_MODE_ITEM.key, (ProxyMode.AUTO, ProxyMode.CFG)),
            ),
        ),
    ),
)

SECTIONS = (_PROXY_SECTION,)
