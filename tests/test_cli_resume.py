"""CLI 恢复参数的解析，以及 /session resume <序号> 的选择逻辑。"""
from __future__ import annotations

import asyncio

import pytest

from mozi.paths import project_state_dir
from mozi.__main__ import resolve_startup_resume
from mozi.commands.handlers.session import handle_session
from mozi.commands.registry import CommandContext
from mozi.memory.session import SessionManager


@pytest.mark.parametrize("continue_latest,resume,expected", [
    (True, None, "latest"),          # -c
    (False, None, None),             # 不带参数：新会话
    (False, "", "pick"),             # -r 不带 id：列出候选
    (False, "abc123", "abc123"),     # -r <id>
])
def test_resolve_startup_resume(continue_latest, resume, expected):
    assert resolve_startup_resume(continue_latest, resume) == expected


class _FakeUI:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def add_system_message(self, text: str) -> None:
        self.messages.append(text)


def _context(sm: SessionManager, ui: _FakeUI, args: str, session=None) -> CommandContext:
    async def _render(_messages):
        return None

    return CommandContext(
        args=args,
        agent=None,
        conversation=None,
        session=session,
        session_manager=sm,
        memory_manager=None,
        ui=ui,
        config={
            "set_session": lambda s: None,
            "set_conversation": lambda c: None,
            "render_restored": _render,
            "clear_chat": lambda: None,
        },
    )


def test_session_resume_by_index_uses_current_list(tmp_path):
    """序号必须对应「当前」会话列表，而不是上一次命令里缓存的候选。"""
    from datetime import datetime

    from mozi.memory.session import SESSIONS_DIR

    sm = SessionManager(str(tmp_path))
    first = sm.create()
    first.close()
    second = sm.create()
    second.close()

    # 把时间写死，避免同一秒创建的两个会话在排序里打平
    sessions_dir = project_state_dir(tmp_path) / SESSIONS_DIR
    first.meta.last_active = datetime(2026, 1, 1, 10, 0)
    first.meta.save(sessions_dir / f"{first.session_id}.meta")
    second.meta.last_active = datetime(2026, 1, 2, 10, 0)
    second.meta.save(sessions_dir / f"{second.session_id}.meta")

    ui = _FakeUI()
    asyncio.run(handle_session(_context(sm, ui, "resume 1", session=second)))

    # 1 号 = 最新的那个
    assert any("会话已恢复" in m and second.session_id in m for m in ui.messages), ui.messages


def test_session_resume_unknown_id_reports_instead_of_crashing(tmp_path):
    sm = SessionManager(str(tmp_path))
    session = sm.create()
    ui = _FakeUI()

    asyncio.run(handle_session(_context(sm, ui, "resume no-such-id", session=session)))

    assert any("会话未找到" in m for m in ui.messages)
