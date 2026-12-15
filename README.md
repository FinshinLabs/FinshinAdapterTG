# Telegram 适配器

[![主仓 FinshinImpact](https://img.shields.io/badge/主仓-FinshinImpact-blue.svg)](https://github.com/FinshinLabs/FinshinImpact)
[![Aiogram Version](https://img.shields.io/badge/aiogram-3.x-green.svg)](https://docs.aiogram.dev/)

本体与 Telegram 之间的那一层，实现接口包 `finshin-sdk` 的适配器契约，由本体装载。依赖与区间见仓根的 `pyproject.toml`。

## 能做什么

- 新建实例时选择 Telegram，填写 Bot Token。适配器使用 `aiogram 3.x` 长轮询接收消息。
- 代理默认自动模式：填了地址优先用它，不通自动尝试系统代理与直连。
- 可强制仅配置代理、仅系统代理或仅直连。全不通时提示启动代理软件或 TUN，代理地址有问题时确认监听端口与地址。

## 开发

适配器位于主仓的 `finshin/adapter/tg/`，源码在 `src/`，平台码 `tg`。

| 分发名 | 导入包名 | 短名 |
| --- | --- | --- |
| `finshin-adapter-tg` | `finshin_adapter_tg` | `tg` |

修改源码后，在主仓根目录重装适配器并运行测例：

```powershell
.venv\Scripts\uv.exe sync --all-packages --reinstall-package finshin-adapter-tg
.venv\Scripts\python.exe -m pytest finshin/adapter/tg/tests -q
```

[挂载与更新子仓](https://github.com/FinshinLabs/FinshinImpact/blob/main/docs/development.md#挂载子仓) · [新增平台适配器](https://github.com/FinshinLabs/FinshinImpact/blob/main/docs/development-adapter.md#新增平台适配器) · [子仓供件](https://github.com/FinshinLabs/FinshinImpact/blob/main/docs/release-workflow.md#子仓供件) · [代码规范](https://github.com/FinshinLabs/FinshinImpact/blob/main/docs/coding-style.md) · [规范扫描器](https://github.com/FinshinLabs/FinshinImpact/blob/main/docs/style-checker.md)
