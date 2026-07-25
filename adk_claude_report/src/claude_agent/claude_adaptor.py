"""
Claude2AdkAdaptor — 纯转换层

将 claude-agent-sdk 的消息类型转换为 google-adk 的 Event 对象。
无 IO、无状态、无副作用，仅做结构映射。
"""
import json
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
)
from google.adk.events import Event
from google.adk.events.event_actions import EventActions
from google.genai import types


class Claude2AdkAdaptor:
    """Claude SDK message → ADK Event 的纯转换工具类。"""

    @staticmethod
    def assistant_to_events(message: AssistantMessage, author: str) -> tuple[list[Event], dict]:
        """将 AssistantMessage 中的每个 block 转为 ADK Event。

        返回 (events, tool_info)
        """
        tool_info: dict[str, dict] = {}
        for block in message.content:
            if isinstance(block, ToolUseBlock):
                tool_info[block.id] = {"name": block.name}

        events: list[Event] = []
        for block in message.content:
            event = Claude2AdkAdaptor._block_to_event(block, author, tool_info)
            if event is not None:
                events.append(event)
        return events, tool_info

    @staticmethod
    def result_to_event(
        message: ResultMessage,
        author: str,
        state_delta: dict[str, Any] | None = None,
    ) -> Event:
        """将 ResultMessage 转为最终 ADK Event（turn_complete=True）。"""
        text = message.result or ""
        if message.is_error:
            text = f"执行出错: {text}"

        kwargs: dict[str, Any] = {
            "author": author,
            "content": types.Content(
                role="model",
                parts=[types.Part(text=text)],
            ),
            "turn_complete": True,
        }
        if state_delta:
            kwargs["actions"] = EventActions(state_delta=state_delta)
        return Event(**kwargs)

    @staticmethod
    def _block_to_event(block: Any, author: str, tool_info: dict) -> Event | None:
        """将单个 block 转换为 ADK Event。"""

        # ThinkingBlock → thought
        if isinstance(block, ThinkingBlock) and block.thinking:
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(text=block.thinking, thought=True)
                ]),
                partial=True,
            )

        # TextBlock → 正文
        elif isinstance(block, TextBlock) and block.text:
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(text=block.text)
                ]),
                partial=True,
            )

        # ToolUseBlock → function_call 通知
        elif isinstance(block, ToolUseBlock):
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(function_call=types.FunctionCall(
                        id=block.id,
                        name=block.name,
                        args=block.input or {},
                    ))
                ]),
                partial=True,
            )

        # ToolResultBlock → function_response
        elif isinstance(block, ToolResultBlock):
            info = tool_info.get(block.tool_use_id, {})
            name = info.get("name", "unknown")
            content = block.content if isinstance(block.content, str) else str(block.content)
            try:
                response = json.loads(content)
                if not isinstance(response, dict):
                    response = {"result": response}
            except (json.JSONDecodeError, TypeError):
                response = {"result": content}

            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(function_response=types.FunctionResponse(
                        id=block.tool_use_id,
                        name=name,
                        response=response,
                    ))
                ]),
                partial=True,
            )

        return None