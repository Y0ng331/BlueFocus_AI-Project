"""
Blue API MCP 业务实现层

职责：所有与业务逻辑相关的实现，包括：
  - Skill 管理（加载、列表）
  - API 调用追踪（白名单、依赖校验）
  - 蓝色 API 调用（query / exec + 回调注入）
  - 脚本执行分发

MCP 工具声明层（schema / 路由）在 blue_api_mcp_server.py，不在此处。
"""
import json
import logging
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from .blue_api_client import call_api, blue_exec_api as _raw_exec_api
from .dto import RegisterAsyncPollInput
from src.sql.blue_api_repo import (
    get_api_by_code, get_apis_by_codes,
    list_api_categories as _repo_list_categories,
    get_apis_by_category as _repo_get_by_category,
)
from .code_executor import execute_python_script, execute_sandbox_command
from src.common.tool_call_ctx import CCToolCallCtx

logger = logging.getLogger("avp_agent_service")

# ── Skill 目录 ──────────────────────────────────────────────────────────────
from src.common.path_util import get_agent_skills_dir, get_user_skills_dir
BUILTIN_SKILLS_ROOT = get_agent_skills_dir()      # 内置（代码仓库，只读）
HOST_SKILLS_ROOT = get_user_skills_dir()           # 宿主机（运行时可写，按 user_uid 隔离）

# ── API 调用次数限制 ─────────────────────────────────────────────────────────
try:
    from conf import cnf as _cnf_for_limits
    _limit_cfg = _cnf_for_limits.dict.get("claude_model", {})
    DEFAULT_MAX_CALLS_PER_SESSION = int(_limit_cfg.get("max_calls_per_session", 200))
    DEFAULT_MAX_CALLS_PER_TURN = int(_limit_cfg.get("max_calls_per_turn", 30))
except Exception:
    DEFAULT_MAX_CALLS_PER_SESSION = 200
    DEFAULT_MAX_CALLS_PER_TURN = 30


# =============================================================================
# Skill 管理（双目录 + user_uid 隔离）
# =============================================================================

