"""SSE Streaming Endpoint — 统一由 ADK Runner 驱动。

ADK root_agent 收集表单后自动路由至 claude_report_agent (ClaudeSubAgent)，
整个流程对外表现为单一 SSE 流，无需手动切换阶段。
"""
import json
import uuid
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse
from loguru import logger

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from src.adk.root_agent import root_agent

router = APIRouter()

# 全局 ADK session service（内存存储）
_adk_session_service = InMemorySessionService()

# 全局 Runner
_runner = Runner(
    app_name="bm_report",
    agent=root_agent,
    session_service=_adk_session_service,
)

APP_NAME = "bm_report"


class RunRequest(BaseModel):
    session_id: Optional[str] = Field(None, description="Session ID，不提供则自动生成")
    query: str = Field(..., description="用户消息")
    user_id: Optional[str] = Field("default_user", description="用户标识")


class RunResponse(BaseModel):
    session_id: str
    content: str


@router.post("/stream")
async def run_stream(req: RunRequest):
    """
    SSE streaming 端点。

    整个流程由 ADK Runner 统一驱动：
    - ADK 阶段：root_agent (Gemini) 收集表单
    - Claude 阶段：root_agent 路由至 claude_report_agent (Claude Code SDK)
    对客户端来说是无缝的单一事件流。
    """
    session_id = req.session_id or str(uuid.uuid4())
    user_id = req.user_id or "default_user"

    # 确保 session 存在
    session = await _adk_session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id,
    )
    if session is None:
        session = await _adk_session_service.create_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id,
        )

    user_content = types.Content(
        role="user",
        parts=[types.Part(text=req.query)],
    )

    async def event_generator():
        yield json.dumps({"type": "session", "session_id": session_id}, ensure_ascii=False)

        async for event in _runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=user_content,
        ):
            if not event.content or not event.content.parts:
                continue

            for part in event.content.parts:
                # 文本内容
                if getattr(part, "text", None):
                    is_thought = getattr(part, "thought", False)
                    yield json.dumps({
                        "type": "thought" if is_thought else "text",
                        "content": part.text,
                        "author": getattr(event, "author", ""),
                        "partial": getattr(event, "partial", False),
                    }, ensure_ascii=False)

                # 工具调用
                elif getattr(part, "function_call", None):
                    fc = part.function_call
                    yield json.dumps({
                        "type": "tool_call",
                        "name": fc.name,
                        "args": fc.args if isinstance(fc.args, dict) else {},
                        "id": getattr(fc, "id", ""),
                    }, ensure_ascii=False)

                # 工具结果
                elif getattr(part, "function_response", None):
                    fr = part.function_response
                    yield json.dumps({
                        "type": "tool_result",
                        "name": fr.name,
                        "response": fr.response if isinstance(fr.response, dict) else {},
                    }, ensure_ascii=False)

            # turn 完成标记
            if getattr(event, "turn_complete", False):
                yield json.dumps({"type": "turn_complete"}, ensure_ascii=False)

    return EventSourceResponse(event_generator())


@router.post("/sync")
async def run_sync(req: RunRequest):
    """非流式端点 — 收集所有事件后返回最终文本结果。"""
    session_id = req.session_id or str(uuid.uuid4())
    user_id = req.user_id or "default_user"

    session = await _adk_session_service.get_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id,
    )
    if session is None:
        session = await _adk_session_service.create_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id,
        )

    user_content = types.Content(
        role="user",
        parts=[types.Part(text=req.query)],
    )

    results = []
    async for event in _runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=user_content,
    ):
        if not event.content or not event.content.parts:
            continue
        for part in event.content.parts:
            if getattr(part, "text", None) and not getattr(part, "thought", False):
                results.append(part.text)

    return RunResponse(
        session_id=session_id,
        content="\n".join(results) if results else "处理完成",
    )