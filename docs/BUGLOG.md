# 问题与修复记录（面试素材库）

> **这个文件解决两个问题**：面试时讲不清项目难点；几个月后忘了当时的排查过程。
>
> **维护规矩**：每修完一个问题，先在「速查表」加一行，再补一条详情。**日期倒序**，最新的在最上面。
> 不写"改了啥"，写"为什么错、怎么发现的、怎么证明修好了"——面试官只关心后三样。

## 速查表

| # | 日期 | 一句话问题 | 一句话解法 | 关键词 |
|---|---|---|---|---|
| 004 | 2026-12-15 | 会话跟着目录跑，换个目录就找不到历史 | 运行时状态集中到 `~/.mozi/projects/<项目键>/`，项目键用 git 根目录 | 存储布局 / 项目键 / 迁移 |
| 003 | 2026-12-10 | 安全钩子配了却拦不住命令 | 把钩子检查提到执行之前，有钩子就不许边流边跑 | 并发时序 / 钩子 / 安全默认 |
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

## #004 会话跟着目录跑，换个目录就找不到历史

**现象**：`mozi -c` 只能在“启动时所在的那个目录”恢复会话。在 `src/` 子目录启动是另一套历史；在家目录启动完全看不到项目里的会话。

**根因**：运行时状态（`sessions/`、`file-history/`、`memory/`、`plans/`、`history`、日志）全部写在 `<cwd>/.mozi/` 下。目录就是边界，没有“项目”这个概念。

**取舍**：这么设计并非错误——项目自包含、拷走文件夹就带走上下文、删除即清理、多目录并发互不干扰。代价是仓库里总有 `.mozi/`、跨目录找不到历史、子目录不共享。

**修复（对齐主流）**：Claude Code 把项目状态放在 `~/.claude/projects/<路径编码>/`，Codex 在 `~/.codex/sessions/`，OpenCode 在 `~/.local/share/opencode/`——运行时状态都是集中存、按项目路径分桶。改成：

```
~/.mozi/projects/<项目名>-<路径哈希>/   # sessions, file-history, memory, plans, history, logs
<项目>/.mozi/                           # 只留 config / skills / permissions / agents
```

- 项目键取 **git 仓库根目录**（不在 git 里退化成 cwd）→ 子目录启动也能续同一个项目
- `mozi.paths` 统一解析路径；`MOZI_HOME` 环境变量可覆盖（测试隔离）
- 旧布局首次启动时自动迁移（`migrate_legacy_state`，幂等）

**验证**：新增 6 条测试（同仓库子目录共享 key、不同仓库隔离、状态不落仓库、旧数据迁移、子目录可续会话）；全量 733 passed。真实数据：11 个会话从 `<项目>/.mozi/sessions` 迁到 `~/.mozi/projects/mewcode-python-<hash>/sessions`，项目 `.mozi/` 只剩 `config.yaml`、`config.yaml.example`、`skills/`。

**面试可讲**：配置和运行时数据的归属不同——配置要跟仓库走（可 review、可版本化），运行时数据要集中（仓库干净、跨目录可检索）。选了 git 根目录而不是 cwd 当 key，正是“项目”这个概念的边界。

---

## #003 安全钩子配了却拦不住命令

**现象**：配置了 `pre_tool_use` + `reject` 的钩子（匹配 `rm -rf`），命令**还是被执行了**，只是事后收到一条 `Hook rejected` 的结果。CI 日志里能看到 `rm` 自己输出的 `it is dangerous to operate recursively on '/'`。

**影响**：这是安全功能失效——用户以为"危险命令被拦住了"，实际上命令已经跑完，钩子只起到了"事后通知"的作用。

**根因**：交互式 `run()` 有两条工具执行路径：

- 流式路径：模型一吐出完整 tool call，就 `executor.submit(tc)` 立刻执行；
- 延后路径：需要交互式权限确认的调用，等流结束后再执行。

`pre_tool_use` 钩子只在**延后路径**里跑，流式路径完全没跑。而钩子是异步的，没法在"吐一个执行一个"的时机插进去，于是顺序天然反了：**执行在前，检查在后**。

**定位过程**：

1. CI（Linux）报了 `test_pre_tool_use_reject_skips_tool` 失败，断言 `is_error is True` 却拿到 `False`；
2. 本地一直没发现，因为这条测试带 `@pytest.mark.skipif(os.name == "nt")`——Windows 上跑不到；
3. 对比两个执行函数：`_execute_single_tool_direct`（流式）只做了 registry + 权限检查，**没有 hook_engine**；`_execute_tool`（延后）也只在 `_execute_tool_noninteractive` 里有钩子检查；
4. 于是确认：钩子不是没写，是被放错了执行顺序。

**修复**：

- `HookEngine.has_pre_tool_hooks()`：判断是否配了这类钩子；
- `Agent.run()` 的流式循环：只要配了 `pre_tool_use` 钩子，**一律延后执行**，不再边流边跑；
- `_execute_tool()`：执行前先 `run_pre_tool_hooks()`，命中 reject 直接返回 `is_error=True` 的结果，不进入权限检查和工具执行。

**验证**：

- 新增跨平台用例 `test_pre_tool_use_reject_blocks_execution`：用 `echo SHOULD_NOT_RUN` + reject 钩子，断言结果里没有命令输出；
- 用 CI 里同样的 `rm -rf /` 场景在本地复现，得到 `is_error=True`、`Hook rejected: dangerous command blocked`；
- 全量 721 passed（原 720 + 新增 1），CI 转绿。

**面试可讲（STAR）**：

- **S/T**：给自研 Agent 加"危险命令拦截"能力，配置了钩子但线上没有被拦住。
- **A**：发现是流式执行与安全检查的时序问题——为了低延迟，工具在模型流式输出期间就开始执行，而异步钩子被放在了流结束之后；改成"有钩子时禁用流式执行"，把检查前移到执行之前。
- **R**：危险命令真正被拦住，同时保留了无钩子时的流式低延迟；补了跨平台测试，CI 矩阵开始真正发挥作用。

**边界与取舍**：配了钩子会失去"边生成边执行"的延迟优势（工具要等整段响应结束）。这是有意的取舍：**安全默认**优先，没配钩子的用户不受影响。

**关键词**：`pre_tool_use`、reject、执行顺序、流式执行、安全默认、`skipif` 掩盖问题

---

## #001 模型回了 40 秒，界面却什么都没有

**现象**：让 Agent 写一个仿 Codex 的 HTML 页面，工具调用正常（`Bash`、`Glob` 都执行了），但最后一轮"思考"了 40.8 秒后突然结束，界面空白，没有任何报错。

**影响**：用户视角是"这个工具啥也干不了"；而实际上模型可能是想干活的，只是被截断了。

**根因**（一句话）：`OpenAICompatClient` 把服务端的 `finish_reason` 丢掉了，`stop_reason` 永远是空字符串，导致 agent 里判断"输出超限"的分支变成死代码，空回复被当成"正常说完"。

**定位过程**（关键证据链）：

1. 先看会话日志 `.mozi/sessions/*.jsonl`，发现两条 `{"role":"assistant","content":""}`——确认是"空回复"而不是"没发请求"。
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
| auto memory 写 `~/.mozi/memory` 报 WinError 5 | ⏳ 待查 |

## 本地验证命令

```powershell
# 常规环境
.venv\Scripts\python.exe -m pytest tests -q

# 若在受限沙箱里（tmp_path 建不出来），绕过 conftest 只跑本次相关用例
.venv\Scripts\python.exe -m pytest tests\test_stop_reason.py -q --noconftest -p no:cacheprovider
```
