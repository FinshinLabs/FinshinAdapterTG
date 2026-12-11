"""TG 代理配置键改名计划

- adapter.tg.proxy 的 proxy_mode／proxy 改叫 mode／url
- 说明子表不碰，下次保存按模板重写
"""

from finshin_sdk.migration import ConfigAddress, ConfigChange, MigrationPlan

# 代理段来源与旧新键名
_SOURCE = "adapter.tg"
_SECTION = "proxy"
_KEYS = {"proxy_mode": "mode", "proxy": "url"}


def _rename_key(old: str, new: str) -> ConfigChange:
    """代理段一项旧键改新名"""
    return ConfigChange(
        ConfigAddress(_SOURCE, _SECTION, old),
        ConfigAddress(_SOURCE, _SECTION, new),
    )


MIGRATIONS: MigrationPlan = tuple(_rename_key(old, new) for old, new in _KEYS.items())
