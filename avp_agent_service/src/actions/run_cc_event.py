"""
run_cc_event — Claude sub-agent SSE 事件预处理管道

设计原则：
  - run.py 保持与 dev-offline 相同的 ADK 事件处理逻辑
  - CC 事件经过本模块的管道后，变为 run.py 已能处理的标准 ADK 格式
  - 两层管道：
    1. Event 层：CC partial function_call → 标记为 non-partial，进入 print_event 富渲染路径
    2. SSE 层：CC thought → 提取 thought_meta；动态 fn_name → 解析描述
"""
import json
import re
import logging
from typing import AsyncGenerator

from src.agents.claude_agent.cc_tool_config import resolve_fn_description, DYNAMIC_FN_PREFIXES

logger = logging.getLogger("avp_agent_service")

# ── 常量 ──────────────────────────────────────────────────────────────────

def _get_cc_agent_names() -> frozenset[str]:
    """读取 CC agent 名字（模块加载时执行一次）。"""
    try:
        from src.agents.claude_agent.claude_agent import claude_agent
        from src.agents.claude_agent.skill_creator_agent import claude_skill_creator_agent
        return frozenset({claude_agent.name, claude_skill_creator_agent.name})
    except Exception:
        return frozenset()

CC_AGENT_NAMES: frozenset[str] = _get_cc_agent_names()

# thought_meta 提取正则（claude_agent.py 的 task_progress 等消息嵌入此标记）
_THOUGHT_META_RE = re.compile(r'\n<!--thought_meta:(\{.*?\})-->')


# ── Layer 1: Event 层管道 ─────────────────────────────────────────────────

async def wrap_cc_event_stream(event_stream: AsyncGenerator) -> AsyncGenerator:
    """包装 ADK event stream，预处理 CC agent 的事件。

    CC 的 MCP 业务工具调用由 claude_adaptor 生成为 partial=True 的 function_call 事件。
    run.py 原有逻辑对 partial function_call 只处理 transfer_to_agent，其他会被跳过。
    本管道将 CC 的非 transfer function_call/response 标记为 partial=False，
    使其进入 run.py 的 print_event 富渲染路径。
    """
    async for event in event_stream:
        if (
            event
            and event.partial
            and event.author in CC_AGENT_NAMES
            and event.content
            and event.content.parts
        ):
            has_fn = False
            for part in event.content.parts:
                if part.function_call and part.function_call.name != "transfer_to_agent":
                    has_fn = True
                    break
                if part.function_response:
                    has_fn = True
                    break
            if has_fn:
                # 标记为 non-partial，让 run.py 的主逻辑路由到 print_event
                event.partial = False

        yield event


# ── Layer 2: SSE 层管道 ───────────────────────────────────────────────────


def postprocess_sse_data(data_str: str) -> str:
    """后处理单条 SSE JSON 字符串。

    - thought 事件：提取 thought_meta，清理 text 中的 meta 标记
    - function_call / function_response 事件：解析 CC 动态工具名的描述文本
    """
    # 快速跳过：不含 CC 特征标记的 SSE 直接返回
    if "thought_meta" not in data_str and not any(p in data_str for p in DYNAMIC_FN_PREFIXES):
        return data_str

    try:
        data = json.loads(data_str)
    except (json.JSONDecodeError, TypeError):
        return data_str

    modified = False

    # 1. thought 事件 → 提取 thought_meta
    if data.get("thought"):
        text = data.get("text", "")
        m = _THOUGHT_META_RE.search(text)
        if m:
            try:
                data["thought_meta"] = json.loads(m.group(1))
            except (json.JSONDecodeError, TypeError):
                pass
            else:
                data["text"] = text.split("\n<!--thought_meta:")[0]
                modified = True

    # 2. function_call 事件 → 解析动态工具名描述
    if data.get("function_call") and data.get("function_name"):
        desc = resolve_fn_description(data["function_name"])
        if desc:
            data["text"] = desc
            modified = True

    # 3. function_response 事件 → 解析动态工具名描述
    if data.get("function_response") and data.get("function_name"):
        desc = resolve_fn_description(data["function_name"])
        if desc:
            if not data.get("text"):
                data["text"] = f"{desc} 完成"
                modified = True

    if modified:
        return json.dumps(data, ensure_ascii=False)
    return data_str


async def wrap_cc_sse_stream(sse_stream: AsyncGenerator) -> AsyncGenerator:
    """包装 SSE 输出流，后处理 CC 事件。

    run.py 的 event_generator 产出 JSON 字符串，本管道逐条后处理后 yield。
    对非 CC 事件（无 thought_meta 标记、非动态 fn_name）零开销（快速跳过）。
    """
    async for data_str in sse_stream:
        yield postprocess_sse_data(data_str)
