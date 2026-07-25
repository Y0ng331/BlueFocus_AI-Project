"""
adk_cc_context — ADK → Claude Code 上下文传递模块

职责：
  将 ADK InvocationContext 中的会话历史、业务上下文、用户问题
  转换为结构化 XML 格式的 prompt，传递给 Claude Code 子进程。

输出格式：
  <history>
  用户此前与 xxAgent 的沟通信息如下：
  user: xxx
  xxAgent: xxx
  </history>

  <bizContext>
  project_id: xxx
  material_id: 101, 102
  </bizContext>

  <userQuery>
  用户：xxx
  </userQuery>

设计参考：
  - 结构化 context dataclass → XML 序列化
  - 仅附加在最新一条用户消息上
  - bizContext 携带 magic_vars 最新值（从 session.state 读取）
"""

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from google.adk.agents.invocation_context import InvocationContext

from src.common.constants import (
    STATE_KEY_CLAUDE_SESSION_ID,
    EVENT_PREFIX_THINKING,
    EVENT_PREFIX_TOOL_CALL,
    EVENT_PREFIX_TOOL_RESULT,
)

logger = logging.getLogger("avp_agent_service")

# 匹配 <magic_vars:N> 占位符（含周围空格）
_MAGIC_VAR_RE = re.compile(r"\s*<magic_vars:\d+>\s*")

# magic_vars 中需要透传给 Claude 的业务字段
# key: session.state 中的 key, label: bizContext 中的展示名
_BIZ_CONTEXT_KEYS: list[tuple[str, str]] = [
    ("project_id", "project_id"),
    ("mix_project_id", "mix_project_id"),
    ("shooting_id", "shooting_id"),
    ("material_id", "material_id"),
    ("txt_id", "txt_id"),
    ("story_board_id", "story_board_id"),
    ("feishu_id", "feishu_id"),
    ("var_name", "var_name"),
    ("var_type", "var_type"),
    ("second_start", "second_start"),
    ("second_end", "second_end"),
]


@dataclass
class BizContext:
    """业务上下文，承载 magic_vars 的最新值。"""

    fields: dict[str, Any] = field(default_factory=dict)

    def to_xml(self) -> str:
        if not self.fields:
            return ""
        lines = ["<bizContext>"]
        for key, value in self.fields.items():
            if isinstance(value, list):
                lines.append(f"  {key}: {', '.join(str(v) for v in value)}")
            else:
                lines.append(f"  {key}: {value}")
        lines.append("</bizContext>")
        return "\n".join(lines)

    @staticmethod
    def from_session_state(state: dict[str, Any]) -> "BizContext":
        """从 session.state 中提取 magic_vars 业务字段。"""
        fields: dict[str, Any] = {}
        for state_key, label in _BIZ_CONTEXT_KEYS:
            value = state.get(state_key)
            if value is not None:
                fields[label] = value
        return BizContext(fields=fields)


def extract_user_query(ctx: InvocationContext) -> str:
    """从 user_content 中提取纯用户问题文本。

    ADK 传入的 user_content 是 JSON 格式：
      {"query": "...", "magic_vars": [...], "ext": {...}, "user_id": ...}
    只提取 query 字段。
    """
    raw = ""
    if ctx.user_content and ctx.user_content.parts:
        raw = "\n".join(p.text for p in ctx.user_content.parts if p.text)
    if not raw:
        return ""

    try:
        data = json.loads(raw.strip())
        if isinstance(data, dict) and "query" in data:
            return data["query"].strip()
    except (json.JSONDecodeError, AttributeError):
        pass

    return raw.strip()


def extract_magic_vars_from_query(ctx: InvocationContext) -> list[dict] | None:
    """从 user_content JSON 中提取 magic_vars 原始列表。

    用于补充 session.state 中可能被覆盖的多值字段（如多个 material_id）。
    """
    raw = ""
    if ctx.user_content and ctx.user_content.parts:
        raw = "\n".join(p.text for p in ctx.user_content.parts if p.text)
    if not raw:
        return None

    try:
        data = json.loads(raw.strip())
        if isinstance(data, dict) and "magic_vars" in data:
            return data["magic_vars"]
    except (json.JSONDecodeError, AttributeError):
        pass
    return None


