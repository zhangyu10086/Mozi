# 问题与修复记录（面试素材库）

> **这个文件解决两个问题**：面试时讲不清项目难点；几个月后忘了当时的排查过程。
>
> **维护规矩**：每修完一个问题，先在「速查表」加一行，再补一条详情。**日期倒序**，最新的在最上面。
> 不写"改了啥"，写"为什么错、怎么发现的、怎么证明修好了"——面试官只关心后三样。

## 速查表

| # | 日期 | 一句话问题 | 一句话解法 | 关键词 |
|---|---|---|---|---|
| 001 | 2026-12-10 | 模型回了 40 秒，界面却什么都没有 | 归一化 `finish_reason`，让 agent 能识别"被截断" | 协议适配 / stop_reason / 静默失败 |
| 002 | 2026-12-10 | 同一份代码，简单问题能答、复杂任务必挂 | 思维链模型 reasoning 与正文共享 `max_tokens`，8192 不够 | token 预算 / 模型能力建模 |

## 怎么在面试里用

| 时间 | 看哪一段 |
|---|---|
| 30 秒自我介绍 | 速查表的"一句话问题 + 一句话解法" |
| 3 分钟讲项目难点 | 条目的「面试可讲（STAR）」 |
| 被追问"你怎么定位的" | 条目的「定位过程」——这是最值钱的部分 |
| 被问"边界/取舍" | 条目的「边界与取舍」 |

---

## #001 模型回了 40 秒，界面却什么都没有

**现象**：让 Agent 写一个仿 Codex 的 HTML 页面，工具调用正常（`Bash`、`Glob` 都执行了），但最后一轮"思考"了 40.8 秒后突然结束，界面空白，没有任何报错。

**影响**：用户视角是"这个工具啥也干不了"；而实际上模型可能是想干活的，只是被截断了。

**根因**（一句话）：`OpenAICompatClient` 把服务端的 `finish_reason` 丢掉了，`stop_reason` 永远是空字符串，导致 agent 里判断"输出超限"的分支变成死代码，空回复被当成"正常说完"。

**定位过程**（关键证据链）：

1. 先看会话日志 `.mewcode/sessions/*.jsonl`，发现两条 `{"role":"assistant","content":""}`——确认是"空回复"而不是"没发请求"。
2. 直连 provider 复现，拿到关键数字：
   - `max_tokens=8192` → `finish_reason=length`，思考 21,225 字符，正文 **0 字符**
   - `max_tokens=64000` → `finish_reason=stop`，正文 33,566 字符（完整 HTML）
   - 结论：不是模型不会写，是预算被思考吃光了。
3. 读 `client.py` 发现 `StreamEnd` 只在"空 choices 的 usage 包"分支里 `yield`；而该 provider 的 `usage` 挂在**最后一个带 choices 的 chunk** 上（实测 `usage_seen=true, last_chunk_has_choices=true`）。
4. 于是整条链路：`StreamEnd` 不发出 → `stop_reason=""` → `agent.py` 的 `if stop_reason == "max_tokens"` 永不成立 → 落到 `if not tool_calls` 分支，把空串存进历史并 `LoopComplete`。

**修复**：

- `client.py`：新增 `normalize_stop_reason()`，把各协议的结束原因（`stop/length/tool_calls/content_filter/refusal/end/max_output_tokens/completed`…）翻译成内部枚举 `end_turn / tool_use / max_tokens / content_filter`；认不出的值按"有工具→tool_use、有正文→end_turn、啥都没有→max_tokens"兜底并打日志。
- `client.py`：usage 改成"任何 chunk 带就读"；流结束后**无条件**收尾一次 `StreamEnd`。
- `agent.py`：`max_tokens` 按断点分三种话术（断在正文 / 断在思考 / 断在工具参数）；新增空回复保护（重试一次，再空就报错）；新增 `content_filter` 分支（如实告知用户，不重试）。

**验证**：

