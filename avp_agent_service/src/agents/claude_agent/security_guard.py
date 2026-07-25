"""
Claude sub-agent 安全策略 — 路径沙箱、敏感路径拦截、Bash 重定向。

从 CcObserver 中独立出来，职责单一：
  - 非 local 沙箱模式下拦截 Bash，引导使用 sandbox_bash
  - 文件操作类工具的路径限制（session cwd 内 + 敏感路径排除）
  - Bash 命令中的敏感路径检测
"""
import logging
import os

from claude_agent_sdk.types import (
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
)

logger = logging.getLogger("avp_agent_service")


def create_security_hooks(
    session_cwd: str, is_local_sandbox: bool,
) -> list[HookMatcher]:
    """返回 PreToolUse 的安全拦截 HookMatcher 列表。

    Args:
        session_cwd: session 独立工作目录（realpath）
        is_local_sandbox: 是否为本地沙箱模式
    """
    # 允许访问的目录白名单（realpath 后做前缀匹配）
    _allowed_cwd = os.path.realpath(session_cwd) if session_cwd else ""
    # 放行 ~/.claude/projects/ 下当前 session 对应的子目录
    # Claude Code 将 cwd 路径中的 / 和 _ 都替换为 - 作为目录名
    _allowed_claude_dir = ""
    if _allowed_cwd:
        _claude_project_name = _allowed_cwd.replace("/", "-").replace("_", "-")
        _candidate = os.path.realpath(
            os.path.join(os.path.expanduser("~"), ".claude", "projects", _claude_project_name)
        )
        if os.path.isdir(_candidate):
            _allowed_claude_dir = _candidate
        else:
            # 规则不确定时，用 session_id 尾段扫描匹配兜底
            _cwd_tail = os.path.basename(_allowed_cwd)
            _projects_root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
            if os.path.isdir(_projects_root) and _cwd_tail:
                for name in os.listdir(_projects_root):
                    if _cwd_tail in name:
                        _allowed_claude_dir = os.path.realpath(
                            os.path.join(_projects_root, name)
                        )
                        break

    # 禁止访问的路径前缀（展开 ~ 后匹配）
    _home = os.path.expanduser("~")
    _sensitive_prefixes = tuple(
        os.path.normpath(p) for p in [
            os.path.join(_home, ".claude"),
            os.path.join(_home, ".ssh"),
            os.path.join(_home, ".aws"),
            os.path.join(_home, ".config"),
            os.path.join(_home, ".env"),
            "/etc/passwd", "/etc/shadow",
        ]
    )
    # 工具输入中可能携带路径的字段名（排除 Glob 的 pattern — 它是 glob 表达式不是路径）
    _PATH_KEYS = ("file_path", "path", "notebook_path")

    def _is_sensitive(raw_path: str) -> bool:
        """检查路径是否命中敏感前缀（当前 session 的 .claude/projects 子目录除外）。"""
        expanded = os.path.expanduser(raw_path)
        # 相对路径基于 session cwd 解析
        if not os.path.isabs(expanded) and _allowed_cwd:
            expanded = os.path.join(_allowed_cwd, expanded)
        normalized = os.path.normpath(expanded)
        # 当前 session 对应的 .claude/projects/{cwd} 白名单放行
        if _allowed_claude_dir and (
            normalized.startswith(_allowed_claude_dir + os.sep) or normalized == _allowed_claude_dir
        ):
            return False
        return normalized.startswith(_sensitive_prefixes)

    def _is_outside_sandbox(raw_path: str) -> bool:
        """检查路径是否在允许的目录之外。"""
        if not _allowed_cwd:
            return False  # 未配置 cwd 则不限制
        expanded = os.path.expanduser(raw_path)
        # 相对路径基于 session cwd 解析（而非进程 cwd）
        if not os.path.isabs(expanded):
            expanded = os.path.join(_allowed_cwd, expanded)
        resolved = os.path.realpath(expanded)
        # session 工作目录
        if resolved == _allowed_cwd or resolved.startswith(_allowed_cwd + os.sep):
            return False
        # ~/.claude/ 目录（skill 文件、项目配置等）
        if _allowed_claude_dir and (
            resolved == _allowed_claude_dir or resolved.startswith(_allowed_claude_dir + os.sep)
        ):
            return False
        return True

    async def _security_guard(
        hook_input: HookInput, tool_use_id: str | None, ctx: HookContext,
    ) -> HookJSONOutput:
        tool_name = hook_input.get("tool_name", "")
        tool_input = hook_input.get("tool_input") or {}

        # 非 local 沙箱模式：拦截 Bash，引导使用 sandbox_bash
        if tool_name == "Bash" and not is_local_sandbox:
            logger.info("[SecurityGuard] 非 local 模式，拦截 Bash → sandbox_bash")
            return {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason":
                        "当前为沙箱隔离模式，Bash 工具不可用。"
                        "请使用 sandbox_bash 工具（MCP）在安全沙箱中执行命令。",
                }
            }

        # 检查文件操作类工具的路径参数
        if tool_name in ("Read", "Glob", "Grep", "Edit", "Write"):
            for key in _PATH_KEYS:
                val = tool_input.get(key, "")
                if not val:
                    continue
                if _is_sensitive(val):
                    logger.warning(
                        f"[SecurityGuard] 拦截敏感路径访问: "
                        f"tool={tool_name} path={val}"
                    )
                    return {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason":
                                f"安全策略: 禁止访问敏感路径 {val}",
                        }
                    }
                if _is_outside_sandbox(val):
                    logger.warning(
                        f"[SecurityGuard] 拦截沙箱外路径访问: "
                        f"tool={tool_name} path={val} cwd={_allowed_cwd}"
                    )
                    return {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason":
                                f"安全策略: 只允许在工作目录 {_allowed_cwd} 内操作",
                        }
                    }

        # 检查 Bash 命令
        if tool_name == "Bash":
            cmd = tool_input.get("command", "")

            # 命令安全策略（复用 safe_bash_check，拦截 sudo/rm -rf 等高危操作）
            from src.tools.safe_bash_check import check_local
            safety_error = check_local(cmd)
            if safety_error:
                logger.warning(
                    f"[SecurityGuard] Bash 命令安全策略拒绝: {safety_error}"
                )
                return {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": safety_error,
                    }
                }

            # 敏感路径检测
            for prefix in _sensitive_prefixes:
                if prefix in cmd:
                    # 白名单: 当前 session 对应的 .claude/projects 子目录放行
                    if _allowed_claude_dir and _allowed_claude_dir.startswith(prefix):
                        # cmd 中出现的路径可能是白名单目录本身或其子路径
                        if _allowed_claude_dir in cmd:
                            continue
                    logger.warning(
                        f"[SecurityGuard] 拦截 Bash 敏感路径访问: cmd={cmd[:200]}"
                    )
                    return {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason":
                                "安全策略: Bash 命令涉及敏感路径",
                        }
                    }

        return {}

    return [HookMatcher(hooks=[_security_guard])]
