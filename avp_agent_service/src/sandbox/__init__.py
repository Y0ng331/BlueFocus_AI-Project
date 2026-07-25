"""
sandbox — 代码执行沙箱抽象层。

提供三种后端：
  - local: 宿主机子进程（当前实现）
  - docker: Docker 容器沙箱（预留）
  - e2b: E2B 云端沙箱（预留）

使用工厂函数获取 provider:
  from src.sandbox import create_sandbox, SandboxBackendType
  provider = create_sandbox(SandboxBackendType.LOCAL, config)
  result = await provider.execute_script(script_path, tool_dispatcher)
"""
from .config import SandboxBackendType, SandboxConfig, SandboxResult, FileInfo
from .base import SandboxProvider
from .factory import create_sandbox
from .workspace import WorkspaceManager

__all__ = [
    "SandboxBackendType",
    "SandboxConfig",
    "SandboxResult",
    "FileInfo",
    "SandboxProvider",
    "create_sandbox",
    "WorkspaceManager",
]
