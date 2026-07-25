"""
项目路径工具 — 基于 __file__ 定位项目根目录，提供各关键路径的统一访问。

所有路径均通过项目根目录派生，不依赖运行时 CWD，确保容器内和本地开发一致。
运行时可配置路径（session_dir、user_skills_dir）从 conf/config.conf 读取，
缺省时回退到项目根下的默认位置。
"""
import os
import logging

logger = logging.getLogger("avp_agent_service")

# src/common/path_util.py → 往上 3 级 = 项目根
_PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

# ── 从配置文件读取运行时路径 ──
try:
    from conf import cnf
    _claude_cfg = cnf.dict.get("claude_model", {})
except Exception:
    _claude_cfg = {}


# =============================================================================
# 静态路径（基于项目根，build time 确定）
# =============================================================================

def get_project_root() -> str:
    """项目根目录（/app 或本地 checkout 根）。"""
    return _PROJECT_ROOT


def get_agent_skills_dir() -> str:
    """内置 skill 目录：{root}/agent_skills/。"""
    return os.path.join(_PROJECT_ROOT, "agent_skills")


def get_conf_dir() -> str:
    """配置文件目录：{root}/conf/。"""
    return os.path.join(_PROJECT_ROOT, "conf")


def get_claude_settings_path() -> str:
    """Claude Code CLI settings 模板：{root}/conf/claude_settings.json。"""
    return os.path.join(_PROJECT_ROOT, "conf", "claude_settings.json")


def get_conf_path(filename: str) -> str:
    """获取 conf/ 下指定文件的绝对路径。"""
    return os.path.normpath(os.path.join(_PROJECT_ROOT, "conf", filename))


# =============================================================================
# 运行时路径（从 config.conf 读取，缺省回退项目根）
# =============================================================================

def get_cc_session_dir() -> str:
    """CC session 工作目录基础路径。
    config: [claude_model] claude_sdk_session_dir
    默认: {root}/cc_sessions/
    """
    configured = os.path.expanduser(
        _claude_cfg.get("claude_sdk_session_dir", "").strip()
    )
    return configured or os.path.join(_PROJECT_ROOT, "cc_sessions")


def get_user_skills_dir() -> str:
    """宿主机用户 skill 目录（按 user_uid 隔离）。
    config: [claude_model] avp_agent_skills_dir
    默认: 空字符串（未配置则不启用）
    """
    configured = os.path.expanduser(
        _claude_cfg.get("avp_agent_skills_dir", "").strip()
    )
    return configured or ""
