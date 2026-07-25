"""
Claude CLI 子进程管理 — PID 文件、进程树 kill。

从 claude_agent.py 独立出来，职责单一：管理 Claude SDK 启动的 CLI 子进程生命周期。
"""
import logging
import os

from claude_agent_sdk import ClaudeSDKClient

logger = logging.getLogger("avp_agent_service")


def get_cli_pid(client: ClaudeSDKClient) -> int | None:
    """从 SDK client 内部获取 Claude CLI 子进程 PID。"""
    try:
        transport = client._transport
        if transport and hasattr(transport, '_process') and transport._process:
            return transport._process.pid
    except Exception:
        pass
    return None


def write_pid_file(session_cwd: str, pid: int) -> str:
    """将 CLI PID 写入 session 工作目录。"""
    pid_file = os.path.join(session_cwd, ".claude_agent.pid")
    try:
        with open(pid_file, "w") as f:
            f.write(str(pid))
        return pid_file
    except Exception as e:
        logger.warning(f"[ClaudeSubAgent] 写入 PID 文件失败: {e}")
        return ""


def cleanup_pid_file(session_cwd: str) -> None:
    """清理 PID 文件。"""
    pid_file = os.path.join(session_cwd, ".claude_agent.pid")
    try:
        if os.path.exists(pid_file):
            os.remove(pid_file)
    except Exception:
        pass


def kill_process_tree(pid: int) -> None:
    """递归 kill 进程及其所有子进程。"""
    try:
        import psutil
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        # 先 kill 子进程，再 kill 父进程
        for child in children:
            try:
                child.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        try:
            parent.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        # 等待进程退出
        psutil.wait_procs(children + [parent], timeout=5)
        logger.info(f"[ClaudeSubAgent] 已 kill 进程树 pid={pid}, children={len(children)}")
    except ImportError:
        # psutil 未安装，fallback 到 os.kill
        logger.warning("[ClaudeSubAgent] psutil 未安装，尝试 os.kill")
        try:
            import signal
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    except Exception as e:
        logger.warning(f"[ClaudeSubAgent] kill 进程树失败 pid={pid}: {e}")
