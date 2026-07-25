"""
ClaudeSubAgent — 将 claude-agent-sdk 包装为 ADK LlmAgent。

继承 LlmAgent（而非 BaseAgent）以便 ADK 的 _is_transferable_across_agent_tree
检查通过 isinstance(agent, LlmAgent)，使 ClaudeSubAgent 能跨 turn "粘住"，
不会每轮回退到 root_agent 重新路由。

实际不走 LlmAgent 的 LLM flow，而是重写 _run_async_impl 走 Claude SDK 逻辑。

职责（KISS）：
  - 编排：构造 prompt、管理 SDK 客户端生命周期、中断监听、session 状态写回
  - 事件转换：委托给 Claude2AdkAdaptor，自身不处理任何 block 细节
  - 并发控制：通过 Redis SET 追踪活跃实例，超限拒绝并移交 root_agent
  - 进程管理：记录 CLI PID，中断时 kill 整个进程树

事件格式和 Claude SDK 协议细节见 claude_adaptor.py。
"""
import asyncio
import json
import logging
import os
from typing import AsyncGenerator, Optional

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    SystemMessage,
    UserMessage,
    CLINotFoundError,
    CLIConnectionError,
)
from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.events.event_actions import EventActions
from google.genai import types
from pydantic import Field

from .claude_adaptor import Claude2AdkAdaptor
from .cc_observer import CcObserver
from .cc_tool_config import get_base_tools, get_allowed_tools, get_disallowed_tools
from .security_guard import create_security_hooks
from .process_manager import get_cli_pid, write_pid_file, cleanup_pid_file, kill_process_tree
from .adk_cc_context import build_user_prompt
from src.common.tool_call_ctx import CCToolCallCtx
from src.common.constants import (
    STATE_KEY_CLAUDE_SESSION_ID,
    STATE_KEY_E2B_SANDBOX_ID,
    STATE_KEY_API_TRACKER,
)
from src.common.path_util import get_project_root, get_claude_settings_path, get_cc_session_dir
from .system_prompt import build_system_prompt
from src.observability.langfuse_setup import propagate_langfuse_attributes, flush_langfuse
from src.tools.blue_api_mcp_server import create_blue_api_mcp_server
from src.monitor import claude_monitor

logger = logging.getLogger("avp_agent_service")

from conf import cnf
_claude_cfg = cnf.dict.get("claude_model", {})
CLAUDE_MODEL = _claude_cfg.get("claude_sdk_default_model", "claude-sonnet-4-6").strip()
CLAUDE_MAX_CONCURRENT = int(_claude_cfg.get("claude_max_concurrent", 20))

DEFAULT_SYSTEM_PROMPT = build_system_prompt("")  # 兼容别名，供外部模块引用

# 兼容别名，供 skill_creator_agent 等外部模块引用
PROJECT_CWD = get_project_root()


def _get_builtin_skill_names() -> list[str]:
    """读取内置 skill 名称列表（模块加载时调用，仅文件系统操作）。"""
    try:
        from src.tools.blue_api_mcp_impl import list_available_skills
        return [s["name"] for s in list_available_skills(user_uid=None)]
    except Exception:
        return []


BUILTIN_SKILL_NAMES = _get_builtin_skill_names()

# Claude Code CLI settings 文件路径（项目级配置模板）
_settings_rel = _claude_cfg.get("claude_sdk_settings_file", "").strip()
CLAUDE_SETTINGS_FILE: Optional[str] = (
    get_claude_settings_path() if not _settings_rel
    else os.path.normpath(os.path.join(get_project_root(), _settings_rel))
)

_SESSION_DIR_BASE = get_cc_session_dir()

ROOT_AGENT_NAME = "avp_agent"


def _ensure_dir(path: str) -> str:
    """创建目录，若成功返回路径，否则返回空字符串。"""
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError as e:
        logger.warning(f"[ClaudeSubAgent] 无法创建目录 {path}: {e}")
        return ""


def _get_session_cwd(session_id: str) -> tuple[str, bool]:
    """为每个 ADK session 创建独立工作目录，避免并发 session 间文件冲突。
    首选配置路径，失败则 mkdtemp 兜底。
    同时将 claude_settings.json 写入 {cwd}/.claude/settings.json（项目级），
    使 CLI 通过 setting_sources=project 读取到 env 和 permissions。
    返回 (cwd_path, is_fallback)。"""
    import tempfile
    import shutil

    primary = os.path.join(_SESSION_DIR_BASE, session_id)
    result = _ensure_dir(primary)
    if not result:
        result = tempfile.mkdtemp(prefix=f"avp_cc_{session_id}_")
        logger.warning(f"[ClaudeSubAgent] 首选目录 {primary} 不可用，兜底: {result}")
        is_fallback = True
    else:
        is_fallback = False

    # 写入项目级 settings（仅首次创建时写入，已有则跳过）
    if CLAUDE_SETTINGS_FILE and os.path.isfile(CLAUDE_SETTINGS_FILE):
        project_settings = os.path.join(result, ".claude", "settings.json")
        if not os.path.isfile(project_settings):
            os.makedirs(os.path.dirname(project_settings), exist_ok=True)
            shutil.copy2(CLAUDE_SETTINGS_FILE, project_settings)

    return result, is_fallback