def extract_session_history(ctx: InvocationContext, current_query: str = "") -> str:
    """首次调用时从 ADK session.events 提取前序对话文本。

    current_query: 当前用户问题。如果历史中存在与当前问题完全相同的
    用户消息，则将该消息及其紧随的助手回复一并移除，避免重复。
    """
    if not ctx.session.events:
        return ""
    lines = []
    for event in ctx.session.events:
        if not event.content or not event.content.parts or event.partial:
            continue
        if any(
            (hasattr(p, "function_call") and p.function_call)
            or (hasattr(p, "function_response") and p.function_response)
            for p in event.content.parts
        ):
            continue
        text_parts = [
            p.text for p in event.content.parts
            if getattr(p, "text", None)
            and not p.text.startswith((EVENT_PREFIX_THINKING, EVENT_PREFIX_TOOL_CALL, EVENT_PREFIX_TOOL_RESULT))
        ]
        text = "\n".join(text_parts).strip()
        if not text:
            continue
        role = "用户" if event.author == "user" else f"助手({event.author})"
        is_user = event.author == "user"
        lines.append((role, text, is_user))

    if not lines:
        return ""

    # 去重：移除与当前 query 匹配的 user 消息及其紧随的助手回复
    if current_query:
        filtered = []
        skip_next_assistant = False
        for role, text, is_user in lines:
            if skip_next_assistant and not is_user:
                skip_next_assistant = False
                continue
            skip_next_assistant = False
            if is_user:
                match_text = text
                try:
                    data = json.loads(text.strip())
                    if isinstance(data, dict) and "query" in data:
                        match_text = data["query"].strip()
                except (json.JSONDecodeError, AttributeError):
                    pass
                if match_text == current_query:
                    skip_next_assistant = True
                    continue
            filtered.append((role, text, is_user))
        lines = filtered

    if not lines:
        return ""
    return "\n".join(f"{role}: {text}" for role, text, _ in lines)


def _build_biz_context(ctx: InvocationContext) -> BizContext:
    """构建业务上下文。

    优先从 session.state 获取（单值字段），
    对于可能有多值的字段（如 material_id），从 query JSON 的 magic_vars 中聚合。
    """
    biz = BizContext.from_session_state(ctx.session.state or {})

    # 聚合多值字段：从 magic_vars 列表中收集所有 material_id
    magic_vars = extract_magic_vars_from_query(ctx)
    if magic_vars:
        material_ids = []
        for mv in magic_vars:
            if isinstance(mv, dict) and mv.get("material_id") is not None:
                material_ids.append(mv["material_id"])
        if material_ids:
            # 多个 material_id 聚合为列表，覆盖 session.state 中被覆盖的单值
            biz.fields["material_ids"] = material_ids
            biz.fields.pop("material_id", None)  # 用 material_ids 替代

    return biz


def build_user_prompt(ctx: InvocationContext) -> str:
    """组装传给 Claude 的结构化 prompt。

    格式：
      <history>...</history>      （首次进入且有前序对话时）
      <bizContext>...</bizContext>  （有业务上下文时，始终携带最新值）
      <userQuery>用户问题</userQuery>
    """
    user_query = extract_user_query(ctx)

    # bizContext：始终携带最新 magic_vars（不论首次还是 resume）
    biz = _build_biz_context(ctx)
    biz_xml = biz.to_xml()

    # resume 场景：无需历史，直接返回 bizContext + userQuery
    if ctx.session.state.get(STATE_KEY_CLAUDE_SESSION_ID):
        parts = []
        if biz_xml:
            parts.append(biz_xml)
        parts.append(f"<userQuery>\n{user_query}\n</userQuery>")
        return _MAGIC_VAR_RE.sub("", "\n\n".join(parts)).strip()

    # 首次进入：附带前序对话上下文
    parts = []
    history = extract_session_history(ctx, current_query=user_query)
    if history:
        parts.append(
            f"<history>\n"
            f"用户此前与当前平台其他 agent 的沟通信息如下：\n"
            f"{history}\n"
            f"</history>"
        )

    if biz_xml:
        parts.append(biz_xml)

    parts.append(f"<userQuery>\n{user_query}\n</userQuery>")

    return _MAGIC_VAR_RE.sub("", "\n\n".join(parts)).strip()
