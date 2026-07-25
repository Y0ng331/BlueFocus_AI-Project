"""
CodeExecutor — 代码执行门面。

委托给 sandbox 包的 SandboxProvider 执行。
门面只做调度，provider 特有逻辑由各实现类自行处理。

无状态设计：每次调用创建 provider 实例，通过 ctx 中的 sandbox_id
（来自 ADK session.state）reconnect 已有沙箱，用完 close 释放连接。
E2B provider 的 close() 不销毁沙箱，只续期 TTL 并释放本地连接，
下次调用通过 sandbox_id 重新 connect。
"""
import logging
import os
from typing import Any, Callable, Dict, Optional

from src.sandbox import SandboxConfig, SandboxResult, create_sandbox
from src.common.constants import STATE_KEY_E2B_SANDBOX_ID

logger = logging.getLogger("avp_agent_service")


def _extract_ctx(ctx: Optional[Any]) -> tuple[str, str, dict]:
    """从 CCToolCallCtx 提取公共参数，返回 (session_id, workdir, kwargs)。"""
    if ctx is None:
        return "default", os.getcwd(), {}
    session_id = ctx.session_id or "default"
    workdir = ctx.session_cwd or os.getcwd()
    kwargs = {}
    sandbox_id = ctx.get(STATE_KEY_E2B_SANDBOX_ID, "")
    if sandbox_id:
        kwargs["sandbox_id"] = sandbox_id
    return session_id, workdir, kwargs


def _write_back_ctx(ctx: Optional[Any], provider) -> None:
    """将 provider 的运行时状态写回 ctx（如 sandbox_id），持久化到 ADK session.state。"""
    if ctx is None:
        return
    if hasattr(provider, 'sandbox_id') and provider.sandbox_id:
        ctx.set(STATE_KEY_E2B_SANDBOX_ID, provider.sandbox_id)


async def _create_provider(session_id: str, workdir: str, init_kwargs: dict):
    """每次调用创建新的 provider 实例，通过 sandbox_id reconnect 已有沙箱。"""
    config = SandboxConfig.from_conf()
    provider = create_sandbox(config)
    await provider.initialize(session_id, workdir, **init_kwargs)
    return provider


async def execute_python_script(
    script_path: str,
    tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
    ctx: Optional[Any] = None,
    script_args: Optional[list[str]] = None,
) -> Dict[str, Any]:
    """
    在沙箱中执行指定 Python 脚本，支持 call_tool() 文件 RPC。

    Args:
        script_path: 脚本绝对路径
        tool_dispatcher: 工具分发函数
        ctx: CCToolCallCtx 上下文
        script_args: 传递给脚本的命令行参数列表（可选，设置到 sys.argv[1:]）
    """
    session_id, workdir, init_kwargs = _extract_ctx(ctx)
    if not workdir or workdir == os.getcwd():
        workdir = os.path.dirname(script_path) or workdir

    provider = None
    try:
        provider = await _create_provider(session_id, workdir, init_kwargs)
        result: SandboxResult = await provider.execute_script(
            script_path, tool_dispatcher, script_args=script_args,
        )
        _write_back_ctx(ctx, provider)
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "success": result.success,
        }
    except Exception as e:
        logger.error(f"[CodeExecutor] execute_python_script error: {e}")
        return {"stdout": "", "stderr": str(e), "exit_code": -1, "success": False}
    finally:
        if provider:
            try:
                await provider.close()
            except Exception as e:
                logger.warning(f"[CodeExecutor] close provider error: {e}")


async def execute_sandbox_command(
    command: str,
    ctx: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    在沙箱中执行 shell 命令（sandbox_bash 的底层实现）。
    """
    session_id, workdir, init_kwargs = _extract_ctx(ctx)

    provider = None
    try:
        provider = await _create_provider(session_id, workdir, init_kwargs)

        # 安全校验（委托给 provider，不同后端策略不同）
        error = provider.check_command_safety(command)
        if error:
            logger.warning(f"[CodeExecutor] bash 安全策略拒绝: {error}")
            return {"stdout": "", "stderr": error, "exit_code": -1, "success": False}

        result: SandboxResult = await provider.execute_command(command)
        _write_back_ctx(ctx, provider)
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.exit_code,
            "success": result.success,
        }
    except Exception as e:
        logger.error(f"[CodeExecutor] execute_sandbox_command error: {e}")
        return {"stdout": "", "stderr": str(e), "exit_code": -1, "success": False}
    finally:
        if provider:
            try:
                await provider.close()
            except Exception as e:
                logger.warning(f"[CodeExecutor] close provider error: {e}")
