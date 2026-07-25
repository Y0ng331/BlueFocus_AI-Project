"""沙箱 Provider 抽象基类。"""
import abc
import logging
import re
from typing import Any, Callable, Dict, List, Optional

from .config import SandboxConfig, SandboxResult, FileInfo

logger = logging.getLogger("avp_agent_service")

# ── 内置到云端沙箱的文件哈希脚本 ──────────────────────────────────────
# E2B 等远程沙箱在 initialize 时写入此脚本，
# 每次 execute_script/execute_command 后通过 trigger_file_hash_scan 调用，
# 输出 JSON: [{"path": "rel/path", "hash": "md5hex", "size": 1234}, ...]
FILE_HASH_SCRIPT = '''\
#!/usr/bin/env python3
"""扫描工作空间并输出每个文件的 MD5 哈希（JSON 格式）。"""
import hashlib, json, os, sys

def scan(root):
    result = []
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            abs_path = os.path.join(dirpath, name)
            rel_path = os.path.relpath(abs_path, root)
            try:
                h = hashlib.md5()
                size = 0
                with open(abs_path, "rb") as f:
                    while chunk := f.read(8192):
                        h.update(chunk)
                        size += len(chunk)
                result.append({"path": rel_path, "hash": h.hexdigest(), "size": size})
            except Exception:
                pass
    return result

if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "/workspace"
    print(json.dumps(scan(root)))
'''


class SandboxProvider(abc.ABC):
    """沙箱执行器抽象接口。

    所有后端（local / docker / e2b）必须实现此接口。
    """

    def __init__(self, config: SandboxConfig):
        self.config = config

    def check_command_safety(self, command: str) -> Optional[str]:
        """命令安全校验。返回 None 表示通过，否则返回拒绝原因。

        子类可覆写以调整安全策略的严格程度。
        默认实现使用最严格的 local 策略。
        """
        from src.tools.safe_bash_check import check_local
        return check_local(command)

    @abc.abstractmethod
    async def initialize(self, session_id: str, workdir: str, **kwargs) -> None:
        """初始化沙箱环境。

        Args:
            session_id: 关联的 ADK session ID
            workdir: 宿主机上的 session 工作目录
            **kwargs: 后端特有参数（如 E2B 的 sandbox_id 用于重连）
        """

    @abc.abstractmethod
    async def execute_script(
        self,
        script_path: str,
        tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
        script_args: Optional[list[str]] = None,
    ) -> SandboxResult:
        """执行 Python 脚本。

        Args:
            script_path: 脚本绝对路径（位于 session workdir 中）
            tool_dispatcher: 文件 RPC 工具分发函数
            script_args: 传递给脚本的命令行参数列表（可选，设置到 sys.argv[1:]）
        """

    @abc.abstractmethod
    async def execute_command(self, command: str) -> SandboxResult:
        """执行 shell 命令。"""

    @abc.abstractmethod
    async def list_files(self, path: str = ".") -> List[FileInfo]:
        """列出工作空间文件。"""

    @abc.abstractmethod
    async def upload_file(self, local_path: str, sandbox_path: str) -> bool:
        """上传文件到沙箱。对 local 后端为 noop（共享文件系统）。"""

    @abc.abstractmethod
    async def download_file(self, sandbox_path: str, local_path: str) -> bool:
        """从沙箱下载文件。对 local 后端为 noop（共享文件系统）。"""

    @abc.abstractmethod
    async def close(self) -> None:
        """销毁/释放沙箱资源。"""

    @abc.abstractmethod
    async def is_alive(self) -> bool:
        """检查沙箱是否存活。"""

    # ── 文件哈希扫描（默认 noop，云端沙箱覆写） ──────────────────────

    async def install_hash_script(self) -> None:
        """将 FILE_HASH_SCRIPT 安装到沙箱内（云端沙箱覆写）。

        local/docker（bind-mount）共享宿主文件系统，
        无需在沙箱内安装脚本，直接通过宿主 compute_file_hash 计算即可。
        """

    async def trigger_file_hash_scan(self) -> List[Dict[str, Any]]:
        """触发沙箱内文件哈希扫描，返回文件 hash 清单。

        默认实现（local/docker）: 直接返回空列表（由 WorkspaceManager 通过宿主文件系统扫描）。
        云端沙箱覆写: 在沙箱内执行 _file_hash.py → 解析 JSON 输出。

        Returns:
            [{"path": "rel/path", "hash": "md5hex", "size": 1234}, ...]
        """
        return []

    # ── Traceback 行号修正 ────────────────────────────────────────────

    @staticmethod
    def fix_traceback_lineno(
        stderr: str,
        offset: int,
        exec_filename: str = "main.py",
        original_filename: str = "",
    ) -> str:
        """修正因模板注入导致的 traceback 行号偏移。

        当 preamble 代码被拼接到用户脚本头部后，
        Python 解释器报告的行号 = 用户原始行号 + offset。
        此方法将 stderr 中的行号减去 offset，还原为用户脚本中的真实行号。

        同时将临时文件名（如 main.py）替换为用户原始脚本名，方便定位。

        Args:
            stderr: 子进程 stderr 输出。
            offset: 注入的 preamble 行数。
            exec_filename: 实际执行的临时文件名（默认 "main.py"）。
            original_filename: 用户原始脚本文件名（为空则不替换文件名）。

        Returns:
            行号修正后的 stderr 字符串。
        """
        if offset <= 0 or not stderr:
            return stderr

        # 匹配 Python traceback 中的行号: File "xxx", line N
        # 以及 SyntaxError 中的行号
        def _fix_line(m: re.Match) -> str:
            prefix = m.group(1)
            lineno = int(m.group(2))
            fixed = max(1, lineno - offset)
            return f"{prefix}{fixed}"

        # File "main.py", line 53  →  File "main.py", line 12
        pattern = rf'(File\s+"[^"]*{re.escape(exec_filename)}",\s+line\s+)(\d+)'
        result = re.sub(pattern, _fix_line, stderr)

        # 替换文件名: File "/tmp/.../main.py" → File "user_script.py"
        if original_filename:
            result = re.sub(
                rf'File\s+"[^"]*{re.escape(exec_filename)}"',
                f'File "{original_filename}"',
                result,
            )

        return result
