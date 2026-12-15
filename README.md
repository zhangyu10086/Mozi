<div align="center">

# Mozi

**终端里的 AI 编码助手**

多 Agent 协作 · MCP · Skill · 分层记忆 · Worktree · Hooks

[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-720%20passed-brightgreen.svg)](tests)
[![Version](https://img.shields.io/badge/version-0.3.0-blue.svg)](CHANGELOG.md)
[![Built with Textual](https://img.shields.io/badge/TUI-Textual-5A56E0.svg)](https://textual.textualize.io/)

[特性](#-特性) · [快速开始](#-快速开始) · [配置](#-配置) · [工作原理](#-工作原理) · [开发](#-开发与测试) · [问题记录](docs/BUGLOG.md)

</div>

---

Mozi（包名 `mozi`）是一个跑在终端里的编码 Agent。它把「读代码、改文件、跑命令、查网络、开子任务」打包成一个可交互的 TUI，也可以用无头模式接进脚本和 CI。

> 截图占位：建议放一张 TUI 运行截图或 10 秒 GIF，这是 README 里最值钱的一块。

## ✨ 特性

| 能力 | 说明 |
|---|---|
| **多协议** | Anthropic Messages、OpenAI Responses、OpenAI 兼容（DeepSeek / Kimi / GLM / Qwen / vLLM / Ollama…） |
| **流式工具执行** | 模型边吐工具调用边执行，不等整段响应结束 |
| **多 Agent 协作** | 子 Agent（explore / plan / general-purpose / verification）+ Team 模式，任务可后台并行 |
| **MCP** | 支持 stdio / HTTP / SSE 三种传输，工具按需延迟加载 |
| **Skill** | 可插拔的领域指令包，按需 `LoadSkill` 注入 |
| **分层记忆** | 会话记忆、长期记忆、指令文件（`MOZI.md`）三级，可自动提取与压缩 |
| **上下文管理** | 自动 compact、工具结果预算、超长输出落盘回读 |
| **权限系统** | `default` / `acceptEdits` / `plan` / `bypassPermissions` 四种模式，危险命令二次确认 |
| **Plan Mode** | 先出计划再动手，计划通过后才进入执行 |
| **Worktree** | 每个任务一个 git worktree，互不污染 |
| **Hooks** | 在会话/工具/回合的生命周期上挂自定义脚本 |
| **三种前端** | 交互 TUI、无头 CLI（`-p`）、浏览器 UI（`--remote`） |

## 🚀 快速开始

需要 **Python ≥ 3.11** 与 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/zhangyu10086/Mozi.git
cd Mozi

uv sync --dev

# 准备配置：填入自己的 api_key
cp .mozi/config.yaml.example .mozi/config.yaml

uv run mozi
```

> Windows 用户如果遇到用户目录不可写，可以用仓库自带的 `run-mozi.cmd` 启动。

### 三种运行模式

```bash
uv run mozi                              # 交互式 TUI
uv run mozi -p "解释一下这个仓库"          # 无头模式，结果打到 stdout
uv run mozi -p "修复测试失败" --output-format stream-json
uv run mozi --remote                     # 浏览器 UI，默认 http://localhost:18888
```

会话恢复：

```bash
mozi -c                  # 继续最近一次会话
mozi -r                  # 列出最近会话，再 /session resume <序号> 选
mozi -r <session_id>     # 直接恢复指定会话
mozi -c -p "接着上次继续"  # 无头模式也能带上历史
```

> 想直接敲 `mozi` 而不是 `uv run mozi`，装一次工具即可：
> `uv tool install --editable .`（会把 `mozi` 放进 `~/.local/bin`，确保它在 PATH 里）。

## ⚙️ 配置

最小配置只有一个 provider：

```yaml
providers:
  - name: my-provider
    protocol: openai-compat        # anthropic | openai | openai-compat
    base_url: https://api.deepseek.com/
    api_key: "sk-..."
    model: deepseek-flash
    # 思维链模型的 reasoning 与正文共享这个预算，写代码/长文建议 32k~64k
    max_output_tokens: 64000

permission_mode: default
```

配置读取顺序（后者覆盖前者）：

```
~/.mozi/config.yaml  →  <项目>/.mozi/config.yaml  →  <项目>/.mozi/config.local.yaml
```

`api_key` 也可以用环境变量：`ANTHROPIC_API_KEY` / `OPENAI_API_KEY`。

## 🗂️ 数据存在哪里

运行时状态集中放在用户目录，按项目分桶（与 Claude Code / Codex 的主流做法一致）：

```
~/.mozi/
├── config.yaml                  # 全局默认配置
└── projects/<项目名>-<哈希>/
    ├── sessions/                # 会话记录（-c / -r 恢复的就是这里）
    ├── file-history/            # 文件快照（/rewind 用）
    ├── memory/                  # 项目级记忆
    ├── plans/                   # Plan Mode 的计划
    ├── history                  # 输入历史
    └── debug.log / crash.log
```

- **项目键取 git 仓库根目录**（不在 git 仓库里时退化为当前目录），所以在 `src/`、`tests/` 子目录启动也能续上同一个项目的会话。
- 仓库里的 `.mozi/` 只保留**要跟着代码走**的东西：`config.yaml`、`skills/`、`permissions.yaml`、`agents/`、自定义 `commands/`。
- 旧版本留在 `<项目>/.mozi/` 下的会话、文件历史、记忆、日志会在首次启动时**自动迁移**到新位置。

## 🧠 工作原理

Agent 的每一轮都是同一件事：**发请求 → 解析流 → 执行工具 → 结果回填 → 再发请求**，直到模型不再调用工具。

```
            ┌──────────────────────────────────────────┐
            │                                          │
  user ──▶  LLM 流式响应 ──▶ 文本 / tool_calls ──▶ 工具执行
            │      │                     │            │
            │      └─ stop_reason ─┐     └─ 结果入历史 ─┘
            │                      ▼
            │          end_turn ──▶ 结束本轮
            │          tool_use ──▶ 继续循环
            │          max_tokens ─▶ 抬高上限 / 续写（限次）
            │          content_filter ─▶ 告知用户并停止
            └──────────────────────────────────────────┘
```

所有 provider 的 `finish_reason` 都会在各自的 client 里归一化成上面这四种内部状态，agent 循环只认这四种——这是"换模型只改配置"的前提。踩过的坑和修法记在 [docs/BUGLOG.md](docs/BUGLOG.md)。

## 📁 目录结构

```
mozi/
├── app.py            # TUI（Textual）
├── agent.py          # Agent 主循环：流式解析 → 工具执行 → 续写
├── client.py         # 三种协议的 client + stop_reason 归一化
├── tools/            # Bash / Read / Write / Edit / Grep / Glob / Task …
├── mcp/              # MCP 传输与工具包装
├── memory/           # 会话记忆、长期记忆、自动提取
├── teams/            # 多 Agent 协作与邮箱
├── worktree/         # git worktree 生命周期
├── hooks/            # 生命周期钩子
└── permissions/      # 权限模式与危险命令识别
tests/                # pytest 用例（720 passed）
docs/BUGLOG.md        # 问题与修复记录（面试素材）
```

## 🧪 开发与测试

```bash
uv run pytest                 # 全量
uv run pytest tests/test_agent.py -q
ruff check mozi            # 静态检查（可选）
```

提交信息用英文，变量命名用 `snake_case`，具体约定见 [MOZI.md](MOZI.md)。

## 🗺️ Roadmap

- [x] 三种协议 + 停止原因归一化
- [x] 空回复 / 截断自动恢复
- [ ] 模型能力表（context / max_output 按模型自动 clamp）
- [ ] Google Gemini 原生协议
- [ ] Windows 下 Bash 输出编码修正（GBK → UTF-8）
- [ ] 更完整的 CI（lint + 覆盖率）

## 📄 License

[MIT](LICENSE) © 2026 zhangyu10086
