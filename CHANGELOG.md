# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 变更

- 运行时状态改为**集中存储**：`~/.mozi/projects/<项目键>/` 下放会话、文件历史、记忆、
  计划、输入历史和日志；项目目录的 `.mozi/` 只保留配置、skills、权限规则、agents。
  项目键取 git 仓库根目录，因此子目录启动也能续上同一个项目的会话。
  旧布局（`<项目>/.mozi/sessions` 等）在首次启动时自动迁移。

### 新增

- `-c/--continue`：继续最近一次会话；`-r/--resume [SESSION_ID]`：恢复指定会话，
  不带 id 时列出最近会话供选择。两者都可与 `-p` 组合，无头模式也能带历史上下文。
- `/session resume <序号>` 现在直接对应当前会话列表，修掉了"序号永远选不中"的问题
  （之前把候选 id 存在每次分派都会重建的 `ctx.config` 里）。

### 修复

- **`pre_tool_use` 钩子拦不住命令**：流式执行路径在钩子之前就把工具提交给了执行器，
  导致 `reject` 变成"跑完再告知"。现在配了 `pre_tool_use` 钩子时一律延后执行，
  并在执行前跑检查；命中 reject 直接返回错误结果。新增跨平台回归测试。

### 计划中

- 模型能力表：按模型自动解析 context window 与 max output tokens
- Google Gemini 原生协议
- Windows 下 Bash 输出的 GBK/UTF-8 解码修正

## [0.3.0] - 2026-12-10

### 变更（Breaking）

统一项目命名为 **Mozi**，旧名 `mewcode` 全部退场：

| 位置 | 旧 | 新 |
|---|---|---|
| Python 包 / 导入路径 | `mewcode` | `mozi` |
| 命令行 | `mewcode` | `mozi` |
| 项目配置目录 | `.mewcode/` | `.mozi/` |
| 用户目录 | `~/.mewcode/` | `~/.mozi/` |
| 指令文件 | `MEWCODE.md` | `MOZI.md` |
| Windows 启动脚本 | `run-mewcode.cmd` | `run-mozi.cmd` |

迁移方式：把旧目录改名即可（本机已自动迁移），配置内容不需要改。

- 版本号改为从包元数据读取，TUI 横幅不再写死 `v0.1.0`。

## [0.2.0] - 2026-12-10

### 修复

- **空回复不再静默结束**：`OpenAICompatClient` 原先只在"空 choices 的 usage 包"里上报
  `StreamEnd`，而多数兼容 provider 把 usage 挂在带 choices 的 chunk 上，导致
  `stop_reason` 恒为空、`max_tokens` 自愈分支成为死代码。现在 usage 从任意 chunk 读取，
  流结束后无条件收尾一次。
- **三种协议统一停止原因**：新增 `normalize_stop_reason()`，把
  `stop / length / tool_calls / content_filter / refusal / end / completed / max_output_tokens`
  等方言归一化为 `end_turn / tool_use / max_tokens / content_filter`；未知值按
  "有工具→tool_use、有正文→end_turn、都没有→max_tokens" 兜底并打日志。
- **OpenAI Responses 协议**同样修正：从 `status` + `incomplete_details.reason` 推导停止原因。
- **`max_tokens` 分场景续写**：断在正文、断在思考（reasoning 未保留）、断在工具参数，
  三种情况使用不同的恢复提示词；连续 3 次仍失败则报错停止。
- **`content_filter`**：如实告知用户并结束本轮，不做无效重试。
- **工具参数截断**：JSON 解析失败时记录日志，不再静默当作空参数执行。

### 新增

- `tests/test_stop_reason.py`：20 条回归测试，覆盖 5 种结束原因与 4 种 Agent 行为。
- `docs/BUGLOG.md`：问题与修复记录，包含定位过程与面试讲法。
- 配置模板新增 `max_output_tokens` 说明。

## [0.1.0] - 2026-12-01

### 新增

- 首个可用版本：Textual TUI、三种协议、工具集、权限模式、MCP、Skill、分层记忆、
  多 Agent 协作、Worktree、Hooks、无头模式与浏览器 UI。
