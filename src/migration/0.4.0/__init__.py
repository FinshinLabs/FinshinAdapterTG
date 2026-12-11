"""TG 适配器 0.4.0 迁移门面

- 本版代理键改名交 MIGRATIONS 计划
"""

from finshin_sdk.migration import MigrationPlan

from ._proxy_keys import MIGRATIONS as _MIGRATIONS

MIGRATIONS: MigrationPlan = _MIGRATIONS
