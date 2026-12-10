"""finish_reason -> stop_reason 归一化的回归测试。

这三类故障都是真实发生过的：
1. OpenAICompatClient 只在"空 choices 的 usage 包"里发 StreamEnd，
   而 provider 把 usage 挂在带 choices 的最后一个 chunk 上 —— 于是
   stop_reason 永远是空字符串，agent 的 max_tokens 自愈分支变成死代码。
2. 思维链模型把 max_tokens 全烧在 reasoning_content 上，正文 0 字符，
   finish_reason=length。
3. content_filter / 未知取值需要兜底，而不是静默当正常结束。
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from mewcode.client import OpenAICompatClient, normalize_stop_reason
from mewcode.conversation import Message
from mewcode.tools.base import StreamEnd, TextDelta, ToolCallComplete


# ---------------------------------------------------------------------------
# 假的异步流：模拟 openai SDK 的 chat.completions.create 返回
# ---------------------------------------------------------------------------

class _FakeStream:
    def __init__(self, chunks: list) -> None:
        self._chunks = list(chunks)

    def __aiter__(self) -> "_FakeStream":
        return self

    async def __anext__(self):
        if not self._chunks:
            raise StopAsyncIteration
        return self._chunks.pop(0)


class _FakeCompletions:
    def __init__(self, chunks: list) -> None:
        self._chunks = chunks

    async def create(self, **kwargs):
        return _FakeStream(self._chunks)


def _chunk(*, content=None, reasoning=None, finish=None, tool_calls=None,
           usage=None, has_choices=True):
    delta = SimpleNamespace(content=content, reasoning_content=reasoning,
                            tool_calls=tool_calls)
    choices = [SimpleNamespace(delta=delta, finish_reason=finish)] if has_choices else []
    return SimpleNamespace(choices=choices, usage=usage)


def _tool_chunk(*, name="Bash", args='{"command": "ls"}', call_id="call_1", finish=None):
    tc = SimpleNamespace(
        index=0,
        id=call_id,
        function=SimpleNamespace(name=name, arguments=args),
    )
    return _chunk(tool_calls=[tc], finish=finish)


def _client(chunks: list) -> OpenAICompatClient:
    client = object.__new__(OpenAICompatClient)
    client.model = "fake-model"
    client.max_output_tokens = 100
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=_FakeCompletions(chunks))
    )
    return client


def _conversation():
    return SimpleNamespace(
        get_messages=lambda: [Message(role="user", content="hi")]
    )


def _run(chunks: list) -> list:
    async def collect():
        out = []
        async for event in _client(chunks).stream(_conversation()):
            out.append(event)
        return out

    return asyncio.run(collect())


def _end(events: list) -> StreamEnd:
    ends = [e for e in events if isinstance(e, StreamEnd)]
    assert len(ends) == 1, f"应当恰好有一个 StreamEnd，实际 {len(ends)}"
    return ends[0]


# ---------------------------------------------------------------------------
# 纯函数：别名映射与兜底
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("stop", "end_turn"),
    ("end", "end_turn"),
    ("STOP", "end_turn"),
    ("length", "max_tokens"),
    ("max_output_tokens", "max_tokens"),
    ("tool_calls", "tool_use"),
    ("function_call", "tool_use"),
    ("content_filter", "content_filter"),
    ("refusal", "content_filter"),
])
def test_normalize_known_aliases(raw, expected):
    assert normalize_stop_reason(raw) == expected


def test_normalize_unknown_falls_back_by_evidence():
    # 模型确实在要工具：不管字段写什么，都按 tool_use 走
    assert normalize_stop_reason("weird_value", has_tool_calls=True) == "tool_use"
    # 有正文没工具：至少说完了一段，按正常结束处理
    assert normalize_stop_reason("weird_value", has_text=True) == "end_turn"
    # 什么都没：只能是被截断，按 max_tokens 让上层重试
    assert normalize_stop_reason(None) == "max_tokens"


# ---------------------------------------------------------------------------
# 流式解析：四种结束原因都必须落到内部枚举上
# ---------------------------------------------------------------------------

def test_length_with_only_reasoning_still_emits_stream_end():
    """思考烧完预算、正文 0 字符：必须报告 max_tokens，而不是静默结束。"""
    events = _run([
        _chunk(reasoning="想很久"),
        _chunk(reasoning="还在想", finish="length"),
    ])
    assert _end(events).stop_reason == "max_tokens"


def test_stop_with_text():
    events = _run([
        _chunk(content="hello"),
        _chunk(finish="stop"),
    ])
    assert _end(events).stop_reason == "end_turn"
    assert "".join(e.text for e in events if isinstance(e, TextDelta)) == "hello"


def test_tool_calls_are_completed_and_normalized():
    events = _run([
        _tool_chunk(args='{"command": "ls"}'),
        _chunk(tool_calls=[SimpleNamespace(index=0, id=None,
                                           function=SimpleNamespace(name=None,
                                                                    arguments="")),
                           ], finish="tool_calls"),
    ])
    calls = [e for e in events if isinstance(e, ToolCallComplete)]
    assert len(calls) == 1
    assert calls[0].tool_name == "Bash"
    assert calls[0].arguments == {"command": "ls"}
    assert _end(events).stop_reason == "tool_use"


def test_usage_on_choice_chunk_is_recorded():
    """usage 挂在带 choices 的 chunk 上（DeepSeek 的实际行为）。"""
    usage = SimpleNamespace(
        prompt_tokens=100,
        completion_tokens=8192,
        prompt_tokens_details=SimpleNamespace(cached_tokens=40),
    )
    events = _run([
        _chunk(content="x"),
        _chunk(finish="length", usage=usage),
    ])
    end = _end(events)
    assert end.output_tokens == 8192
    assert end.input_tokens == 60      # 100 减掉 40 的 cache 命中
    assert end.cache_read == 40


def test_content_filter_is_normalized():
    events = _run([_chunk(finish="content_filter")])
    assert _end(events).stop_reason == "content_filter"


def test_malformed_tool_arguments_do_not_crash():
    """参数被截断导致 JSON 不合法时，不能抛异常。"""
    events = _run([_tool_chunk(args='{"command": "ls', finish="length")])
    end = _end(events)
    assert end.stop_reason in ("max_tokens", "tool_use")


# ---------------------------------------------------------------------------
# Agent 层：拿到归一化后的 stop_reason 该怎么做
# ---------------------------------------------------------------------------

from mewcode.agent import Agent, ErrorEvent, LoopComplete, RetryEvent, StreamText
from mewcode.client import LLMClient
from mewcode.conversation import ConversationManager
from mewcode.tools import create_default_registry


class _ScriptedClient(LLMClient):
    """按脚本依次吐出预设事件序列的假 client。"""

    def __init__(self, script: list[list]) -> None:
        self._script = script
        self.max_output_tokens = 8192
        self.escalated_to: int | None = None

    def set_max_output_tokens(self, tokens: int) -> None:
        self.max_output_tokens = tokens
        self.escalated_to = tokens

    async def stream(self, conversation, system="", tools=None):
        events = self._script.pop(0) if self._script else [StreamEnd("end_turn")]
        for event in events:
            yield event


def _agent_events(script: list[list]) -> tuple[list, ConversationManager, _ScriptedClient]:
    client = _ScriptedClient(script)
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=".")
    conv = ConversationManager()
    conv.add_user_message("写一个页面")

    async def run():
        return [e async for e in agent.run(conv)]

    return asyncio.run(run()), conv, client


def test_agent_retries_once_on_empty_response():
    """思考烧完、正文为空：必须重试一次，而不是静默结束。"""
    events, conv, _ = _agent_events([
        [StreamEnd("max_tokens")],                    # 第一次：空
        [TextDelta("这是页面"), StreamEnd("end_turn")],  # 第二次：正常
    ])
    assert any(isinstance(e, RetryEvent) for e in events)
    assert any(isinstance(e, StreamText) and e.text == "这是页面" for e in events)


def test_agent_reports_error_after_two_empty_responses():
    """连续两次空响应：报错并结束，不许假装完成。"""
    events, _, _ = _agent_events([
        [StreamEnd("max_tokens")],
        [StreamEnd("max_tokens")],
    ])
    errors = [e for e in events if isinstance(e, ErrorEvent)]
    assert len(errors) == 1
    assert "空响应" in errors[0].message


def test_agent_escalates_max_tokens_and_resumes():
    """被截断时先抬高上限，再让模型续写。"""
    events, _, client = _agent_events([
        [TextDelta("半个页面"), StreamEnd("max_tokens")],
        [TextDelta("另外半个"), StreamEnd("end_turn")],
    ])
    assert client.escalated_to == 64000
    texts = [e.text for e in events if isinstance(e, StreamText)]
    assert "半个页面" in texts and "另外半个" in texts


def test_agent_stops_on_content_filter():
    events, _, _ = _agent_events([[StreamEnd("content_filter")]])
    errors = [e for e in events if isinstance(e, ErrorEvent)]
    assert len(errors) == 1
    assert "内容安全" in errors[0].message
    assert any(isinstance(e, LoopComplete) for e in events)