def _get_redis():
    try:
        from src.core.redis import redis_client
        return redis_client
    except Exception:
        return None


# _extract_session_history 已迁移至 adk_cc_context.py


def _get_avp_env(ctx: InvocationContext) -> dict[str, str]:
    """构建 Claude CLI 子进程环境变量。

    身份/业务上下文已通过 MCP session_context 注入，不再通过 env 暴露。
    Anthropic API 认证信息通过 claude_settings.json 的 env 字段注入。
    此处仅保留业务相关的环境变量。
    """
    env: dict[str, str] = {}

    try:
        from conf import cnf
        endpoint = cnf.dict.get("avp", {}).get("end_point", "")
        if endpoint:
            env["AVP_ENDPOINT"] = endpoint
    except Exception:
        pass

    return env



# _extract_user_query, _build_prompt 已迁移至 adk_cc_context.py
# 新入口：build_user_prompt（从 import 引入）
_build_user_prompt = build_user_prompt


class ClaudeSubAgent(LlmAgent):
    """
    ADK LlmAgent 包装，内部使用 claude-agent-sdk 启动 Claude Code 子进程。
    继承 LlmAgent 使 ADK 路由机制能跨 turn 保持在此 agent，不回退 root。
    重写 _run_async_impl，不走 LLM flow，走 Claude SDK 逻辑。
    事件转换全部委托给 Claude2AdkAdaptor，自身只负责生命周期和状态管理。
    """

    output_key: Optional[str] = Field(default=None)
    system_prompt: Optional[str] = Field(default=None, description="未使用，运行时由 _build_system_prompt(session_cwd) 动态生成")
    max_turns: int = Field(default=50)

    model_config = {"arbitrary_types_allowed": True}

    def _create_mcp_servers(self, tool_ctx: CCToolCallCtx, tracker_state: dict | None):
        """创建 MCP server 配置。子类可覆盖以注入额外 server。
        返回 (mcp_servers_dict, tracker)。"""
        mcp_server_config, tracker = create_blue_api_mcp_server(
            ctx=tool_ctx, tracker_state=tracker_state,
        )
        return {"blue-api": mcp_server_config}, tracker

    def _build_system_prompt(self, session_cwd: str) -> str:
        """构建注入工作空间路径的 system prompt。子类可覆盖以追加内容。"""
        return build_system_prompt(session_cwd)

    def _get_tool_config(self, is_local_sandbox: bool):
        """返回 (tools, allowed_tools, disallowed_tools)。子类可覆盖。"""
        return (
            get_base_tools(is_local_sandbox),
            get_allowed_tools(is_local_sandbox),
            get_disallowed_tools(PROJECT_CWD),
        )

    def _make_error_event(self, text: str, state_delta: dict | None = None) -> Event:
        kwargs: dict = {
            "author": self.name,
            "content": types.Content(role="model", parts=[types.Part(text=text)]),
            "turn_complete": True,
        }
        if state_delta:
            kwargs["actions"] = EventActions(state_delta=state_delta)
        return Event(**kwargs)

    def _make_transfer_event(self, target_agent: str) -> Event:
        """生成 agent 移交事件。"""
        return Event(
            author=self.name,
            content=types.Content(role="model", parts=[
                types.Part(function_call=types.FunctionCall(
                    name="transfer_to_agent",
                    args={"agent_name": target_agent},
                ))
            ]),
        )

    async def _consume_client_stream(
        self,
        client: ClaudeSDKClient,
        prompt: str,
        observer: CcObserver,
        ctx: InvocationContext,
        captured_session_id: Optional[str],
        stop_event: asyncio.Event,
        tracker=None,
        tool_ctx=None,
        cli_pid: int | None = None,
        session_cwd: str = "",
        resume_session_id: Optional[str] = None,
    ) -> AsyncGenerator[Event, None]:
        """发送 prompt 并消费 Claude SDK 消息流，yield ADK Event。"""
        monitor_task = asyncio.create_task(
            self._monitor_interrupt(ctx.session.id, client, stop_event, cli_pid)
        )
        # 定期续期 alive key
        alive_task = asyncio.create_task(
            self._refresh_alive_loop(ctx.session.id, stop_event)
        )
        try:
            await client.query(prompt)
            # 跨消息积累 ToolUseBlock 信息，供 UserMessage 中的 ToolResultBlock 查找
            tool_info_acc: dict[str, dict] = {}
            async for message in client.receive_response():
                if isinstance(message, SystemMessage):
                    if message.subtype == "init":
                        sid = message.data.get("session_id")
                        if sid:
                            captured_session_id = sid
                            logger.info(f"[ClaudeSubAgent] 捕获 claude_session_id={sid}")
                        # 强制规约：要求 resume 时，CC CLI 必须恢复原 session
                        if resume_session_id and sid != resume_session_id:
                            raise RuntimeError(
                                f"[ClaudeSubAgent] resume 一致性校验失败: "
                                f"期望恢复 session={resume_session_id}, "
                                f"CC CLI 实际返回 session={sid}。"
                                f"拒绝在新 session 上继续执行。"
                            )
                    elif message.subtype in ("task_started", "task_progress", "task_notification"):
                        # 任务进度消息 → thought event + thought_meta 推送前端
                        meta = {"type": "task_progress", "subtype": message.subtype}
                        meta.update(message.data or {})
                        progress_text = f"[任务进度] {message.subtype}\n<!--thought_meta:{json.dumps(meta, ensure_ascii=False)}-->"
                        yield Event(
                            author=self.name,
                            content=types.Content(role="model", parts=[
                                types.Part(text=progress_text, thought=True)
                            ]),
                            partial=True,
                        )

                elif isinstance(message, AssistantMessage):
                    observer.observe_assistant_message(message)
                    events, tool_info = Claude2AdkAdaptor.assistant_to_events(message, self.name)
                    tool_info_acc.update(tool_info)
                    for event in events:
                        yield event

                elif isinstance(message, UserMessage):
                    # UserMessage 包含工具执行结果 (ToolResultBlock)
                    # 转为 function_response 事件推送给前端
                    for event in Claude2AdkAdaptor.user_message_to_events(
                        message, self.name, tool_info_acc
                    ):
                        yield event

                elif isinstance(message, ResultMessage):
                    logger.info(
                        f"[ClaudeSubAgent] 完成 turns={message.num_turns} "
                        f"stop={message.stop_reason} error={message.is_error}"
                    )
                    is_interrupted = stop_event.is_set()
                    claude_monitor.on_call_end(
                        result_message=message,
                        session_id=ctx.session.id,
                        is_interrupted=is_interrupted,
                    )
                    await observer.observe_turn_end(message)
                    state_delta: dict = {}
                    if captured_session_id:
                        state_delta[STATE_KEY_CLAUDE_SESSION_ID] = captured_session_id
                    if self.output_key:
                        state_delta[self.output_key] = message.result or ""
                    state_delta[STATE_KEY_API_TRACKER] = tracker.to_state() if tracker else {}
                    # 持久化 E2B 沙箱 ID，供下次 turn 重连
                    e2b_sid = tool_ctx.get(STATE_KEY_E2B_SANDBOX_ID, "")
                    if e2b_sid:
                        state_delta[STATE_KEY_E2B_SANDBOX_ID] = e2b_sid
                    yield Claude2AdkAdaptor.result_to_event(
                        message, self.name,
                        state_delta=state_delta,
                    )
                    return
        finally:
            stop_event.set()
            monitor_task.cancel()
            alive_task.cancel()
            try:
                await monitor_task
            except asyncio.CancelledError:
                pass
            try:
                await alive_task
            except asyncio.CancelledError:
                pass
            # 先优雅中断
            try:
                await client.interrupt()
            except Exception:
                pass
            # 再强制 kill 整个进程树（确保 bash 等子进程也被清理）
            if cli_pid:
                kill_process_tree(cli_pid)
                cleanup_pid_file(session_cwd)

    async def _monitor_interrupt(
        self, session_id: str, client: ClaudeSDKClient,
        stop_event: asyncio.Event, cli_pid: int | None = None,
    ) -> None:
        redis = _get_redis()
        if not redis:
            return
        from src.core.redis_keys import RedisKey
        key = RedisKey.interrupt(session_id)
        while not stop_event.is_set():
            try:
                if redis.exists(key):
                    logger.info(f"[ClaudeSubAgent] 中断请求 session_id={session_id}")
                    redis.delete(key)
                    # 优雅中断
                    await client.interrupt()
                    # 强制 kill 进程树
                    if cli_pid:
                        kill_process_tree(cli_pid)
                    stop_event.set()
                    break
            except Exception as e:
                logger.warning(f"[ClaudeSubAgent] 中断监听异常: {e}")
                break
            await asyncio.sleep(0.5)

    @staticmethod
    async def _refresh_alive_loop(session_id: str, stop_event: asyncio.Event) -> None:
        """定期续期 alive key，防止长时间运行时被误判为过期。"""
        from src.monitor.claude_monitor import SESSION_ALIVE_TTL
        interval = SESSION_ALIVE_TTL // 3  # 每 1/3 TTL 续期一次
        while not stop_event.is_set():
            await asyncio.sleep(interval)
            if stop_event.is_set():
                break
            try:
                claude_monitor.refresh_session_alive(session_id)
            except Exception as e:
                logger.warning(f"[ClaudeSubAgent] 续期 alive key 异常: {e}")

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        logger.info(f"[ClaudeSubAgent] 开始执行 session_id={ctx.session.id}")

        # ── 并发限制检查 ──────────────────────────────────────────────────
        session_registered = False
        try:
            active_count = claude_monitor.register_session(ctx.session.id)
            session_registered = True
            logger.info(
                f"[ClaudeSubAgent] 活跃实例数={active_count}, 上限={CLAUDE_MAX_CONCURRENT}"
            )
            if active_count > CLAUDE_MAX_CONCURRENT:
                claude_monitor.unregister_session(ctx.session.id)
                session_registered = False
                logger.warning(
                    f"[ClaudeSubAgent] 并发超限 {active_count}/{CLAUDE_MAX_CONCURRENT}，拒绝请求"
                )
                yield self._make_error_event(
                    f"当前 Claude 实例繁忙（{active_count - 1}/{CLAUDE_MAX_CONCURRENT}），请稍后再试。"
                )
                yield self._make_transfer_event(ROOT_AGENT_NAME)
                return
        except Exception as e:
            logger.warning(f"[ClaudeSubAgent] 并发检查异常，放行: {e}")

        claude_session_id: Optional[str] = ctx.session.state.get(STATE_KEY_CLAUDE_SESSION_ID)
        captured_session_id: Optional[str] = claude_session_id

        prompt = _build_user_prompt(ctx)
        if not prompt.strip():
            if session_registered:
                claude_monitor.unregister_session(ctx.session.id)
            yield Event(
                author=self.name,
                content=types.Content(role="model", parts=[types.Part(text="没有收到任何输入，请重试。")]),
                turn_complete=True,
            )
            return

        session_cwd, cwd_is_fallback = _get_session_cwd(ctx.session.id)
        logger.info(f"[ClaudeSubAgent] session_cwd={session_cwd}")

        # 判断沙箱模式，决定是否用 sandbox_bash 替代原生 Bash
        from src.sandbox.config import SandboxConfig, SandboxBackendType
        _sandbox_cfg = SandboxConfig.from_conf()
        _is_local_sandbox = _sandbox_cfg.backend_type == SandboxBackendType.LOCAL

        observer = CcObserver(
            session_id=ctx.session.id, agent_name=self.name,
        )
        await observer.observe_turn_start(prompt)

        # cwd 发生回退时，旧 session 数据不在新目录下，resume 必然失败，报错终止
        if cwd_is_fallback and claude_session_id:
            logger.error(
                f"[ClaudeSubAgent] cwd 已回退到 fallback，无法恢复 claude_session_id={claude_session_id}"
            )
            yield self._make_error_event(
                f"工作目录异常（已回退到临时目录），无法恢复 Claude 会话 {claude_session_id}。"
            )
            if session_registered:
                claude_monitor.unregister_session(ctx.session.id)
            return

        logger.info(f"[ClaudeSubAgent] resume={'是' if claude_session_id else '否'}")

        # 构建工具调用上下文（身份信息对 AI 不可见，仅 MCP server 内部使用）
        tool_ctx = CCToolCallCtx(
            user_uid=ctx.session.state.get("user_uid"),
            project_id=ctx.session.state.get("project_id"),
            session_id=ctx.session.id,
            session_cwd=session_cwd,
            e2b_sandbox_id=ctx.session.state.get(STATE_KEY_E2B_SANDBOX_ID, ""),
        )
        logger.info(f"[ClaudeSubAgent] tool_ctx={tool_ctx}")
        tracker_state = ctx.session.state.get(STATE_KEY_API_TRACKER)
        mcp_servers, tracker = self._create_mcp_servers(tool_ctx, tracker_state)

        # 组合安全拦截 hooks + 观测 hooks
        security_hooks = create_security_hooks(session_cwd, _is_local_sandbox)
        observer_hooks = observer.make_hooks()
        hooks = {
            "PreToolUse": security_hooks + observer_hooks.get("PreToolUse", []),
            "PostToolUse": observer_hooks.get("PostToolUse", []),
            "PostToolUseFailure": observer_hooks.get("PostToolUseFailure", []),
        }

        tools, allowed_tools, disallowed_tools = self._get_tool_config(_is_local_sandbox)

        # 动态构建 system prompt，注入工作空间路径
        runtime_system_prompt = self._build_system_prompt(session_cwd)

        options = ClaudeAgentOptions(
            model=CLAUDE_MODEL,
            cwd=session_cwd,
            tools=tools,
            allowed_tools=allowed_tools,
            disallowed_tools=disallowed_tools,
            permission_mode="acceptEdits",
            max_turns=self.max_turns,
            include_partial_messages=True,
            resume=claude_session_id,
            system_prompt=runtime_system_prompt,
            env=_get_avp_env(ctx),
            skills="all",
            mcp_servers=mcp_servers,
            hooks=hooks,
        )

        stop_event = asyncio.Event()
        claude_monitor.on_call_start(session_id=ctx.session.id)
        try:
            with propagate_langfuse_attributes(
                user_id=str(ctx.session.state.get("user_uid", "")),
                session_id=ctx.session.id,
                metadata={"resume": bool(claude_session_id)},
            ):
                async with ClaudeSDKClient(options=options) as client:
                    # 获取 CLI 子进程 PID 并记录
                    cli_pid = get_cli_pid(client)
                    if cli_pid:
                        pid_file = write_pid_file(session_cwd, cli_pid)
                        logger.info(f"[ClaudeSubAgent] CLI pid={cli_pid}, pid_file={pid_file}")
                    else:
                        logger.warning("[ClaudeSubAgent] 无法获取 CLI PID")

                    async for event in self._consume_client_stream(
                        client, prompt, observer, ctx, captured_session_id, stop_event,
                        tracker, tool_ctx, cli_pid, session_cwd, claude_session_id,
                    ):
                        yield event

        except CLINotFoundError as e:
            logger.error("[ClaudeSubAgent] Claude Code CLI 未安装")
            claude_monitor.on_call_error(session_id=ctx.session.id, error=e)
            yield self._make_error_event("错误: 未找到 Claude Code CLI，请确保 claude 命令可用。")

        except CLIConnectionError as e:
            logger.error(f"[ClaudeSubAgent] CLI 连接失败: {e}")
            claude_monitor.on_call_error(session_id=ctx.session.id, error=e)
            yield self._make_error_event("抱歉，AI 服务暂时不可用，请稍后再试。如反复出现请联系管理员。")

        except Exception as e:
            # 强制规约：resume 失败不再静默降级为新 session，直接报错
            logger.error(
                f"[ClaudeSubAgent] 执行失败 (resume={bool(claude_session_id)}): {e}",
                exc_info=True,
            )
            claude_monitor.on_call_error(session_id=ctx.session.id, error=e)
            if claude_session_id:
                yield self._make_error_event(
                    "抱歉，AI 会话恢复失败，请稍后再试。如反复出现请联系管理员。"
                )
                logger.error(
                    f"[ClaudeSubAgent] resume 失败详情: session={claude_session_id}, error={e}"
                )
            else:
                yield self._make_error_event("抱歉，AI 执行出错，请稍后再试。如反复出现请联系管理员。")

        finally:
            # 注销活跃 session
            if session_registered:
                try:
                    claude_monitor.unregister_session(ctx.session.id)
                    logger.info(f"[ClaudeSubAgent] 已注销 session={ctx.session.id}")
                except Exception as e:
                    logger.warning(f"[ClaudeSubAgent] 注销 session 异常: {e}")
            # 确保 langfuse trace 不丢失
            flush_langfuse()


_builtin_skill_list = "、".join(BUILTIN_SKILL_NAMES) if BUILTIN_SKILL_NAMES else "（启动时未检测到内置技能）"

claude_agent = ClaudeSubAgent(
    name="claude_agent",
    model="claude-placeholder-not-used",
    description=(
        "基于 Claude 的通用助手，负责执行心影平台已有的业务技能包。"
        "通过 MCP 工具调用、文件读写、代码分析等泛化 Agentic 能力完成用户任务。\n"
        f"当前内置技能：{_builtin_skill_list}。用户自建的技能也可通过 list_skills 发现并执行。\n"
        "当其他专业子代理无法满足请求时由此代理兜底处理。"
    ),
    output_key="claude_agent_result",
    max_turns=200,
)
