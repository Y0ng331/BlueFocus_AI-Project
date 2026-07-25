"""
Claude sub-agent 工具配置 — 单一 source of truth。

职责：
1. ClaudeAgentOptions 的 tools / allowed_tools / disallowed_tools
2. 工具显示名解析（MCP 业务工具 → 短名/动态名，内置工具 → 原名）
3. 动态工具名的中文描述（blue_exec_api_xxx → "调用业务 API（执行）: xxx"）

避免工具列表和显示逻辑在 claude_agent.py、claude_adaptor.py、run_cc_event.py 之间漂移。
"""
import logging

logger = logging.getLogger("avp_agent_service")

# Claude Code 内置工具白名单（不含 Bash，由 is_local_sandbox 动态决定）
_BASE_TOOLS = [
    "Agent",
    "Edit",
    "EnterPlanMode",
    "ExitPlanMode",
    "Glob",
    "Grep",
    "ListMcpResources",
    "Monitor",
    "Read",
    "ReadMcpResource",
    "SendMessage",
    "TaskOutput",
    "TaskStop",
    "TodoWrite",
    # "WebFetch",
    # "WebSearch",
    "Write",
]

# MCP blue-api 工具名（不含 mcp__blue-api__ 前缀）
_MCP_TOOLS = [
    "list_skills",
    "activate_skill",
    "blue_query_api_docs",
    "blue_exec_api",
    "run_python_script",
    # "blue_api_wait" — 保留代码但不注册，功能可由 sandbox_bash/Bash sleep 替代
    "ask_user_interact",
    "register_async_poll",
    "cancel_async_poll",
]


def get_base_tools(is_local_sandbox: bool) -> list[str]:
    """返回 ClaudeAgentOptions.tools 列表。"""
    tools = list(_BASE_TOOLS)
    if is_local_sandbox:
        tools.append("Bash")
    return tools


def get_allowed_tools(is_local_sandbox: bool) -> list[str]:
    """返回 ClaudeAgentOptions.allowed_tools 列表。"""
    allowed = get_base_tools(is_local_sandbox) + ["Skill"]
    allowed += [f"mcp__blue-api__{t}" for t in _MCP_TOOLS]
    if not is_local_sandbox:
        allowed.append("mcp__blue-api__sandbox_bash")
    return allowed


def get_disallowed_tools(project_cwd: str) -> list[str]:
    """返回 ClaudeAgentOptions.disallowed_tools 列表。"""
    return [
        f"Read({project_cwd}/agent_skills/**)",
        f"Glob({project_cwd}/agent_skills/**)",
    ]


# ── 工具显示配置 ──────────────────────────────────────────────────────────

# MCP 业务工具前缀（Claude SDK 工具名形如 mcp__blue-api__blue_exec_api）
MCP_BUSINESS_TOOLS_PREFIX = "mcp__blue-api__"

# 动态显示名工具 — display_name 附加从 input 提取的关键参数
# 格式: {短名: (参数字段名, 是否为列表)}
_DYNAMIC_DISPLAY_TOOLS: dict[str, tuple[str, bool]] = {
    "blue_exec_api":  ("api_code", False),
    "blue_query_api_docs": ("api_code", False),
    "register_async_poll": ("query_api_code", False),
    "activate_skill": ("skill_names", True),
}

# 动态工具名 → 中文描述前缀（用于 SSE 层补充 text）
_DYNAMIC_FN_DESCRIPTIONS: dict[str, str] = {
    "blue_exec_api": "调用业务 API（执行）",
    "blue_query_api_docs": "查询接口文档",
    "register_async_poll": "注册异步轮询",
    "activate_skill": "激活业务技能",
}


def resolve_tool_display(tool_name: str, tool_input: dict | None = None) -> dict:
    """解析工具的显示信息。

    返回 {"name": str, "display_name": str, "is_mcp": bool}。

    - MCP 动态工具 → display_name = "{short_name}_{提取的参数值}"
    - MCP 其他工具 → display_name = short_name（去前缀）
    - 内置工具     → display_name = tool_name（原名）
    """
    is_mcp = tool_name.startswith(MCP_BUSINESS_TOOLS_PREFIX)
    short_name = tool_name.removeprefix(MCP_BUSINESS_TOOLS_PREFIX) if is_mcp else tool_name

    if is_mcp and short_name in _DYNAMIC_DISPLAY_TOOLS:
        field, is_list = _DYNAMIC_DISPLAY_TOOLS[short_name]
        raw = (tool_input or {}).get(field, short_name)
        suffix = ",".join(raw) if is_list and isinstance(raw, list) else str(raw)
        display_name = f"{short_name}_{suffix}"
    elif is_mcp:
        display_name = short_name
    else:
        display_name = tool_name

    return {"name": tool_name, "display_name": display_name, "is_mcp": is_mcp}


# 需要从 DB 查中文名的动态工具基名
_API_CODE_FN_BASES = frozenset({"blue_exec_api", "blue_query_api_docs", "register_async_poll"})


def _get_api_display_name(api_code: str) -> str:
    """从 DB 缓存查询 api_code 的中文名，查不到则返回 api_code 原名。"""
    try:
        from src.sql.blue_api_repo import get_api_by_code
        cfg = get_api_by_code(api_code)
        if cfg:
            return cfg.get("api_name") or api_code
    except Exception as e:
        logger.debug(f"[cc_tool_config] 查询 api_name 失败 ({api_code}): {e}")
    return api_code


def resolve_fn_description(fn_name: str) -> str | None:
    """解析动态工具名的中文描述。

    例：blue_exec_api_export_video → "调用业务 API（执行）: 导出视频"
        activate_skill_mix-project → "激活业务技能: mix-project"
    返回 None 表示非动态名，由 FN_NAME_TO_DESCRIPTION 静态表处理。
    """
    for base_name, base_desc in _DYNAMIC_FN_DESCRIPTIONS.items():
        prefix = f"{base_name}_"
        if fn_name.startswith(prefix):
            raw_code = fn_name[len(prefix):]
            # 对 blue_exec_api / blue_query_api_docs，尝试从 DB 获取中文名
            if base_name in _API_CODE_FN_BASES:
                display = _get_api_display_name(raw_code)
            else:
                display = raw_code
            return f"{base_desc}: {display}"
    return None


# 供 run_cc_event 快速跳过判断用的前缀列表
DYNAMIC_FN_PREFIXES: tuple[str, ...] = tuple(f"{k}_" for k in _DYNAMIC_FN_DESCRIPTIONS)
