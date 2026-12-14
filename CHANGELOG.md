# Changelog

本项目的所有重要更改都将记录在此文件中。
格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
并且本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

---

## [0.4.0] - 2026-12-15

### ⚠️ Breaking Changes

- **适配器契约入口统一**：
  - 契约类型改从 `finshin_sdk.contracts` 取。
  - `parts()` 只交 `source`、`assemble`、`engine_preload`、`credential` 四件。
  - 检查计划改由来源声明的 `plan_specs` 交出，本仓交一条 `ConnectionPlanSpec`。
  - 连接检查计划改收 `PlanContext`。
- **装配改吃配置视图**：
  - `parts().assemble` 改为 `assemble(view, platform, media_dir)`。
  - token 从视图凭证段读，代理从 `EFFECTIVE_PROXY_ITEM` 读，空串即直连。
  - 本仓不再写死平台码与 `adapter.` 前缀，`pyproject.toml` 的 `[tool.finshin-adapter]` 平台表撤销。
- **凭证声明改一组具名格子**：
  - `CredentialSpec` 改交 `section` 与 `fields`，Bot Token 占一格。
  - `instance_code` 收「键名→值」表，身份码仍取冒号前的机器人数字 ID。
- **出站提及下线**：
  - `send_message` 的 `mention` 参数与 `mention_fragment` 删除。
  - 外发文字不再拼 `tg://user` 链接，引用仍走 `reply_ref`。
- **代理配置键改名**：代理模式与代理地址的键名由 `proxy_mode`、`proxy` 改为 `mode`、`url`，旧键不再读取。

### ✨ Added

- **被引媒体随事件交出**：被引消息带媒体时 `reply_media` 按条目给出。
- **代理旧键迁移**：`adapter.tg.proxy` 的 `proxy_mode`、`proxy` 改叫 `mode`、`url`，新键已在时保留新键。

### 🔧 Changed

- **媒体外发逐级换形态**：
  - 语音被拒先改音频，动图被拒先改视频，两级都拒才按文件发。
  - 视频与照片维持原生形态被拒即按文件发。
- **媒体入站与取图**：
  - 媒体条目只带平台句柄、不带远端标识，入站不下载。
  - 句柄按会话、消息 id 与位置登记。
  - `fetch_media(ref)` 按句柄按需取回字节并写缓存，单张失败在该位给空串。
  - 媒标库路径按 `view.data_dir` 拼，取图缓存路径按装配交来的 `media_dir` 拼。
- **接口件区间抬到 0.4.x**：声明写成 `finshin-sdk>=0.4.0,<0.5.0`。

---

## [0.3.0] - 2026-11-26

### 🔧 Changed

- **本平台代理段与检查计划改由入口件交出**：
  - `parts()` 多交代理段与检查计划，代理模式四档、代理项显隐、通道顺序、每路预算与收尾句都住在本仓。
  - 原先的单通道探测不再单独交出。
- **入口件交凭证声明**：`parts()` 多交 Bot Token 的输入框名、提示、非法提示与身份推导，身份码取 token 冒号前的机器人数字 ID。
- **接口件区间抬到 0.3.x**：声明写成 `finshin-sdk>=0.3.0,<0.4.0`。

### 🐛 Fixed

- **单通道探测交结果对象**：
  - 通道是否走通、生效地址与坏字段的提示合在一只结果里交出。
  - 超时与意料外异常都不再上抛，意料外异常那行显示「检查异常，详情见日志」。

---

## [0.2.0] - 2026-11-20

### 🔧 Changed

- **适配器入口多交平台显示名**：`parts()` 把装配、通道探测、引擎预热与显示名 `Telegram` 四件一起交出。
- **代理探测错误按配置项身份交出**：探测错误表的代理项键带上来源与段两段身份，与面板标红共用同一个配置项。
- **接口件区间抬到 0.2.x**：声明写成 `finshin-sdk>=0.2.0,<0.3.0`。

---

## [0.1.0] - 2026-11-14

### ✨ Added

- **Telegram 平台适配器**：实现接口包 `finshin-sdk` 的适配器契约，由本体装载。

### 🔧 Changed

- **接口包版本要求带上限**：声明写成 `finshin-sdk>=0.1.0,<0.2.0`。
