"""项目状态目录解析。

布局（与 Claude Code / Codex / OpenCode 的主流做法一致）：

    运行时状态（会话、文件历史、记忆、计划、日志）集中放在
        ~/.mozi/projects/<项目键>/
    项目目录里只保留需要跟着仓库走的东西
        <项目>/.mozi/config.yaml、skills/、permissions.yaml、agents/

“项目键”取 git 仓库根目录（不在 git 仓库里时退回当前目录），这样在子目录
启动也能续上同一个项目的会话、看到同一份历史。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

_PROJECTS_DIR = "projects"

# 旧布局里留在 <work_dir>/.mozi/ 下的运行时数据，启动时搬到新位置
LEGACY_STATE_ENTRIES = (
    "sessions",
    "file-history",
    "memory",
    "plans",
    "history",
    "crash.log",
    "debug.log",
)


def mozi_home() -> Path:
    """用户级 Mozi 目录，默认 ~/.mozi；MOZI_HOME 可覆盖（测试/隔离环境用）。"""
    override = os.environ.get("MOZI_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".mozi"


def find_git_root(work_dir: str | Path) -> Path | None:
    """向上找第一个包含 .git（目录或文件，兼容 worktree）的目录。"""
    current = Path(work_dir).expanduser().resolve()
    for path in (current, *current.parents):
        if (path / ".git").exists():
            return path
    return None


def project_root(work_dir: str | Path) -> Path:
    return find_git_root(work_dir) or Path(work_dir).expanduser().resolve()


def project_key(work_dir: str | Path) -> str:
    """目录可读名 + 路径哈希，既能看出是哪个项目，又不会撞名。"""
    root = project_root(work_dir)
    normalized = str(root)
    if os.name == "nt":
        normalized = normalized.lower()
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:10]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", root.name or "root")[:32].strip("-") or "root"
    return f"{slug}-{digest}"


def project_state_dir(work_dir: str | Path) -> Path:
    return mozi_home() / _PROJECTS_DIR / project_key(work_dir)


def migrate_legacy_state(work_dir: str | Path) -> None:
    """把旧布局 <cwd>/.mozi/<state> 搬到集中目录；幂等，失败静默。"""
    legacy = Path(work_dir) / ".mozi"
    if not legacy.is_dir():
        return
    state = project_state_dir(work_dir)
    try:
        state.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    for name in LEGACY_STATE_ENTRIES:
        src = legacy / name
        dst = state / name
        if not src.exists() or dst.exists():
            continue
        try:
            shutil.move(str(src), str(dst))
        except OSError:
            # 迁移是尽力而为：失败了就继续用旧路径里的数据，不影响启动
            pass
