"""LocalSandboxProvider — 宿主机子进程执行（当前实现）。

文件 RPC: 子进程通过 tool_request/response JSON 文件与宿主通信。
工作空间: 直接使用宿主文件系统，无需文件同步。
"""
import asyncio
import glob
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List

from ..base import SandboxProvider
from ..config import SandboxConfig, SandboxResult, FileInfo, compute_file_hash
from src.tools.safe_code_check import full_safe_code_check

logger = logging.getLogger("avp_agent_service")

# call_tool 运行时文件路径（与本模块同级目录的上层: src/sandbox/call_tool_runtime.py）
_CALL_TOOL_RUNTIME_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "call_tool_runtime.py",
)


def _build_preamble(workdir: str, script_args: list[str] | None = None) -> str:
    """构建注入到用户脚本头部的 preamble 代码。

    功能:
      1. 将 rpc_dir 加入 sys.path，使 call_tool_runtime 可被 import
      2. 通过 builtins 注入 call_tool，所有嵌套 import 的模块均可直接调用
      3. os.chdir 锁定工作目录，防止越权访问
      4. 设置 sys.argv（支持脚本接收命令行参数）
    """
    argv_line = ""
    if script_args:
        # sys.argv[0] 由外层设置为脚本路径，这里只追加额外参数
        argv_line = f"_sys.argv = _sys.argv[:1] + {script_args!r}\n"
    return (
        "import sys as _sys, os as _os, builtins as _builtins\n"
        '_sys.path.insert(0, _os.environ["_CODE_EXEC_WORKDIR"])\n'
        "from call_tool_runtime import call_tool\n"
        "_builtins.call_tool = call_tool\n"
        f"_os.chdir({workdir!r})\n"
        f"{argv_line}"
        "del _sys, _os, _builtins\n"
    )


class LocalSandboxProvider(SandboxProvider):
    """宿主机子进程沙箱。"""

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._session_id: str = ""
        self._workdir: str = ""       # session 工作目录
        self._rpc_dir: str = ""       # 文件 RPC 临时目录
        self._alive = False

    async def initialize(self, session_id: str, workdir: str, **kwargs) -> None:
        self._session_id = session_id
        self._workdir = workdir
        os.makedirs(workdir, exist_ok=True)
        self._alive = True

    async def execute_script(
        self,
        script_path: str,
        tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
        script_args: list[str] | None = None,
    ) -> SandboxResult:
        if not os.path.isfile(script_path):
            return SandboxResult.error(f"脚本文件不存在: {script_path}")

        try:
            with open(script_path, "r", encoding="utf-8") as f:
                code = f.read()
        except Exception as e:
            return SandboxResult.error(f"读取脚本失败: {e}")

        # 安全校验
        error = await full_safe_code_check(code)
        if error:
            return SandboxResult.error(error)

        # 创建 RPC 临时目录
        rpc_dir = tempfile.mkdtemp(prefix="code_exec_")
        self._rpc_dir = rpc_dir
        exec_file = os.path.join(rpc_dir, "main.py")

        start_time = time.monotonic()
        try:
            # 复制 call_tool 运行时到 rpc_dir（使所有脚本可 import）
            shutil.copy2(_CALL_TOOL_RUNTIME_PATH, os.path.join(rpc_dir, "call_tool_runtime.py"))

            # 注入 preamble（builtins 全局注入 + os.chdir 锁定工作目录）
            preamble = _build_preamble(self._workdir, script_args)
            final_code = preamble + code

            with open(exec_file, "w", encoding="utf-8") as f:
                f.write(final_code)

            env = os.environ.copy()
            env["_CODE_EXEC_WORKDIR"] = rpc_dir
            env["PYTHONIOENCODING"] = "utf-8"

            process = await asyncio.create_subprocess_exec(
                sys.executable, exec_file,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._workdir,  # 工作目录是 session 目录
                env=env,
            )

            stop_event = asyncio.Event()

            async def _watch_tool_requests():
                while not stop_event.is_set():
                    try:
                        pattern = os.path.join(rpc_dir, "tool_request_*.json")
                        request_files = glob.glob(pattern)
                        tasks = []
                        for req_file in request_files:
                            tasks.append(_handle_rpc_request(req_file, tool_dispatcher, rpc_dir))
                        if tasks:
                            await asyncio.gather(*tasks, return_exceptions=True)
                    except Exception as e:
                        logger.warning(f"[LocalSandbox] watcher error: {e}")
                    await asyncio.sleep(0.05)

            watcher_task = asyncio.create_task(_watch_tool_requests())

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(), timeout=self.config.timeout,
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                stop_event.set()
                watcher_task.cancel()
                return SandboxResult.timeout(self.config.timeout)

            await asyncio.sleep(0.2)
            stop_event.set()
            watcher_task.cancel()
            try:
                await watcher_task
            except asyncio.CancelledError:
                pass

            duration_ms = int((time.monotonic() - start_time) * 1000)
            stdout_str = stdout.decode("utf-8", errors="replace").strip()
            stderr_str = stderr.decode("utf-8", errors="replace").strip()

            # 修正因 preamble 注入导致的 traceback 行号偏移
            if stderr_str:
                offset = preamble.count('\n')
                stderr_str = self.fix_traceback_lineno(
                    stderr_str,
                    offset=offset,
                    exec_filename="main.py",
                    original_filename=os.path.basename(script_path),
                )

            max_len = self.config.max_output_len
            if len(stdout_str) > max_len:
                stdout_str = stdout_str[:max_len] + f"\n... (截断，共 {len(stdout_str)} 字符)"
            if len(stderr_str) > max_len:
                stderr_str = stderr_str[:max_len] + f"\n... (截断，共 {len(stderr_str)} 字符)"

            return SandboxResult(
                stdout=stdout_str,
                stderr=stderr_str,
                exit_code=process.returncode,
                success=process.returncode == 0,
                duration_ms=duration_ms,
            )
        finally:
            try:
                shutil.rmtree(rpc_dir, ignore_errors=True)
            except Exception:
                pass

    async def execute_command(self, command: str) -> SandboxResult:
        try:
            process = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self._workdir,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=self.config.timeout,
            )
            return SandboxResult(
                stdout=stdout.decode("utf-8", errors="replace").strip(),
                stderr=stderr.decode("utf-8", errors="replace").strip(),
                exit_code=process.returncode,
                success=process.returncode == 0,
            )
        except asyncio.TimeoutError:
            return SandboxResult.timeout(self.config.timeout)
        except Exception as e:
            return SandboxResult.error(str(e))

    async def list_files(self, path: str = ".") -> List[FileInfo]:
        target = os.path.join(self._workdir, path) if path != "." else self._workdir
        if not os.path.isdir(target):
            return []
        files = []
        for entry in os.scandir(target):
            rel = os.path.relpath(entry.path, self._workdir)
            stat = entry.stat()
            fi = FileInfo(
                path=rel,
                name=entry.name,
                is_directory=entry.is_dir(),
                size=stat.st_size if not entry.is_dir() else 0,
                hash=compute_file_hash(entry.path) if not entry.is_dir() else "",
                modified_at=stat.st_mtime,
            )
            files.append(fi)
        return sorted(files, key=lambda f: f.modified_at, reverse=True)

    async def upload_file(self, local_path: str, sandbox_path: str) -> bool:
        # local 后端共享文件系统，无需同步
        return True

    async def download_file(self, sandbox_path: str, local_path: str) -> bool:
        # local 后端共享文件系统，无需同步
        return True

    async def close(self) -> None:
        self._alive = False

    async def is_alive(self) -> bool:
        return self._alive


