"""
Claude2AdkAdaptor — 纯转换层

职责：将 claude-agent-sdk 的消息类型转换为 google-adk 的 Event 对象。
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
    UserMessage,
)
from google.adk.events import Event
from google.adk.events.event_actions import EventActions
from google.genai import types

from src.agents.claude_agent.cc_tool_config import resolve_tool_display
from src.common.constants import TOOL_ASK_FOLLOWUP


class Claude2AdkAdaptor:
    """Claude SDK message → ADK Event 的纯转换工具类。"""

    @staticmethod
    def assistant_to_events(message: AssistantMessage, author: str) -> tuple[list[Event], dict[str, dict]]:
        """将 AssistantMessage 中的每个 block 转为一个 partial ADK Event。

        两遍扫描：
        - Pass 1: 建立 tool_use_id → tool info 映射（供 ToolResultBlock 使用）
        - Pass 2: 逐 block 转换

        返回 (events, tool_info)：
        - events: 转换后的 ADK Event 列表
        - tool_info: ToolUseBlock.id → {name, display_name, is_mcp} 映射，
          调用方应跨消息积累此映射，供 user_message_to_events 使用
        """
        # Pass 1: 收集 ToolUseBlock 信息（委托 cc_tool_config 解析显示名）
        tool_info: dict[str, dict] = {}
        for block in message.content:
            if isinstance(block, ToolUseBlock):
                tool_info[block.id] = resolve_tool_display(block.name, block.input)

        # Pass 2: 转换每个 block
        events: list[Event] = []
        for block in message.content:
            event = Claude2AdkAdaptor._block_to_event(block, author, tool_info)
            if event is not None:
                events.append(event)
        return events, tool_info

    @staticmethod
    def user_message_to_events(
        message: UserMessage,
        author: str,
        tool_info: dict[str, dict],
    ) -> list[Event]:
        """将 UserMessage 中的 ToolResultBlock 转为 function_response ADK Event。

        Claude SDK 的工具执行结果通过 UserMessage 返回（非 AssistantMessage），
        tool_info 应为调用方跨消息积累的 ToolUseBlock.id → info 映射。
        """
        if not isinstance(message.content, list):
            return []

        events: list[Event] = []
        for block in message.content:
            if isinstance(block, ToolResultBlock):
                event = Claude2AdkAdaptor._block_to_event(block, author, tool_info)
                if event is not None:
                    events.append(event)
        return events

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

    # ── 内部方法 ───────────────────────────────────────────────────────────────

    @staticmethod
    def _block_to_event(
        block: Any,
        author: str,
        tool_info: dict[str, dict] | None = None,
    ) -> Event | None:
        """将单个 block 转换为 ADK Event。

        工具事件分流策略：
        - AskFollowupQuestion → 正文文本
        - 所有其他工具 → function_call / function_response（前端渲染，display_name 由 cc_tool_config 解析）
        """
        tool_info = tool_info or {}

        # ── ThinkingBlock → thought ──
        if isinstance(block, ThinkingBlock) and block.thinking:
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(text=block.thinking, thought=True)
                ]),
                partial=True,
            )

        # ── TextBlock → 正文 ──
        elif isinstance(block, TextBlock) and block.text:
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(text=block.text)
                ]),
                partial=True,
            )

        # ── ToolUseBlock → 分流 ──
        elif isinstance(block, ToolUseBlock):
            # 1) AskFollowupQuestion → 正文文本
            if block.name == TOOL_ASK_FOLLOWUP:
                question = block.input.get("question", "")
                options: list = block.input.get("options", [])
                text = question
                if options:
                    text += "\n" + "\n".join(f"  • {o}" for o in options)
                return Event(
                    author=author,
                    content=types.Content(role="model", parts=[types.Part(text=text)]),
                    partial=True,
                )

            # 2) 所有其他工具（MCP 业务工具 + Claude 内置工具）→ function_call
            else:
                info = tool_info.get(block.id, {})
                display_name = info.get("display_name", block.name)
                return Event(
                    author=author,
                    content=types.Content(role="model", parts=[
                        types.Part(function_call=types.FunctionCall(
                            id=block.id,
                            name=display_name,
                            args=block.input or {},
                        ))
                    ]),
                    partial=True,
                )

        # ── ToolResultBlock → function_response ──
        elif isinstance(block, ToolResultBlock):
            info = tool_info.get(block.tool_use_id, {}) if tool_info else {}
            display_name = info.get("display_name") or info.get("name") or "unknown"
            parsed = Claude2AdkAdaptor._parse_tool_result(block)
            parsed = Claude2AdkAdaptor._truncate_response(parsed)
            return Event(
                author=author,
                content=types.Content(role="model", parts=[
                    types.Part(function_response=types.FunctionResponse(
                        id=block.tool_use_id,
                        name=display_name,
                        response=parsed,
                    ))
                ]),
                partial=True,
            )

        else:
            return None

    @staticmethod
    def _truncate_response(resp: dict, max_len: int = 2000) -> dict:
        """截断 function_response 中过大的字段，避免前端接收过多数据。

        保留 code/message/is_error 等控制字段，只截断 data/result 等大文本字段。
        """
        truncated = {}
        for key, value in resp.items():
            if key in ("code", "message", "is_error", "error", "ext_data", "data"):
                truncated[key] = value
            elif isinstance(value, str) and len(value) > max_len:
                truncated[key] = value[:max_len] + f"...(truncated, total {len(value)} chars)"
            elif isinstance(value, dict):
                serialized = json.dumps(value, ensure_ascii=False)
                if len(serialized) > max_len:
                    truncated[key] = f"(object, {len(serialized)} chars, truncated)"
                else:
                    truncated[key] = value
            elif isinstance(value, list):
                serialized = json.dumps(value, ensure_ascii=False)
                if len(serialized) > max_len:
                    truncated[key] = f"(array, {len(value)} items, truncated)"
                else:
                    truncated[key] = value
            else:
                truncated[key] = value
        return truncated

    @staticmethod
    def _parse_tool_result(block: ToolResultBlock) -> dict:
        """将 ToolResultBlock 内容转为 FunctionResponse.response dict。

        print_event 期望 response 是 dict（通常含 code / data / message 等字段）。
        MCP server 返回的结果通常是 JSON 字符串，需要解析。

        SDK 的 is_error 语义优先：block.is_error=True 时强制 code=-1，
        block.is_error=False 时若 parsed dict 未自带 code 则补 code=0。
        这样下游 ResponseParser 不再需要从内容猜测成功/失败。
        """
        raw = block.content
        _code = -1 if block.is_error else 0

        def _merge_sdk_error(parsed: dict) -> dict:
            """将 SDK is_error 语义注入到解析后的 dict。"""
            if block.is_error:
                parsed.setdefault("code", -1)
                parsed["is_error"] = True
            return parsed

        # 字符串 → 尝试 JSON 解析
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return _merge_sdk_error(parsed)
            except (json.JSONDecodeError, TypeError):
                pass
            return {"code": _code, "message": raw, "is_error": block.is_error}
        # list[ContentBlock] → 取第一个元素的 text
        if isinstance(raw, list) and raw:
            first = raw[0]
            text = first.get("text", str(first)) if isinstance(first, dict) else str(first)
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return _merge_sdk_error(parsed)
            except (json.JSONDecodeError, TypeError):
                pass
            return {"code": _code, "message": text, "is_error": block.is_error}
        return {"code": _code, "message": str(raw), "is_error": block.is_error}
