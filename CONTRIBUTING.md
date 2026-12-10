# 贡献指南

感谢你愿意参与 Mozi。这是一个单人维护的项目，但欢迎 issue、PR 和建议。

## 开发环境

```bash
git clone https://github.com/zhangyu10086/Mozi.git
cd Mozi
uv sync --dev
uv run pytest
```

需要 Python ≥ 3.11 与 [uv](https://docs.astral.sh/uv/)。

### 国内网络：PyPI 直连超时

`uv sync` 如果卡在 `Failed to fetch: https://pypi.org/simple/...`，用镜像走一次：

```powershell
$env:UV_DEFAULT_INDEX = "https://pypi.tuna.tsinghua.edu.cn/simple"
uv sync --dev

# 镜像会把 uv.lock 里的源地址改写成镜像域名，别把它提交上去
git checkout -- uv.lock
```

镜像只影响本地安装，GitHub Actions 仍然直连 pypi.org。

## 提交前自检

1. `uv run pytest` 全绿；
2. 新增行为配有测试（`tests/`）；
3. 修改了 bug 或做了非平凡决策时，按 [MOZI.md](MOZI.md) 的约定更新
   [docs/BUGLOG.md](docs/BUGLOG.md)；
4. commit message 使用英文，遵循 `feat:` / `fix:` / `docs:` / `refactor:` / `test:` / `chore:` 前缀。

## 提 issue 时请带上

- 操作系统与 Python 版本；
- 使用的 provider 与 model（**不要贴 api_key**）；
- 复现步骤，以及相关日志（`.mozi/debug.log`、`crash.log`）；
- 期望行为与实际行为。

## 安全

- 不要在 issue / PR 里贴真实 api_key、cookie、私有仓库地址。
- 发现凭据泄露请直接开一个私有 security advisory，而不是公开 issue。
