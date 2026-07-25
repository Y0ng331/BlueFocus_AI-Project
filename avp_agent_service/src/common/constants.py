"""
跨模块共享常量 — 消除魔法字符串，统一 session.state key 和事件前缀。
"""

# ── session.state keys ──
STATE_KEY_CLAUDE_SESSION_ID = "claude_session_id"
STATE_KEY_E2B_SANDBOX_ID = "e2b_sandbox_id"
STATE_KEY_API_TRACKER = "api_tracker"

# ── 事件前缀（claude_adaptor 写、_extract_session_history 读）──
EVENT_PREFIX_THINKING = "[思考]"
EVENT_PREFIX_TOOL_CALL = "[工具调用]"
EVENT_PREFIX_TOOL_RESULT = "[工具结果]"

# ── 特殊工具名（claude_adaptor 中特殊处理的工具）──
TOOL_ASK_FOLLOWUP = "AskFollowupQuestion"
TOOL_ASK_USER_INTERACT = "ask_user_interact"
