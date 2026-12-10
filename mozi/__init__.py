"""Mozi（包名 ``mozi``）：终端里的 AI 编码助手。"""

from importlib.metadata import PackageNotFoundError, version

try:
    # 以已安装的包元数据为准，避免版本号在代码里写死导致漂移
    __version__ = version("mozi")
except PackageNotFoundError:  # 直接从源码运行时没有元数据
    __version__ = "0.3.0"

__all__ = ["__version__"]
