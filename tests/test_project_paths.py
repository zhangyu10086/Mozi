"""集中式项目状态目录：git 根作 key、子目录共享、旧布局迁移。"""
from __future__ import annotations

from mozi.memory.session import SessionManager
from mozi.paths import migrate_legacy_state, project_key, project_state_dir


def test_subdirectories_share_project_state(tmp_path):
    """同一个 git 仓库里的子目录共用一份状态。"""
    (tmp_path / ".git").mkdir()
    sub = tmp_path / "src" / "deep"
    sub.mkdir(parents=True)

    assert project_key(tmp_path) == project_key(sub)
    assert project_state_dir(tmp_path) == project_state_dir(sub)


def test_different_repos_are_isolated(tmp_path):
    repo_a = tmp_path / "a"
    repo_b = tmp_path / "b"
    for repo in (repo_a, repo_b):
        (repo / ".git").mkdir(parents=True)

    assert project_state_dir(repo_a) != project_state_dir(repo_b)


def test_non_git_directory_falls_back_to_cwd(tmp_path, monkeypatch):
    """不在任何 git 仓库里时，用绝对路径本身当 key。"""
    from mozi import paths

    monkeypatch.setattr(paths, "find_git_root", lambda _work_dir: None)
    plain = tmp_path / "plain"
    other = tmp_path / "other"
    plain.mkdir()
    other.mkdir()
    assert paths.project_key(plain) == paths.project_key(plain)
    assert paths.project_key(plain) != paths.project_key(other)


def test_sessions_live_under_mozi_home_not_in_project(tmp_path):
    (tmp_path / ".git").mkdir()
    manager = SessionManager(str(tmp_path))
    session = manager.create()
    session.close()

    state = project_state_dir(tmp_path)
    assert (state / "sessions" / f"{session.session_id}.jsonl").exists()
    # 仓库里不再产生运行时目录
    assert not (tmp_path / ".mozi" / "sessions").exists()


def test_legacy_sessions_are_migrated(tmp_path):
    (tmp_path / ".git").mkdir()
    legacy = tmp_path / ".mozi" / "sessions"
    legacy.mkdir(parents=True)
    (legacy / "old.jsonl").write_text("{}\n", encoding="utf-8")

    migrate_legacy_state(tmp_path)

    moved = project_state_dir(tmp_path) / "sessions" / "old.jsonl"
    assert moved.exists()
    assert not legacy.exists()


def test_subdirectory_can_resume_repo_session(tmp_path):
    """在 src/ 下启动也能看到仓库根目录创建的会话。"""
    (tmp_path / ".git").mkdir()
    sub = tmp_path / "src"
    sub.mkdir()

    root_manager = SessionManager(str(tmp_path))
    session = root_manager.create()
    session.close()

    sub_manager = SessionManager(str(sub))
    assert any(meta.id == session.session_id for meta in sub_manager.list())
