"""
ClaudeSubAgent — 将 claude-agent-sdk 包装为 ADK LlmAgent。

参照心影 AVP 平台方案：
- 继承 LlmAgent 使 ADK 路由机制能跨 turn 保持在此 agent
- 重写 _run_async_impl，不走 LLM flow，走 Claude SDK 逻辑
- 通过 MCP Server 注入报告相关 skills
"""
import asyncio
import json
import logging
import os
import tempfile
from typing import AsyncGenerator, Optional

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ResultMessage,
    SystemMessage,
    UserMessage,
)
from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.events.event_actions import EventActions
from google.genai import types
from pydantic import Field

from .claude_adaptor import Claude2AdkAdaptor
from .system_prompt import build_system_prompt
from .mcp_server import create_report_mcp_server

logger = logging.getLogger("adk_claude_report")

from conf import config

CLAUDE_MODEL = config.claude_model
STATE_KEY_CLAUDE_SESSION_ID = "claude_session_id"

# Session 工作目录基础路径
_SESSION_DIR_BASE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "cc_sessions",
)


def _ensure_dir(path: str) -> str:
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError as e:
        logger.warning(f"[ClaudeSubAgent] 无法创建目录 {path}: {e}")
        return ""


def _get_session_cwd(session_id: str) -> str:
    """为每个 ADK session 创建独立工作目录。"""
    primary = os.path.join(_SESSION_DIR_BASE, session_id)
    result = _ensure_dir(primary)
    if not result:
        result = tempfile.mkdtemp(prefix=f"report_cc_{session_id}_")
        logger.warning(f"[ClaudeSubAgent] 兜底临时目录: {result}")
    return result


def _extract_user_query(ctx: InvocationContext) -> str:
    """从 InvocationContext 中提取用户问题文本。"""
    if ctx.user_content and ctx.user_content.parts:
        texts = [p.text for p in ctx.user_content.parts if getattr(p, "text", None)]
        return "\n".join(texts).strip()
    return ""


def _extract_session_history(ctx: InvocationContext) -> str:
    """首次调用时从 ADK session.events 提取前序对话文本。"""
    if not ctx.session.events:
        return ""
    lines = []
    for event in ctx.session.events:
        if not event.content or not event.content.parts or getattr(event, "partial", False):
            continue
        # 跳过 function_call/function_response
        if any(
            (hasattr(p, "function_call") and p.function_call)
            or (hasattr(p, "function_response") and p.function_response)
            for p in event.content.parts
        ):
            continue
        text_parts = [p.text for p in event.content.parts if getattr(p, "text", None)]
        text = "\n".join(text_parts).strip()
        if not text:
            continue
        role = "用户" if event.author == "user" else f"助手({event.author})"
        lines.append(f"{role}: {text}")
    return "\n".join(lines) if lines else ""


def _build_user_prompt(ctx: InvocationContext) -> str:
    """组装传给 Claude 的结构化 prompt。

    格式：
      <history>...</history>       （首次进入且有前序对话时）
      <formContext>...</formContext> （有表单数据时）
      <userQuery>用户问题</userQuery>
    """
    user_query = _extract_user_query(ctx)

    # 已有 claude session → resume 场景，只发 userQuery
    if ctx.session.state.get(STATE_KEY_CLAUDE_SESSION_ID):
        return f"<userQuery>\n{user_query}\n</userQuery>"

    parts = []

    # 首次进入：附带前序对话上下文
    history = _extract_session_history(ctx)
    if history:
        parts.append(
            f"<history>\n"
            f"用户此前与 ADK 表单收集 agent 的沟通信息如下：\n"
            f"{history}\n"
            f"</history>"
        )

    # 表单上下文
    form_data = ctx.session.state.get("request_form")
    if form_data:
        parts.append(
            f"<formContext>\n"
            f"用户已确认的报告需求表单：\n"
            f"{json.dumps(form_data, ensure_ascii=False, indent=2)}\n"
            f"</formContext>"
        )

    parts.append(f"<userQuery>\n{user_query}\n</userQuery>")
    return "\n\n".join(parts)