- 新增 `tests/test_stop_reason.py`，20 条用例覆盖 5 种结束原因 + 4 种 agent 行为。
- 全量对比：改动前 `62 failed / 497 passed`，改动后 `62 failed / 517 passed`（失败的 62 条是沙箱环境限制，与改动无关），新增 20 条全绿。

**面试可讲（STAR）**：

- **S**：自己做了一个编码 Agent（Python + asyncio），接 DeepSeek 的 OpenAI 兼容端点。
- **T**：用户反馈"它什么都做不了"，简单问答正常，但让它写完整页面就没有任何输出。
- **A**：先从会话日志确认是空回复，再直连 API 复现，量化出"思考 21k 字符 / 正文 0 字符 / finish_reason=length"；然后定位到客户端只在一个永远不会到达的分支里上报结束原因，导致三层的自愈逻辑（抬上限、续写、报错）全部失效；最后抽出统一的 `normalize_stop_reason` 做协议适配，并按"断在哪"区分续写话术。
- **R**：同一请求从"零输出"变成"一次性产出 33k 字符的完整页面"；补了 20 条回归测试，防止换 provider 时再退化。

**可能的追问**：

- *为什么不直接把 max_tokens 调大？* → 单条消息永远不可能超过模型硬上限，调大只是把失败点往后推；真正要做的是识别截断并续写，加上"大文件分块写"的工具策略。
- *为什么不用 try/except 兜住空回复就行？* → 空回复只是症状。根因是结束原因没归一化，`content_filter`、工具参数截断这些分支同样会失效。
- *换一家 provider 怎么办？* → 翻译责任在各自 client 内部，agent 只认 4 个内部枚举；未知值有兜底和日志，不会静默。

**边界与取舍**：兜底把"未知且空"判成 `max_tokens`，可能把真正的异常当成可恢复错误多跑一轮；所以加了"连续两次空就报错"的止损，宁可失败也不空转。

**关键词**：`finish_reason`、`stop_reason`、协议归一化、流式解析、静默失败、自愈链路

---

## #002 同一份代码，简单问题能答、复杂任务必挂

**现象**：问"你好"、"你刚刚干了什么"都正常；让它生成完整 HTML 就没有输出。看起来像"随机抽风"。

**根因**：`max_output_tokens` 默认 8192，而 `deepseek-flash` 是思维链模型，`reasoning_content` 和正文**共享**这个预算。简单问题思考只要 127 字符，够用；生成页面时光思考就是 21k 字符（≈8192 token），正文还没开始就撞线了。

**修复**：provider 配置里显式声明 `max_output_tokens: 64000`，并在 `config.yaml.example` 里写清"按模型能力给：对话 8k~16k，写代码/长文 32k~64k"。

**面试可讲**：这就是"模型能力建模"——工具必须知道模型能吃多少、吐多少，否则同一份代码在不同模型上表现天差地别。成熟工具（Codex/OpenCode/pi）都有一张"模型 → context/output/是否 reasoning"的能力表，请求前用 `min(模型上限, 剩余上下文)` 做 clamp。

**关键数字**：8192 token ≈ 2 万中文字符 ≈ 3 万英文字符；一个完整单页 HTML 约 1 万 token。

**关键词**：token 预算、reasoning_content、模型能力表、clamp

---

## 已知问题 / 下一步

| 项 | 状态 |
|---|---|
| `content_filter` 分支 | ✅ 已实现（告知用户 + 停止本轮） |
| 能力表（模型 → context/output） | ⏳ 仍是硬编码默认值，待做 |
| Google Gemini 原生协议 | ⏳ 未支持（`VALID_PROTOCOLS` 只有三种） |
| `Bash` 工具输出中文乱码（GBK/UTF-8） | ⏳ 待修 |
| auto memory 写 `~/.mewcode/memory` 报 WinError 5 | ⏳ 待查 |

## 本地验证命令

```powershell
# 常规环境
.venv\Scripts\python.exe -m pytest tests -q

# 若在受限沙箱里（tmp_path 建不出来），绕过 conftest 只跑本次相关用例
.venv\Scripts\python.exe -m pytest tests\test_stop_reason.py -q --noconftest -p no:cacheprovider
```
