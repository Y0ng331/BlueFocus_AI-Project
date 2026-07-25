"""E2BSandboxProvider — E2B 云端沙箱实现。

E2B 与 local/docker 的关键区别：
  - 文件系统是远程的，不能通过 bind-mount 共享
  - 需要显式的文件上传/下载来同步 session workdir
  - call_tool RPC 通过 E2B File API 轮询实现（脚本侧写本地文件，宿主通过 API 读取）

文件同步策略：
  1. initialize 时将 session workdir 下的文件 upload 到 E2B（路径与宿主一致）
  2. initialize 时安装 _file_hash.py 脚本到沙箱 /usr/local/bin/
  3. execute_script 前同步增量文件（基于 MD5 hash 比对）
  4. execute_script 后 trigger_file_hash_scan → 增量 download
  5. close 时做最终全量同步
"""
import asyncio
import json
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional

from ..base import SandboxProvider, FILE_HASH_SCRIPT
from ..config import SandboxConfig, SandboxResult, FileInfo, compute_file_hash
from src.tools.safe_code_check import full_safe_code_check

logger = logging.getLogger("avp_agent_service")

# E2B SDK 的 HTTP 日志太吵（每次 API 调用都打 INFO），降为 WARNING
logging.getLogger("e2b").setLevel(logging.WARNING)
logging.getLogger("e2b.api").setLevel(logging.WARNING)
logging.getLogger("e2b.api.client_async").setLevel(logging.WARNING)

# 固定路径（与工作目录无关）
_HASH_SCRIPT_PATH = "/usr/local/bin/_file_hash.py"

# 复用 local_provider 的路径和 preamble 构建函数
from .local_provider import _CALL_TOOL_RUNTIME_PATH, _build_preamble