async def _handle_rpc_request(
    req_file: str,
    tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
    rpc_dir: str,
) -> None:
    """处理单个 tool_request 文件。"""
    # 从文件名提取 task_id，用于兜底写错误响应
    basename = os.path.basename(req_file)
    task_id = basename.replace("tool_request_", "").replace(".json", "")
    resp_file = os.path.join(rpc_dir, f"tool_response_{task_id}.json")

    try:
        with open(req_file, "r") as f:
            request = json.load(f)
        os.remove(req_file)
    except (json.JSONDecodeError, FileNotFoundError, OSError) as e:
        # 请求文件读取失败，写回错误响应防止沙箱脚本永远等待
        try:
            fallback = {"success": False, "error": f"RPC request read failed: {e}"}
            tmp = resp_file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(fallback, f, ensure_ascii=False, default=str)
            os.rename(tmp, resp_file)
        except Exception:
            pass
        return

    task_id = request.get("task_id", task_id)
    tool_name = request.get("tool_name", "")
    args = request.get("args", {})
    resp_file = os.path.join(rpc_dir, f"tool_response_{task_id}.json")

    try:
        result = tool_dispatcher(tool_name, args)
        response = {"success": True, "result": result}
    except Exception as e:
        logger.warning(f"[LocalSandbox] tool_dispatcher({tool_name}) error: {e}")
        response = {"success": False, "error": str(e)}

    tmp = resp_file + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(response, f, ensure_ascii=False, default=str)
        os.rename(tmp, resp_file)
    except Exception as e:
        logger.error(f"[LocalSandbox] 写入响应失败: {e}")
        # 兜底：尝试直接写（跳过原子 rename）
        try:
            with open(resp_file, "w") as f:
                json.dump({"success": False, "error": f"Response write failed: {e}"}, f)
        except Exception:
            pass