class ClaudeSubAgent(LlmAgent):
    """
    ADK LlmAgent 包装，内部使用 claude-agent-sdk 启动 Claude Code 子进程。
    继承 LlmAgent 使 ADK 路由机制能跨 turn 保持在此 agent。
    """

    output_key: Optional[str] = Field(default=None)
    max_turns: int = Field(default=50)

    model_config = {"arbitrary_types_allowed": True}

    def _make_error_event(self, text: str, state_delta: dict = None) -> Event:
        kwargs = {
            "author": self.name,
            "content": types.Content(role="model", parts=[types.Part(text=text)]),
            "turn_complete": True,
        }
        if state_delta:
            kwargs["actions"] = EventActions(state_delta=state_delta)
        return Event(**kwargs)

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        logger.info(f"[ClaudeSubAgent] 开始执行 session_id={ctx.session.id}")

        claude_session_id: Optional[str] = ctx.session.state.get(STATE_KEY_CLAUDE_SESSION_ID)
        captured_session_id: Optional[str] = claude_session_id

        prompt = _build_user_prompt(ctx)
        if not prompt.strip():
            yield Event(
                author=self.name,
                content=types.Content(role="model", parts=[types.Part(text="没有收到任何输入，请重试。")]),
                turn_complete=True,
            )
            return

        session_cwd = _get_session_cwd(ctx.session.id)
        logger.info(f"[ClaudeSubAgent] session_cwd={session_cwd}")

        # 构建 MCP Server 配置（报告相关 skills）
        mcp_servers = create_report_mcp_server()

        # 动态构建 system prompt
        runtime_system_prompt = build_system_prompt(session_cwd)

        options = ClaudeAgentOptions(
            model=CLAUDE_MODEL,
            cwd=session_cwd,
            permission_mode="acceptEdits",
            max_turns=self.max_turns,
            include_partial_messages=True,
            resume=claude_session_id,
            system_prompt=runtime_system_prompt,
            mcp_servers=mcp_servers,
        )

        try:
            async with ClaudeSDKClient(options=options) as client:
                await client.query(prompt)

                async for message in client.receive_response():
                    if isinstance(message, SystemMessage):
                        if message.subtype == "init":
                            sid = message.data.get("session_id")
                            if sid:
                                captured_session_id = sid
                                logger.info(f"[ClaudeSubAgent] 捕获 claude_session_id={sid}")

                    elif isinstance(message, AssistantMessage):
                        events, _ = Claude2AdkAdaptor.assistant_to_events(message, self.name)
                        for event in events:
                            yield event

                    elif isinstance(message, UserMessage):
                        # ToolResult 消息，跳过（内部工具执行结果）
                        pass

                    elif isinstance(message, ResultMessage):
                        logger.info(
                            f"[ClaudeSubAgent] 完成 turns={message.num_turns} "
                            f"stop={message.stop_reason}"
                        )
                        state_delta = {}
                        if captured_session_id:
                            state_delta[STATE_KEY_CLAUDE_SESSION_ID] = captured_session_id
                        if self.output_key:
                            state_delta[self.output_key] = message.result or ""
                        yield Claude2AdkAdaptor.result_to_event(
                            message, self.name, state_delta=state_delta,
                        )
                        return

        except Exception as e:
            logger.error(f"[ClaudeSubAgent] 执行失败: {e}", exc_info=True)
            yield self._make_error_event(f"AI 执行出错: {str(e)}")


# 实例化 claude report agent
claude_report_agent = ClaudeSubAgent(
    name="claude_report_agent",
    model="claude-placeholder-not-used",
    description=(
        "基于 Claude Code SDK 的报告生成助手。"
        "负责执行报告相关任务：拉取素材、生成报告、修改报告、导出报告。"
        "当用户确认表单后，由此 agent 接管执行。"
    ),
    output_key="claude_report_result",
    max_turns=100,
)