class E2BSandboxProvider(SandboxProvider):
    """E2B 云端沙箱。

    使用 E2B AsyncSandbox API：
      - sandbox.files.* 进行文件操作
      - sandbox.commands.run() 执行命令
      - File RPC: 脚本在沙箱内写 {workdir}/_rpc/tool_request_*.json，
        宿主通过 sandbox.files API 轮询并分发
    """

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._sandbox = None  # AsyncSandbox 实例
        self._sandbox_id: str = ""
        self._session_id: str = ""
        self._workdir: str = ""  # 宿主端 session workdir（用于文件同步）
        self._last_hash_snapshot: Dict[str, str] = {}  # {rel_path: md5}
        # 沙箱内路径：按宿主 workdir 映射，在 initialize 中设置
        self._workspace: str = ""
        self._rpc_dir: str = ""
        self._exec_dir: str = ""

    def check_command_safety(self, command: str) -> Optional[str]:
        """E2B 沙箱安全检查（宽松：仅通用规则，允许包管理等操作）。"""
        from src.tools.safe_bash_check import check_sandbox
        return check_sandbox(command)

    @property
    def sandbox_id(self) -> str:
        return self._sandbox_id

    async def initialize(self, session_id: str, workdir: str, **kwargs) -> None:
        self._session_id = session_id
        self._workdir = workdir
        os.makedirs(workdir, exist_ok=True)

        # 沙箱内路径与宿主 workdir 保持一致（CC 用绝对路径生成命令）
        self._workspace = workdir
        self._rpc_dir = os.path.join(workdir, "_rpc")
        self._exec_dir = os.path.join(workdir, "_exec")

        try:
            from e2b import AsyncSandbox
        except ImportError:
            raise RuntimeError(
                "E2B SDK 未安装。请运行: pip install e2b\n"
                "并配置环境变量 E2B_API_KEY 或在 config.conf [claude_sandbox] 中设置 e2b_api_key"
            )

        # 尝试重连已有沙箱，或创建新实例
        api_key = self.config.e2b_api_key or None
        existing_sandbox_id = kwargs.get("sandbox_id", "")
        connected = False

        if existing_sandbox_id:
            try:
                connect_kwargs = {"sandbox_id": existing_sandbox_id}
                if api_key:
                    connect_kwargs["api_key"] = api_key
                self._sandbox = await AsyncSandbox.connect(**connect_kwargs)
                self._sandbox_id = self._sandbox.sandbox_id
                logger.info(f"[E2BSandbox] 重连沙箱 {self._sandbox_id}")

                # 重连成功，续期 + 恢复哈希快照 + 增量同步
                try:
                    await self._sandbox.set_timeout(self.config.e2b_sandbox_ttl)
                except Exception as e:
                    logger.warning(f"[E2BSandbox] 重连续期失败（不影响使用）: {e}")
                self._last_hash_snapshot = await self._remote_hash_snapshot()
                await self._sync_to_sandbox()
                connected = True
            except Exception as e:
                logger.warning(f"[E2BSandbox] 重连 {existing_sandbox_id} 失败，创建新沙箱: {e}")
                self._sandbox = None

        if not connected:
            await self._create_new_sandbox(api_key)

    async def _create_new_sandbox(self, api_key: str | None) -> None:
        """创建新的 E2B 沙箱实例并完成初始化。"""
        from e2b import AsyncSandbox

        create_kwargs = {
            "template": self.config.e2b_template,
            "timeout": self.config.e2b_sandbox_ttl,
        }
        if api_key:
            create_kwargs["api_key"] = api_key

        self._sandbox = await AsyncSandbox.create(**create_kwargs)
        self._sandbox_id = self._sandbox.sandbox_id
        logger.info(f"[E2BSandbox] 创建沙箱 {self._sandbox_id}, template={self.config.e2b_template}")

        # 初始化沙箱目录（在 E2B 中创建与宿主相同的路径）
        await self._sandbox.files.make_dir(self._workspace)
        await self._sandbox.files.make_dir(self._rpc_dir)
        await self._sandbox.files.make_dir(self._exec_dir)

        # 安装哈希扫描脚本
        await self.install_hash_script()

        # 初始文件同步
        sync_result = await self._sync_to_sandbox()
        logger.info(f"[E2BSandbox] 初始同步: {sync_result}")

        # 记录初始快照
        self._last_hash_snapshot = await self._remote_hash_snapshot()

    async def _ensure_sandbox(self) -> bool:
        """确保沙箱可用。如果已过期/失联，自动重建。返回 True 表示可用。"""
        if not self._sandbox:
            return False
        try:
            # 轻量探活：执行一个空命令
            await self._sandbox.commands.run("true", timeout=10)
            return True
        except Exception as e:
            logger.warning(f"[E2BSandbox] 沙箱 {self._sandbox_id} 不可用({e})，自动重建")
            self._sandbox = None
            try:
                api_key = self.config.e2b_api_key or None
                await self._create_new_sandbox(api_key)
                return True
            except Exception as e2:
                logger.error(f"[E2BSandbox] 重建沙箱失败: {e2}")
                return False

    async def execute_script(
        self,
        script_path: str,
        tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
        script_args: list[str] | None = None,
    ) -> SandboxResult:
        if not await self._ensure_sandbox():
            return SandboxResult.error("沙箱未初始化且无法自动重建")

        # 读取脚本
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

        # 增量同步文件到沙箱
        await self._sync_to_sandbox()

        start_time = time.monotonic()

        try:
            # 清理 RPC 目录残留（必须在写入 call_tool_runtime.py 之前）
            await self._cleanup_rpc_dir()

            # 复制 call_tool 运行时到沙箱 rpc_dir
            with open(_CALL_TOOL_RUNTIME_PATH, "r", encoding="utf-8") as f:
                runtime_code = f.read()
            await self._sandbox.files.write(f"{self._rpc_dir}/call_tool_runtime.py", runtime_code)

            # 注入 preamble（builtins 全局注入 + os.chdir 锁定工作目录）
            preamble = _build_preamble(self._workspace, script_args)
            final_code = preamble + code

            # 写入执行脚本到沙箱
            await self._sandbox.files.write(f"{self._exec_dir}/main.py", final_code)

            # 后台启动脚本执行
            cmd = (
                f'cd {self._workspace} && '
                f'_CODE_EXEC_WORKDIR={self._rpc_dir} '
                f'PYTHONIOENCODING=utf-8 '
                f'python3 {self._exec_dir}/main.py'
            )

            stop_event = asyncio.Event()
            collected_stdout = []
            collected_stderr = []

            # stdout/stderr 回调
            def on_stdout(data: str):
                collected_stdout.append(data)

            def on_stderr(data: str):
                collected_stderr.append(data)

            # 启动进程（background 模式）
            process = await self._sandbox.commands.run(
                cmd,
                background=True,
                on_stdout=on_stdout,
                on_stderr=on_stderr,
            )

            # RPC watcher 协程
            async def _watch_rpc():
                while not stop_event.is_set():
                    try:
                        await self._poll_and_dispatch_rpc(tool_dispatcher)
                    except Exception as e:
                        logger.warning(f"[E2BSandbox] RPC watcher error: {e}")
                    await asyncio.sleep(1.5)  # E2B 远程 API 单次往返 ~500ms，间隔设 1.5s

            watcher_task = asyncio.create_task(_watch_rpc())

            try:
                # 等待进程结束
                result = await asyncio.wait_for(
                    self._wait_process(process),
                    timeout=self.config.timeout,
                )
            except asyncio.TimeoutError:
                try:
                    await process.kill()
                except Exception:
                    pass
                stop_event.set()
                watcher_task.cancel()
                return SandboxResult.timeout(self.config.timeout)

            # 最后一轮 RPC 处理
            await asyncio.sleep(0.3)
            stop_event.set()
            watcher_task.cancel()
            try:
                await watcher_task
            except asyncio.CancelledError:
                pass

            duration_ms = int((time.monotonic() - start_time) * 1000)

            stdout_str = "".join(collected_stdout).strip()
            stderr_str = "".join(collected_stderr).strip()
            exit_code = result.exit_code if result else -1

            # 修正行号偏移
            if stderr_str:
                offset = preamble.count('\n')
                stderr_str = self.fix_traceback_lineno(
                    stderr_str,
                    offset=offset,
                    exec_filename="main.py",
                    original_filename=os.path.basename(script_path),
                )

            # 截断输出
            max_len = self.config.max_output_len
            if len(stdout_str) > max_len:
                stdout_str = stdout_str[:max_len] + f"\n... (截断，共 {len(stdout_str)} 字符)"
            if len(stderr_str) > max_len:
                stderr_str = stderr_str[:max_len] + f"\n... (截断，共 {len(stderr_str)} 字符)"

            # 同步产出文件回宿主
            changed = await self.trigger_file_hash_scan()
            if changed:
                for f in changed:
                    remote_path = f"{self._workspace}/{f['path']}"
                    local_path = os.path.join(self._workdir, f["path"])
                    await self.download_file(remote_path, local_path)
                logger.info(f"[E2BSandbox] 同步 {len(changed)} 个产出文件")

            return SandboxResult(
                stdout=stdout_str,
                stderr=stderr_str,
                exit_code=exit_code,
                success=exit_code == 0,
                duration_ms=duration_ms,
            )

        except Exception as e:
            duration_ms = int((time.monotonic() - start_time) * 1000)
            logger.error(f"[E2BSandbox] execute_script error: {e}")
            return SandboxResult(
                stdout="", stderr=str(e), exit_code=-1, success=False,
                duration_ms=duration_ms,
            )

    async def execute_command(self, command: str) -> SandboxResult:
        if not await self._ensure_sandbox():
            return SandboxResult.error("沙箱未初始化且无法自动重建")
        try:
            start_time = time.monotonic()
            result = await self._sandbox.commands.run(
                command,
                cwd=self._workspace,
                timeout=self.config.timeout,
            )
            duration_ms = int((time.monotonic() - start_time) * 1000)

            stdout = result.stdout or ""
            stderr = result.stderr or ""

            # 同步产出文件
            changed = await self.trigger_file_hash_scan()
            if changed:
                for f in changed:
                    await self.download_file(
                        f"{self._workspace}/{f['path']}",
                        os.path.join(self._workdir, f["path"]),
                    )

            return SandboxResult(
                stdout=stdout.strip(),
                stderr=stderr.strip(),
                exit_code=result.exit_code,
                success=result.exit_code == 0,
                duration_ms=duration_ms,
            )
        except asyncio.TimeoutError:
            return SandboxResult.timeout(self.config.timeout)
        except Exception as e:
            return SandboxResult.error(str(e))

    async def list_files(self, path: str = ".") -> List[FileInfo]:
        if not self._sandbox:
            return []
        try:
            sandbox_path = f"{self._workspace}/{path}" if path != "." else self._workspace
            entries = await self._sandbox.files.list(sandbox_path)
            files = []
            for entry in entries:
                rel_path = entry.path.replace(self._workspace + "/", "", 1) if entry.path.startswith(self._workspace) else entry.name
                is_dir = entry.type.value == "dir"  # FileType enum
                files.append(FileInfo(
                    path=rel_path,
                    name=entry.name,
                    is_directory=is_dir,
                    size=0,
                    hash="",
                    modified_at=0.0,
                ))
            return files
        except Exception as e:
            logger.warning(f"[E2BSandbox] list_files error: {e}")
            return []

    async def upload_file(self, local_path: str, sandbox_path: str) -> bool:
        if not self._sandbox:
            return False
        try:
            with open(local_path, "rb") as f:
                content = f.read()
            # 确保目标目录存在
            parent_dir = os.path.dirname(sandbox_path)
            if parent_dir and parent_dir != "/":
                try:
                    await self._sandbox.files.make_dir(parent_dir)
                except Exception:
                    pass  # 目录可能已存在
            await self._sandbox.files.write(sandbox_path, content)
            return True
        except Exception as e:
            logger.warning(f"[E2BSandbox] upload_file error: {local_path} → {sandbox_path}: {e}")
            return False

    async def download_file(self, sandbox_path: str, local_path: str) -> bool:
        if not self._sandbox:
            return False
        try:
            content = await self._sandbox.files.read(sandbox_path, format="bytes")
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            with open(local_path, "wb") as f:
                f.write(content)
            return True
        except Exception as e:
            logger.warning(f"[E2BSandbox] download_file error: {sandbox_path} → {local_path}: {e}")
            return False

    async def close(self) -> None:
        """释放引用但不销毁沙箱（E2B 沙箱跨 turn 复用，由 timeout 自动回收）。

        仅做最终文件同步 + 续期。如需显式销毁，调用 kill()。
        """
        if self._sandbox:
            try:
                await self._sync_from_sandbox()
            except Exception as e:
                logger.warning(f"[E2BSandbox] close sync error: {e}")
            # 续期：从当前时刻起重新计算 TTL
            try:
                await self._sandbox.set_timeout(self.config.e2b_sandbox_ttl)
                logger.info(
                    f"[E2BSandbox] close — 沙箱 {self._sandbox_id} 续期 {self.config.e2b_sandbox_ttl}s"
                )
            except Exception as e:
                logger.warning(f"[E2BSandbox] set_timeout error: {e}")
            # 不 kill — sandbox 保持运行，下次 turn 通过 sandbox_id 重连
            self._sandbox = None

    async def kill(self) -> None:
        """显式销毁 E2B 沙箱实例。"""
        if self._sandbox:
            try:
                await self._sync_from_sandbox()
            except Exception as e:
                logger.warning(f"[E2BSandbox] kill sync error: {e}")
            try:
                await self._sandbox.kill()
                logger.info(f"[E2BSandbox] 沙箱 {self._sandbox_id} 已销毁")
            except Exception as e:
                logger.warning(f"[E2BSandbox] kill error: {e}")
            self._sandbox = None

    async def is_alive(self) -> bool:
        if not self._sandbox:
            return False
        try:
            return self._sandbox.is_running()
        except Exception:
            return False

    # ── 文件哈希扫描 ──────────────────────────────────────────────────

    async def install_hash_script(self) -> None:
        """将 FILE_HASH_SCRIPT 写入沙箱 /usr/local/bin/_file_hash.py。"""
        if not self._sandbox:
            return
        await self._sandbox.files.write(_HASH_SCRIPT_PATH, FILE_HASH_SCRIPT)
        # 设置可执行权限
        await self._sandbox.commands.run(f"chmod +x {_HASH_SCRIPT_PATH}", timeout=10)
        logger.info(f"[E2BSandbox] install_hash_script → {_HASH_SCRIPT_PATH}")

    async def trigger_file_hash_scan(self) -> List[Dict[str, Any]]:
        """在沙箱内执行 _file_hash.py，返回变更文件列表（相对上次快照）。"""
        if not self._sandbox:
            return []
        try:
            result = await self._sandbox.commands.run(
                f"python3 {_HASH_SCRIPT_PATH} {self._workspace}",
                timeout=30,
            )
            if result.exit_code != 0:
                logger.warning(f"[E2BSandbox] hash scan failed: {result.stderr}")
                return []

            current_files = json.loads(result.stdout)
            current_map = {f["path"]: f["hash"] for f in current_files}

            # 过滤内部目录 (_rpc, _exec)
            changed = []
            for f in current_files:
                if f["path"].startswith("_rpc/") or f["path"].startswith("_exec/"):
                    continue
                old_hash = self._last_hash_snapshot.get(f["path"])
                if old_hash != f["hash"]:
                    changed.append(f)

            # 更新快照
            self._last_hash_snapshot = current_map
            logger.info(f"[E2BSandbox] hash scan: {len(changed)} changed, {len(current_files)} total")
            return changed

        except Exception as e:
            logger.warning(f"[E2BSandbox] trigger_file_hash_scan error: {e}")
            return []

    # ── RPC 轮询 ─────────────────────────────────────────────────────

    async def _poll_and_dispatch_rpc(
        self,
        tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
    ) -> None:
        """轮询沙箱 _rpc 目录，处理 tool_request 文件。"""
        try:
            entries = await self._sandbox.files.list(self._rpc_dir)
        except Exception:
            return

        for entry in entries:
            name = entry.name
            if not name.startswith("tool_request_") or not name.endswith(".json"):
                continue

            task_id = name.replace("tool_request_", "").replace(".json", "")
            req_path = f"{self._rpc_dir}/{name}"
            resp_path = f"{self._rpc_dir}/tool_response_{task_id}.json"

            try:
                # 读取请求
                req_content = await self._sandbox.files.read(req_path)
                request = json.loads(req_content)

                # 删除请求文件
                try:
                    await self._sandbox.files.remove(req_path)
                except Exception:
                    pass

                tool_name = request.get("tool_name", "")
                args = request.get("args", {})

                # 分发
                try:
                    result = tool_dispatcher(tool_name, args)
                    response = {"success": True, "result": result}
                except Exception as e:
                    logger.warning(f"[E2BSandbox] tool_dispatcher({tool_name}) error: {e}")
                    response = {"success": False, "error": str(e)}

                # 写回响应（E2B files.write 是原子操作，无需 .tmp + mv）
                resp_json = json.dumps(response, ensure_ascii=False, default=str)
                await self._sandbox.files.write(resp_path, resp_json)

            except Exception as e:
                logger.warning(f"[E2BSandbox] _poll_and_dispatch_rpc error for {name}: {e}")
                # 兜底：无论什么异常，都尝试写回错误响应，防止沙箱脚本永远等待
                try:
                    fallback = {"success": False, "error": f"RPC dispatch failed: {e}"}
                    await self._sandbox.files.write(
                        resp_path, json.dumps(fallback, ensure_ascii=False, default=str)
                    )
                except Exception as write_err:
                    logger.error(f"[E2BSandbox] 兜底写回响应也失败: {write_err}")

    async def _cleanup_rpc_dir(self) -> None:
        """清理 RPC 目录残留文件。"""
        try:
            entries = await self._sandbox.files.list(self._rpc_dir)
            for entry in entries:
                try:
                    await self._sandbox.files.remove(f"{self._rpc_dir}/{entry.name}")
                except Exception:
                    pass
        except Exception:
            pass

    async def _wait_process(self, process) -> Any:
        """等待 E2B background process 完成。"""
        return await process.wait()

    # ── 文件同步（hash 比对） ────────────────────────────────────────

    async def _sync_to_sandbox(self) -> Dict[str, int]:
        """将宿主 workdir 的文件增量同步到 E2B 沙箱。

        基于 MD5 hash 比对：
          - 新增/修改：上传到沙箱
          - 宿主删除：从沙箱中也删除
        返回 {"uploaded": N, "skipped": N, "deleted": N}。
        """
        local_files = self._scan_local_files()
        sandbox_map = self._last_hash_snapshot
        uploaded, skipped, deleted = 0, 0, 0

        # 上传新增/修改的文件
        for rel_path, local_hash in local_files.items():
            if sandbox_map.get(rel_path) == local_hash:
                skipped += 1
                continue
            local_abs = os.path.join(self._workdir, rel_path)
            sandbox_path = f"{self._workspace}/{rel_path}"
            if await self.upload_file(local_abs, sandbox_path):
                uploaded += 1
            else:
                logger.warning(f"[E2BSandbox] 上传失败: {rel_path}")

        # 删除沙箱中宿主已删除的文件（排除内部目录）
        for rel_path in sandbox_map:
            if rel_path.startswith("_rpc/") or rel_path.startswith("_exec/"):
                continue
            if rel_path not in local_files:
                try:
                    await self._sandbox.files.remove(f"{self._workspace}/{rel_path}")
                    deleted += 1
                except Exception:
                    pass

        return {"uploaded": uploaded, "skipped": skipped, "deleted": deleted}

    async def _sync_from_sandbox(self) -> Dict[str, int]:
        """将 E2B 沙箱中的文件增量同步到宿主 workdir。

        基于 hash scan：
          - 新增/修改：下载到宿主
          - 沙箱删除：从宿主也删除
        返回 {"downloaded": N, "deleted": N}。
        """
        # 获取当前沙箱文件快照
        if not self._sandbox:
            return {"downloaded": 0, "deleted": 0}

        try:
            result = await self._sandbox.commands.run(
                f"python3 {_HASH_SCRIPT_PATH} {self._workspace}",
                timeout=30,
            )
            if result.exit_code != 0:
                return {"downloaded": 0, "deleted": 0}
            current_files = json.loads(result.stdout)
        except Exception:
            return {"downloaded": 0, "deleted": 0}

        current_map = {f["path"]: f["hash"] for f in current_files}
        local_files = self._scan_local_files()
        downloaded, deleted = 0, 0

        # 下载新增/修改的文件
        for f in current_files:
            rel_path = f["path"]
            if rel_path.startswith("_rpc/") or rel_path.startswith("_exec/"):
                continue
            local_hash = local_files.get(rel_path)
            if local_hash == f["hash"]:
                continue
            local_abs = os.path.join(self._workdir, rel_path)
            if await self.download_file(f"{self._workspace}/{rel_path}", local_abs):
                downloaded += 1

        # 删除宿主中沙箱已删除的文件
        sandbox_paths = {f["path"] for f in current_files
                         if not f["path"].startswith("_rpc/") and not f["path"].startswith("_exec/")}
        for rel_path in local_files:
            if rel_path not in sandbox_paths:
                local_abs = os.path.join(self._workdir, rel_path)
                try:
                    os.remove(local_abs)
                    deleted += 1
                except Exception:
                    pass

        # 更新快照
        self._last_hash_snapshot = current_map
        return {"downloaded": downloaded, "deleted": deleted}

    async def _remote_hash_snapshot(self) -> Dict[str, str]:
        """获取沙箱内当前文件哈希快照。"""
        if not self._sandbox:
            return {}
        try:
            result = await self._sandbox.commands.run(
                f"python3 {_HASH_SCRIPT_PATH} {self._workspace}",
                timeout=30,
            )
            if result.exit_code != 0:
                return {}
            files = json.loads(result.stdout)
            return {f["path"]: f["hash"] for f in files}
        except Exception:
            return {}

    def _scan_local_files(self) -> Dict[str, str]:
        """扫描宿主 workdir，返回 {relative_path: md5_hash}。

        跳过隐藏文件/目录，但保留 .claude/skills/ 下的技能文件（需要同步到沙箱）。
        """
        result = {}
        if not os.path.isdir(self._workdir):
            return result
        for root, dirs, files in os.walk(self._workdir):
            rel_root = os.path.relpath(root, self._workdir)
            # 在目录层面裁剪：跳过隐藏目录，但保留 .claude
            dirs[:] = [
                d for d in dirs
                if not d.startswith(".") or (rel_root == "." and d == ".claude")
                or (rel_root == ".claude")  # .claude 下所有子目录保留
                or rel_root.startswith(".claude" + os.sep)
            ]
            for name in files:
                abs_path = os.path.join(root, name)
                rel_path = os.path.relpath(abs_path, self._workdir)
                # 跳过隐藏文件（但 .claude/ 下的文件放行）
                if not rel_path.startswith(".claude" + os.sep):
                    if rel_path.startswith(".") or "/." in rel_path:
                        continue
                result[rel_path] = compute_file_hash(abs_path)
        return result