def _scan_skills_dir(root: str) -> List[Dict[str, str]]:
    """扫描单个 skill 根目录，返回 [{name, description, author?}]。"""
    skills = []
    if not root or not os.path.isdir(root):
        return skills
    for name in sorted(os.listdir(root)):
        skill_dir = os.path.join(root, name)
        if not os.path.isdir(skill_dir):
            continue
        description = name
        author = ""
        skill_md = os.path.join(skill_dir, "SKILL.md")
        if os.path.isfile(skill_md):
            try:
                with open(skill_md, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("description:"):
                            description = line.split(":", 1)[1].strip()
                        elif line.startswith("author:"):
                            author = line.split(":", 1)[1].strip()
                        if description != name and author:
                            break
            except Exception:
                pass
        skill_info: Dict[str, str] = {"name": name, "description": description}
        if author:
            skill_info["author"] = author
        skills.append(skill_info)
    return skills


# 仅限专属 agent 使用的 skill（不暴露给通用 claude_agent 的 list_skills / activate_skill）
_AGENT_ONLY_SKILLS = frozenset({
    "avp_skill_creator",  # 仅 ClaudeSkillCreatorAgent 可加载
})


def list_available_skills(user_uid: str | None = None) -> List[Dict[str, str]]:
    """合并内置 + 宿主机用户 skill 列表，同名时宿主机优先。"""
    skills: Dict[str, Dict[str, str]] = {}

    # 1. 内置 skills（公共）
    for s in _scan_skills_dir(BUILTIN_SKILLS_ROOT):
        if s["name"] in _AGENT_ONLY_SKILLS:
            continue
        skills[s["name"]] = {**s, "source": "builtin"}

    # 2. 宿主机 skills（按 user_uid 隔离）
    if HOST_SKILLS_ROOT and user_uid:
        user_dir = os.path.join(HOST_SKILLS_ROOT, str(user_uid))
        for s in _scan_skills_dir(user_dir):
            skills[s["name"]] = {**s, "source": "user"}

    return sorted(skills.values(), key=lambda x: x["name"])


def _resolve_skill_dir(
    skill_name: str,
    user_uid: str | None = None,
    session_cwd: str | None = None,
) -> str | None:
    """返回 skill 所在绝对路径。查找优先级: workspace > 宿主机用户 > 内置。"""
    # 1. session workspace（skill_creator 测试阶段）
    if session_cwd:
        candidate = os.path.join(session_cwd, "agent_skills", skill_name)
        if os.path.isdir(candidate):
            return candidate
    # 2. 宿主机用户目录（已发布的用户 skill）
    if HOST_SKILLS_ROOT and user_uid:
        candidate = os.path.join(HOST_SKILLS_ROOT, str(user_uid), skill_name)
        if os.path.isdir(candidate):
            return candidate
    # 3. 内置
    candidate = os.path.join(BUILTIN_SKILLS_ROOT, skill_name)
    if os.path.isdir(candidate):
        return candidate
    return None


def load_skill(
    skill_name: str,
    user_uid: str | None = None,
    session_cwd: str | None = None,
) -> Dict[str, Any]:
    """读取单个 skill 的 api.json + SKILL.md（含 sub_skill），返回解析结果。"""
    skill_dir = _resolve_skill_dir(skill_name, user_uid, session_cwd)
    if not skill_dir:
        return {"error": f"skill '{skill_name}' 不存在"}

    api_codes = []
    api_json = os.path.join(skill_dir, "api.json")
    if os.path.isfile(api_json):
        try:
            with open(api_json, encoding="utf-8") as f:
                api_codes = json.load(f)
            if not isinstance(api_codes, list):
                return {"error": f"{skill_name}/api.json 格式错误，应为字符串数组"}
        except Exception as e:
            return {"error": f"读取 {skill_name}/api.json 失败: {e}"}

    guide_parts = []
    skill_md = os.path.join(skill_dir, "SKILL.md")
    if os.path.isfile(skill_md):
        try:
            with open(skill_md, encoding="utf-8") as f:
                guide_parts.append(f.read())
        except Exception as e:
            logger.warning(f"读取 {skill_name}/SKILL.md 失败: {e}")

    for entry in sorted(os.listdir(skill_dir)):
        if not entry.startswith("sub_skill_"):
            continue
        sub_dir = os.path.join(skill_dir, entry)
        if not os.path.isdir(sub_dir):
            continue
        sub_md = os.path.join(sub_dir, "SKILL.md")
        if os.path.isfile(sub_md):
            try:
                with open(sub_md, encoding="utf-8") as f:
                    guide_parts.append(f.read())
            except Exception as e:
                logger.warning(f"读取 {skill_name}/{entry}/SKILL.md 失败: {e}")

    return {"api_codes": api_codes, "guide": "\n\n---\n\n".join(guide_parts)}


# =============================================================================
# API 调用追踪器
# =============================================================================

class BlueApiCallTracker:
    """Session 级调用记录：动态 api_code 白名单 + depends_on 校验 + per-API 调用次数限制。

    支持通过 to_state() / from_state() 与 ADK session.state 互持久化，
    实现跨 turn 的依赖追踪和调用计数。

    计数器（均为 per-API）：
      - _session_counts: {api_code: count} session 级累计（跨 turn 持久化）
      - _turn_counts: {api_code: count} 单轮计数（每次构造时重置）

    限制优先级：DB api_config 字段 > config.conf 全局默认值
    """

    def __init__(
        self,
        state: Dict[str, Any] | None = None,
        default_max_session: int = DEFAULT_MAX_CALLS_PER_SESSION,
        default_max_turn: int = DEFAULT_MAX_CALLS_PER_TURN,
    ):
        if state:
            self._succeeded: Set[str] = set(state.get("succeeded", []))
            self._queried: Set[str] = set(state.get("queried", []))
            self._active_codes: Set[str] = set(state.get("active_codes", []))
            self._wildcard: bool = state.get("wildcard", False)
            self._session_counts: Dict[str, int] = dict(state.get("session_counts", {}))
        else:
            self._succeeded = set()
            self._queried = set()
            self._active_codes = set()
            self._wildcard = False
            self._session_counts = {}
        self._turn_counts: Dict[str, int] = {}  # 每轮重置
        self._turn_interaction_count: int = 0    # 每轮交互表单提交次数（重置）
        self._default_max_session = default_max_session
        self._default_max_turn = default_max_turn

    def activate(self, api_codes: List[str]) -> None:
        if "*" in api_codes:
            self._wildcard = True
        else:
            self._active_codes.update(api_codes)

    @property
    def active_codes(self) -> Set[str]:
        return self._active_codes

    def record_success(self, api_code: str) -> None:
        self._succeeded.add(api_code)
        self._session_counts[api_code] = self._session_counts.get(api_code, 0) + 1
        self._turn_counts[api_code] = self._turn_counts.get(api_code, 0) + 1

    def record_query(self, api_code: str) -> None:
        """记录该 api_code 已被 query 调用过（exec 前置条件）。"""
        self._queried.add(api_code)

    def check_call_limit(self, api_code: str, api_config: Dict[str, Any]) -> str | None:
        """检查单个 API 是否超出调用次数限制。

        限制值优先从 api_config（DB）读取，为 None/0 时降级用 config.conf 全局默认值。
        返回错误消息或 None。
        """
        # per-session 限制
        max_session = api_config.get("max_calls_per_session") or self._default_max_session
        session_count = self._session_counts.get(api_code, 0)
        if max_session and session_count >= max_session:
            return (
                f"API '{api_code}' 已达 session 级调用上限（{max_session}次），"
                f"请结束当前会话后重新开始。"
            )
        # per-turn 限制
        max_turn = api_config.get("max_calls_per_turn") or self._default_max_turn
        turn_count = self._turn_counts.get(api_code, 0)
        if max_turn and turn_count >= max_turn:
            return (
                f"API '{api_code}' 已达单轮调用上限（{max_turn}次），"
                f"请总结当前进展后在下一轮继续。"
            )
        return None

    def check_depends(self, api_config: Dict[str, Any]) -> str | None:
        depends_on = api_config.get("depends_on") or []
        missing = [dep for dep in depends_on if dep not in self._succeeded]
        if missing:
            return (
                f"前置依赖未满足: 调用 {api_config['api_code']} 之前必须先成功调用 "
                f"[{', '.join(missing)}]，请先调用这些 API 后再重试。"
            )
        return None

    def to_state(self) -> Dict[str, Any]:
        """导出为可 JSON 序列化的 dict，存入 ADK session.state。"""
        return {
            "succeeded": sorted(self._succeeded),
            "queried": sorted(self._queried),
            "active_codes": sorted(self._active_codes),
            "wildcard": self._wildcard,
            "session_counts": self._session_counts,
        }


# =============================================================================
# 回调辅助
# =============================================================================

def _get_callback_base_url() -> str:
    try:
        from conf import cnf
        return cnf.dict.get("service", {}).get("callback_base_url", "").strip().rstrip("/")
    except Exception:
        return ""


def _create_callback_record(
    token: str, session_id: str, user_uid: int,
    app_name: str, api_code: str, request_payload: dict,
    expire_hours: int = 24,
) -> bool:
    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAgentCallback

        now = datetime.now(timezone.utc)
        record = CcAgentCallback(
            callback_token=token, session_id=session_id, user_uid=user_uid,
            app_name=app_name, api_code=api_code, request_payload=request_payload,
            status="pending", create_time=now, expire_time=now + timedelta(hours=expire_hours),
        )
        with SessionLocal() as db:
            db.add(record)
            db.commit()
        logger.info(f"[MCP] callback record created: token={token}, api_code={api_code}")
        return True
    except Exception as e:
        logger.error(f"[MCP] 创建回调记录失败: {e}")
        return False


def _update_callback_api_response(token: str, api_response: dict) -> None:
    """将 exec API 的返回结果回写到回调记录，供回调到达时提供上下文。"""
    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAgentCallback

        with SessionLocal() as db:
            row = db.query(CcAgentCallback).filter(
                CcAgentCallback.callback_token == token,
            ).first()
            if row:
                row.api_response = api_response
                db.commit()
    except Exception as e:
        logger.error(f"[MCP] 更新回调 api_response 失败: {e}")


# =============================================================================
# 工具业务实现
# =============================================================================

def check_api_access(
    api_code: str, ctx: CCToolCallCtx | None, tracker: BlueApiCallTracker,
    *, require_query_first: bool = False, skip_depends: bool = False,
) -> tuple[dict | None, dict | None]:
    """校验 ctx / 白名单 / 依赖。返回 (error, api_config)。

    成功: (None, api_config)  —  调用方可直接使用 api_config，避免二次查库。
    失败: (error_dict, None)

    require_query_first: 为 True 时要求该 api_code 已被 blue_query_api_docs 成功调用过。
    skip_depends: 为 True 时跳过 depends_on 检查（query 路径使用）。
    """
    if ctx is None or ctx.user_uid is None:
        return {"error": "session 上下文缺少 user_uid，无法调用 API"}, None
    if not tracker._wildcard and api_code not in tracker.active_codes:
        return {"error": f"api_code '{api_code}' 尚未激活。请先通过 list_skills 查看可用 skill，调用 activate_skill 激活后，阅读 SKILL.md 了解完整操作流程和参数要求，再调用 API。"}, None
    if require_query_first and api_code not in tracker._queried:
        return {
            "error": (
                f"禁止直接调用 exec API '{api_code}'。"
                f"请先使用 blue_query_api_docs 查询该接口以了解当前数据状态和参数结构，再执行写操作。"
            )
        }, None
    api_config = get_api_by_code(api_code)
    if not api_config:
        return {"error": f"API '{api_code}' 未在数据库注册表中找到"}, None
    if not skip_depends:
        dep_error = tracker.check_depends(api_config)
        if dep_error:
            return {"error": dep_error}, None
    limit_error = tracker.check_call_limit(api_code, api_config)
    if limit_error:
        return {"error": limit_error}, None
    return None, api_config


def _copy_skill_to_workspace(skill_name: str, skill_dir: str, session_cwd: str) -> bool:
    """将 skill 目录复制到 session_cwd/.claude/skills/{skill_name}/。

    排除 api.json（服务端白名单配置，不给 Claude 看）。
    返回是否成功。
    """
    dst_dir = os.path.join(session_cwd, ".claude", "skills", skill_name)
    try:
        shutil.copytree(
            skill_dir, dst_dir, dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("api.json"),
        )
        logger.info(f"[MCP] skill '{skill_name}' 已复制到 {dst_dir}")
        return True
    except Exception as e:
        logger.error(f"[MCP] 复制 skill '{skill_name}' 到工作目录失败: {e}")
        return False


def do_activate_skill(
    skill_names: list[str],
    tracker: BlueApiCallTracker,
    session_cwd: str = "",
    user_uid: str | None = None,
) -> dict:
    """激活 skill：更新 tracker 白名单 + 复制 skill 文件到 session 工作目录。"""
    activated, errors, all_codes = [], [], []
    skill_paths: list[str] = []

    for sname in skill_names:
        if sname in _AGENT_ONLY_SKILLS and not tracker._wildcard:
            errors.append(f"skill '{sname}' 不可通过此接口激活")
            continue
        loaded = load_skill(sname, user_uid=user_uid, session_cwd=session_cwd)
        if "error" in loaded:
            errors.append(loaded["error"])
            continue
        codes = loaded["api_codes"]
        tracker.activate(codes)
        all_codes.extend(codes)
        activated.append(sname)
        # 复制 skill 文件到 session_cwd/.claude/skills/，让 CLI 原生加载
        if session_cwd:
            skill_dir = _resolve_skill_dir(sname, user_uid, session_cwd)
            if skill_dir:
                if _copy_skill_to_workspace(sname, skill_dir, session_cwd):
                    skill_paths.append(os.path.join(session_cwd, ".claude", "skills", sname))

    if all_codes:
        get_apis_by_codes(all_codes)  # 预热缓存，后续 build_api_list_description 直接命中

    result: dict[str, Any] = {"activated_skills": activated, "unlocked_api_codes": all_codes}
    if skill_paths:
        result["skill_dirs"] = skill_paths
        result["message"] = (
            f"已激活 {', '.join(activated)}，技能文件已复制到以下目录，"
            "请用 Read 工具读取目录下的 SKILL.md 获取详细操作指引。"
        )
    if errors:
        result["errors"] = errors

    logger.info(f"[MCP] activate_skill {activated} → {all_codes}")
    return result


def _enrich_error_with_schema(result: dict, api_code: str, api_config: dict | None = None) -> None:
    """API 调用报错时，附带 request_schema 帮助 AI 修正参数。"""
    if api_config is None:
        api_config = get_api_by_code(api_code)
    if not api_config:
        return
    schema = api_config.get("request_schema")
    if schema:
        result["request_schema_hint"] = schema


def _inject_ctx_defaults(params: dict, ctx: CCToolCallCtx) -> dict:
    """将 ctx 中的 project_id / user_uid 自动补入请求参数（AI 未提供时）。"""
    if ctx.project_id and "project_id" not in params:
        params["project_id"] = ctx.project_id
    if ctx.user_uid is not None and "user_uid" not in params:
        params["user_uid"] = ctx.user_uid
    return params


def query_api_schema(api_code: str, tracker: BlueApiCallTracker,
                     api_config: dict | None = None) -> dict:
    """从本地 DB 返回 api_code 的接口文档（schema）。调用方需先 check_api_access。

    不会调用远程 API，仅返回注册表中存储的 request_schema / response_schema 等信息，
    供 AI 了解参数结构后再调用 blue_exec_api。

    api_config: 可选，由 check_api_access 返回。省去二次查库。
    """
    if api_config is None:
        api_config = get_api_by_code(api_code)
    if not api_config:
        return {"error": f"API '{api_code}' 未在注册表中找到"}

    # 构建文档信息返回给 AI
    docs = {
        "api_code": api_code,
        "api_name": api_config.get("api_name", ""),
        "api_type": api_config.get("api_type", ""),
        "http_method": api_config.get("http_method", ""),
        "operation": api_config.get("operation", ""),
        "description": api_config.get("description", ""),
        "request_schema": api_config.get("request_schema"),
        "response_schema": api_config.get("response_schema"),
        "depends_on": api_config.get("depends_on", []),
        "callback_enabled": api_config.get("callback_enabled", False),
        "poll_query_api": api_config.get("poll_query_api"),
    }
    tracker.record_query(api_code)
    return {"code": 0, "message": "接口文档查询成功", "data": docs}


def do_exec_api(
    api_code: str, body: dict, ctx: CCToolCallCtx,
    tracker: BlueApiCallTracker, api_config: dict | None = None,
) -> dict:
    """执行操作 API 调用，含回调注入。调用方需先 check_api_access。

    api_config: 可选，由 check_api_access 返回。省去二次查库。
    """
    callback_headers: dict[str, str] = {}
    callback_params: dict[str, str] = {}
    callback_token: str | None = None
    if api_config is None:
        api_config = get_api_by_code(api_code)

    callback_config = api_config.get("callback_config") if api_config else None
    callback_enabled = api_config.get("callback_enabled", False) if api_config else False
    if callback_enabled and callback_config and ctx:
        base_url = _get_callback_base_url()
        if base_url:
            from src.actions.callback import get_callback_url_path
            callback_token = uuid.uuid4().hex
            callback_url = base_url + get_callback_url_path(callback_token)
            _create_callback_record(
                token=callback_token, session_id=ctx.session_id, user_uid=ctx.user_uid,
                app_name="avp", api_code=api_code, request_payload=body,
            )

            inject = callback_config.get("inject", "header")
            key = callback_config.get("key", "X-Callback-Url")

            if inject == "header":
                callback_headers[key] = callback_url
            elif inject in ("body", "query"):
                callback_params[key] = callback_url

            logger.info(f"[MCP] 注入回调 inject={inject} key={key} url={callback_url}")
        else:
            logger.warning("[MCP] callback_config 已配置但 callback_base_url 未设置")

    result = _raw_exec_api(
        user_uid=ctx.user_uid, api_code=api_code, body=_inject_ctx_defaults(body, ctx),
        extra_headers=callback_headers or None,
        callback_params=callback_params or None,
    )
    if "error" not in result:
        tracker.record_success(api_code)
        if callback_enabled and callback_config:
            # 回写 API 返回结果到回调记录，供回调到达时提供上下文
            if callback_token:
                _update_callback_api_response(callback_token, result)
            result["callback_enabled"] = True
            result["callback_hint"] = "已注入回调，任务完成后系统会自动通知，无需主动轮询"
        # 异步轮询提示：exec API 配置了 poll_query_api 但未启用回调时，提示 AI 注册轮询
        poll_query_api = api_config.get("poll_query_api") if api_config else None
        if poll_query_api and not result.get("callback_enabled"):
            result["async_poll_hint"] = {
                "paired_query_api": poll_query_api,
                "message": (
                    f"此 API 是异步任务但未配置回调，建议紧接着调用 register_async_poll，"
                    f"query_api_code='{poll_query_api}'，由系统后台轮询并在完成时自动唤醒你。"
                    f"随后立即结束当前轮次。"
                ),
            }
    else:
        _enrich_error_with_schema(result, api_code, api_config)
    return result


async def do_run_script(script_path: str, ctx: CCToolCallCtx, script_args: list[str] | None = None) -> dict:
    """在沙箱子进程中执行 Python 脚本。"""
    if ctx is None or ctx.user_uid is None:
        return {"error": "session 上下文缺少 user_uid，无法执行脚本"}

    def tool_dispatcher(tool_name: str, dispatch_args: dict):
        body = dispatch_args.get("body", {})
        _inject_ctx_defaults(body, ctx)
        if tool_name == "blue_exec_api":
            return _raw_exec_api(
                user_uid=ctx.user_uid, api_code=dispatch_args.get("api_code", ""),
                body=body,
            )
        else:
            return _raw_exec_api(
                user_uid=ctx.user_uid, api_code=tool_name,
                body=body,
            )

    return await execute_python_script(
        script_path=script_path, tool_dispatcher=tool_dispatcher, ctx=ctx,
        script_args=script_args,
    )


async def do_sandbox_bash(command: str, ctx: CCToolCallCtx) -> dict:
    """在沙箱中执行 shell 命令（非 local 模式下替代原生 Bash）。"""
    if ctx is None:
        return {"error": "session 上下文缺失"}

    return await execute_sandbox_command(command=command, ctx=ctx)


def build_api_list_description(tracker: BlueApiCallTracker) -> str:
    """构建已激活 api_code 的描述文本，供工具描述动态拼接。"""
    if tracker._wildcard:
        return "  - [*] wildcard 模式：所有已注册 API 均可调用"
    active = sorted(tracker.active_codes)
    if not active:
        return ""
    configs = get_apis_by_codes(active)
    config_map = {c["api_code"]: c for c in configs}
    lines = []
    for code in active:
        cfg = config_map.get(code, {})
        deps = cfg.get("depends_on") or []
        dep_str = f" (需先调用: {', '.join(deps)})" if deps else ""
        cb_str = " [支持回调]" if cfg.get("callback_enabled") and cfg.get("callback_config") else ""
        desc = cfg.get("description") or cfg.get("api_name") or code
        lines.append(f"  - {code}: {desc}{dep_str}{cb_str}")
    return "\n".join(lines)


# =============================================================================
# 异步轮询注册 / 取消
# =============================================================================

def register_async_poll_impl(inp: RegisterAsyncPollInput, ctx: CCToolCallCtx) -> dict:
    """注册后台异步轮询任务。

    注册前会立即执行一次 query API 调用（fail-fast）：
      - API 不可达 / 参数错误 → 直接返回 error，AI 可当场修正
      - 条件已经命中（任务秒完成）→ 直接返回结果，无需注册轮询
      - 条件未命中 → 正常注册，后台继续轮询

    delay_minutes > 0 时，preflight 仍然执行（验证可达性），
    但首次轮询延迟到指定分钟后才开始。
    """
    if ctx is None or ctx.user_uid is None:
        return {"error": "session 上下文缺少 user_uid，无法注册轮询"}
    if ctx.session_id is None:
        return {"error": "session 上下文缺少 session_id，无法注册轮询"}

    if not inp.query_api_code:
        return {"error": "缺少 query_api_code 参数"}
    if not inp.completion_config:
        return {"error": "缺少 completion_config 参数"}

    query_params = inp.query_params or {}
    _inject_ctx_defaults(query_params, ctx)

    poll_interval = max(10, min(inp.poll_interval, 600))
    max_polls = max(1, min(inp.max_polls, 300))
    delay_minutes = max(0, min(inp.delay_minutes, 120))

    # 验证 query_api_code 存在
    query_api_config = get_api_by_code(inp.query_api_code)
    if not query_api_config:
        return {"error": f"query_api_code '{inp.query_api_code}' 未在注册表中找到"}

    now = datetime.now(timezone.utc)

    # ── preflight：立即执行一次查询，验证 API 可达 + 参数正确 ──
    try:
        preflight_result = call_api(
            query_api_config, ctx.user_uid, dict(query_params),
        )
    except Exception as e:
        return {
            "error": f"注册失败（preflight 调用异常）: query_api_code='{inp.query_api_code}' → {e}",
            "hint": "请检查 query_api_code 和 query_params 是否正确。",
        }

    if isinstance(preflight_result, dict) and "error" in preflight_result:
        return {
            "error": f"注册失败（preflight 查询返回错误）: {preflight_result['error']}",
            "preflight_response": preflight_result,
            "hint": "query API 调用失败，请检查 api_code 是否已激活、参数是否正确。",
        }

    # preflight 成功 → 检查条件是否已经命中（任务可能秒完成）
    from src.async_poll.condition import evaluate
    already_matched, match_summary = evaluate(inp.completion_config, preflight_result)
    if already_matched:
        logger.info(
            f"[MCP] async poll skip: preflight already matched ({match_summary}), "
            f"query={inp.query_api_code}"
        )
        return {
            "already_completed": True,
            "match_summary": match_summary,
            "query_response": preflight_result,
            "message": f"任务已经完成（{match_summary}），无需注册轮询，请直接处理结果。",
        }

    # ── preflight 通过，条件未命中 → 注册后台轮询 ──
    if delay_minutes > 0:
        next_poll_time = now + timedelta(minutes=delay_minutes)
    else:
        next_poll_time = now + timedelta(seconds=poll_interval)

    poll_id = uuid.uuid4().hex
    expire_time = next_poll_time + timedelta(seconds=poll_interval * max_polls + 300)

    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAsyncPoll

        record = CcAsyncPoll(
            poll_id=poll_id,
            session_id=ctx.session_id,
            user_uid=ctx.user_uid,
            app_name="avp",
            exec_api_code=inp.exec_api_code,
            exec_api_response=inp.exec_api_response,
            query_api_code=inp.query_api_code,
            query_params=query_params,
            poll_interval=poll_interval,
            max_polls=max_polls,
            poll_count=1,  # preflight 算第一次
            next_poll_time=next_poll_time,
            completion_config=inp.completion_config,
            context_message=inp.context_message,
            status="polling",
            last_poll_result=_truncate_preflight(preflight_result),
            create_time=now,
            expire_time=expire_time,
        )
        with SessionLocal() as db:
            db.add(record)
            db.commit()

        delay_info = f", delay={delay_minutes}min" if delay_minutes > 0 else " (preflight passed, condition not yet met)"
        logger.info(
            f"[MCP] async poll registered: poll_id={poll_id}, "
            f"query={inp.query_api_code}, interval={poll_interval}s, max={max_polls}{delay_info}"
        )

        result = {
            "poll_id": poll_id,
            "query_api_code": inp.query_api_code,
            "poll_interval": poll_interval,
            "max_polls": max_polls,
            "estimated_max_wait_seconds": poll_interval * max_polls,
            "message": "后台轮询已注册，请立即结束当前轮次，系统将在任务完成后自动唤醒 session 继续工作。",
        }
        if delay_minutes > 0:
            result["delay_minutes"] = delay_minutes
            result["first_poll_at"] = next_poll_time.isoformat()
            result["preflight_status"] = f"延迟 {delay_minutes} 分钟后开始首次轮询"
        else:
            result["preflight_status"] = "API 可达，条件尚未命中，已进入后台轮询"
        return result
    except Exception as e:
        logger.error(f"[MCP] 注册异步轮询失败: {e}", exc_info=True)
        return {"error": f"注册异步轮询失败: {e}"}


def _truncate_preflight(result: dict, max_len: int = 4096) -> dict:
    """截断 preflight 结果再存入 DB。"""
    s = json.dumps(result, ensure_ascii=False, default=str)
    if len(s) <= max_len:
        return result
    return {"_truncated": True, "preview": s[:max_len]}


def cancel_async_poll_impl(poll_id: str, ctx: CCToolCallCtx) -> dict:
    """取消后台异步轮询任务。"""
    if not poll_id:
        return {"error": "缺少 poll_id 参数"}

    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAsyncPoll

        with SessionLocal() as db:
            row = db.query(CcAsyncPoll).filter(
                CcAsyncPoll.poll_id == poll_id,
            ).first()
            if not row:
                return {"error": f"poll_id '{poll_id}' 不存在"}
            if ctx and ctx.session_id and row.session_id != ctx.session_id:
                return {"error": "无权取消其他 session 的轮询任务"}
            if row.status != "polling":
                return {"error": f"任务状态为 {row.status}，无法取消"}
            row.status = "cancelled"
            row.complete_time = datetime.now(timezone.utc)
            db.commit()

        logger.info(f"[MCP] async poll cancelled: poll_id={poll_id}")
        return {"cancelled": True, "poll_id": poll_id}
    except Exception as e:
        logger.error(f"[MCP] 取消异步轮询失败: {e}")
        return {"error": f"取消异步轮询失败: {e}"}


# =============================================================================
# API 分类浏览 + Skill 发布（skill_creator agent 专属，通过独立 MCP server 隔离）
# =============================================================================


def list_api_categories_impl() -> dict:
    """返回 API 分类列表。"""
    categories = _repo_list_categories()
    return {"categories": categories, "total": len(categories)}


def browse_apis_impl(category: str) -> dict:
    """按分类浏览已注册的 API 列表。"""
    apis = _repo_get_by_category(category)
    return {"category": category, "apis": apis, "count": len(apis)}


# =============================================================================
# Skill 发布（skill_creator 使用）
# =============================================================================

def do_publish_skill(skill_name: str, ctx: CCToolCallCtx) -> dict:
    """将 session workspace 中的 skill 目录发布到宿主机 avp_agent_skills/{user_uid}/。"""
    if not HOST_SKILLS_ROOT:
        return {"error": "未配置宿主机 skill 目录（avp_agent_skills_dir），无法发布"}
    if ctx is None or ctx.user_uid is None:
        return {"error": "session 上下文缺少 user_uid，无法发布"}
    if not ctx.session_cwd:
        return {"error": "session 工作目录未设置"}
    # 校验 skill_name 防止路径穿越
    if not re.match(r'^[A-Za-z0-9][A-Za-z0-9_-]*$', skill_name):
        return {"error": f"skill 名称 '{skill_name}' 不合法，只允许字母、数字、下划线和连字符"}

    src = os.path.join(ctx.session_cwd, "agent_skills", skill_name)
    if not os.path.isdir(src):
        return {"error": f"workspace 中未找到 agent_skills/{skill_name}，请先用 Write 工具创建 skill 文件"}

    # 基本校验：必须有 SKILL.md 和 api.json
    if not os.path.isfile(os.path.join(src, "SKILL.md")):
        return {"error": f"skill '{skill_name}' 缺少 SKILL.md"}
    if not os.path.isfile(os.path.join(src, "api.json")):
        return {"error": f"skill '{skill_name}' 缺少 api.json"}

    dst = os.path.join(HOST_SKILLS_ROOT, str(ctx.user_uid), skill_name)
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copytree(src, dst, dirs_exist_ok=True)
        logger.info(f"[MCP] skill '{skill_name}' published to {dst}")
        return {
            "published": True,
            "skill_name": skill_name,
            "path": dst,
            "message": f"技能 '{skill_name}' 已发布到宿主机，后续 session 可通过 list_skills 发现并 activate_skill 激活。",
        }
    except Exception as e:
        logger.error(f"[MCP] publish skill '{skill_name}' failed: {e}")
        return {"error": f"发布失败: {e}"}
