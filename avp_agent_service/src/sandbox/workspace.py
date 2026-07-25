"""WorkspaceManager — 统一的工作空间文件预览管理。

对外提供与沙箱后端无关的文件列表、内容预览、文件信息查询能力。
所有操作委托给底层 SandboxProvider。
"""
import logging
import os
from typing import Dict, List, Optional

from .base import SandboxProvider
from .config import FileInfo

logger = logging.getLogger("avp_agent_service")

# 可预览的文本文件后缀
TEXT_EXTENSIONS = {
    ".py", ".txt", ".md", ".json", ".csv", ".yaml", ".yml",
    ".toml", ".cfg", ".ini", ".sh", ".html", ".css", ".js",
    ".ts", ".xml", ".sql", ".log", ".env",
}

# 预览内容最大字节数
MAX_PREVIEW_BYTES = 10000


class WorkspaceManager:
    """统一工作空间管理器。

    用法:
        provider = create_sandbox(config)
        await provider.initialize(session_id, workdir)
        ws = WorkspaceManager(provider, workdir)
        tree = await ws.list_tree()
        content = await ws.preview_file("output.csv")
    """

    def __init__(self, provider: SandboxProvider, workdir: str):
        self._provider = provider
        self._workdir = workdir

    async def list_tree(self, path: str = ".", max_depth: int = 3) -> List[FileInfo]:
        """递归列出工作空间文件树。

        Args:
            path: 起始相对路径。
            max_depth: 最大递归深度。

        Returns:
            扁平化的 FileInfo 列表（含子目录内容）。
        """
        return await self._walk(path, current_depth=0, max_depth=max_depth)

    async def _walk(self, path: str, current_depth: int, max_depth: int) -> List[FileInfo]:
        if current_depth >= max_depth:
            return []
        entries = await self._provider.list_files(path)
        result = list(entries)
        for entry in entries:
            if entry.is_directory:
                children = await self._walk(entry.path, current_depth + 1, max_depth)
                result.extend(children)
        return result

    async def preview_file(self, rel_path: str, max_bytes: int = MAX_PREVIEW_BYTES) -> Optional[str]:
        """预览文件内容（仅文本文件）。

        Args:
            rel_path: 相对于 workdir 的路径。
            max_bytes: 最大读取字节数。

        Returns:
            文件内容字符串，非文本文件或不存在返回 None。
        """
        ext = os.path.splitext(rel_path)[1].lower()
        if ext not in TEXT_EXTENSIONS:
            return None

        abs_path = os.path.join(self._workdir, rel_path)
        try:
            with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_bytes)
            if len(content) >= max_bytes:
                content += "\n... (截断)"
            return content
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            return None

    async def file_info(self, rel_path: str) -> Optional[FileInfo]:
        """查询单个文件信息。"""
        parent = os.path.dirname(rel_path) or "."
        entries = await self._provider.list_files(parent)
        for entry in entries:
            if entry.path == rel_path or entry.name == os.path.basename(rel_path):
                return entry
        return None

    async def summary(self, path: str = ".") -> Dict:
        """工作空间摘要统计。

        Returns:
            {"total_files": int, "total_dirs": int, "total_size": int, "files": [...]}
        """
        all_entries = await self.list_tree(path)
        files = [e for e in all_entries if not e.is_directory]
        dirs = [e for e in all_entries if e.is_directory]
        return {
            "total_files": len(files),
            "total_dirs": len(dirs),
            "total_size": sum(f.size for f in files),
            "files": [
                {"path": f.path, "name": f.name, "size": f.size}
                for f in files
            ],
        }
