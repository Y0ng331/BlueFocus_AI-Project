"""
adk_prompt_zh_patch — 启动时 monkey-patch ADK 内部英文 prompt 为中文版本

ADK 的 identity、cross-agent formatter 等 prompt 硬编码英文，
在中文场景下会导致模型语言错乱。本模块替换关键函数为中文版本。

用法：在 app 启动时（如 avp_agent_service.py）尽早 import 本模块：
    import src.agents.adk_prompt_zh_patch  # noqa: F401

Patch 范围：
  1. Identity prompt — "You are an agent..." → "你是一个智能体..."
  2. Cross-agent formatter — "For context: [agent] said..." → "以下是相关上下文: [agent] 说..."
  3. transfer_to_agent 工具描述 — docstring 中文化
"""

from __future__ import annotations

import logging
import typing
from typing import Optional

from google.genai import types

if typing.TYPE_CHECKING:
    from google.adk.events.event import Event

logger = logging.getLogger("avp_agent_service")


# ══════════════════════════════════════════════════════════════════════════════
# 1. Identity — 替换 _IdentityLlmRequestProcessor.run_async
#    源文件: google/adk/flows/llm_flows/identity.py:29-47
# ══════════════════════════════════════════════════════════════════════════════

async def _identity_run_async_zh(self, invocation_context, llm_request):
    agent = invocation_context.agent
    si = f'你是一个智能体。你的内部名称是 "{agent.name}"。'
    if agent.description:
        si += f' 关于你的描述是: "{agent.description}"。'
    llm_request.append_instructions([si])

    if False:
        yield


# ══════════════════════════════════════════════════════════════════════════════
# 2. Cross-agent formatter — 替换 _present_other_agent_message
#    源文件: google/adk/flows/llm_flows/contents.py:493-552
# ══════════════════════════════════════════════════════════════════════════════

def _present_other_agent_message_zh(event: "Event") -> Optional["Event"]:
    """将其他智能体的消息格式化为当前智能体的上下文（中文版）。"""
    from google.adk.events.event import Event as AdkEvent

    if not event.content or not event.content.parts:
        return event

    content = types.Content()
    content.role = "user"
    content.parts = [types.Part(text="以下是相关上下文:")]
    for part in event.content.parts:
        if part.thought:
            continue
        elif part.text:
            content.parts.append(
                types.Part(text=f"[{event.author}] 说: {part.text}")
            )
        elif part.function_call:
            content.parts.append(
                types.Part(
                    text=(
                        f"[{event.author}] 调用了工具 `{part.function_call.name}`"
                        f"，参数: {part.function_call.args}"
                    )
                )
            )
        elif part.function_response:
            content.parts.append(
                types.Part(
                    text=(
                        f"[{event.author}] 的工具 `{part.function_response.name}`"
                        f" 返回结果: {part.function_response.response}"
                    )
                )
            )
        else:
            content.parts.append(part)

    if len(content.parts) == 1:
        return None

    return AdkEvent(
        timestamp=event.timestamp,
        author="user",
        content=content,
        branch=event.branch,
    )


# ══════════════════════════════════════════════════════════════════════════════
# 3. transfer_to_agent 工具描述 — 替换 docstring
#    源文件: google/adk/tools/transfer_to_agent_tool.py:26-39
# ══════════════════════════════════════════════════════════════════════════════

_TRANSFER_TOOL_DOCSTRING_ZH = """将问题转交给另一个智能体。

  当另一个智能体根据其描述更适合回答用户的问题时，
  使用此工具将控制权移交给该智能体。

  Args:
    agent_name: 要转交给的智能体名称。
"""


# ══════════════════════════════════════════════════════════════════════════════
# 执行 Monkey-Patch
# ══════════════════════════════════════════════════════════════════════════════

def apply_patch():
    """一次性执行所有 monkey-patch。"""

    # --- identity ---
    from google.adk.flows.llm_flows import identity as _id
    _id._IdentityLlmRequestProcessor.run_async = _identity_run_async_zh

    # --- contents (cross-agent formatter) ---
    from google.adk.flows.llm_flows import contents as _ct
    _ct._present_other_agent_message = _present_other_agent_message_zh

    # --- transfer_to_agent tool docstring ---
    from google.adk.tools import transfer_to_agent_tool as _tt
    _tt.transfer_to_agent.__doc__ = _TRANSFER_TOOL_DOCSTRING_ZH

    logger.info("[ADK Patch] 已将 ADK 内部核心 prompt 替换为中文版本")


# 模块导入时自动执行
apply_patch()
