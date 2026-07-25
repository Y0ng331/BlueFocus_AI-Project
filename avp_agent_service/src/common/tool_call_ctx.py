"""
CCToolCallCtx — Claude Sub-Agent 工具调用上下文

  - 身份字段只读：user_uid / project_id 等创建后不可变，防止工具代码篡改
  - 对 AI 不可见：MCP schema 中不暴露此对象，仅在 call_tool 内部使用
"""
import logging
from typing import Any, Optional

logger = logging.getLogger("avp_agent_service")


class CCToolCallCtx:
    """Claude Sub-Agent 的工具调用上下文，承载 session 级身份和业务参数。

    生命周期：
      1. ClaudeSubAgent._run_async_impl 中从 ADK session.state 构造
      2. 注入 MCP Server，call_tool 时通过 ctx 属性取值
      3. PreToolUse hook 中也可访问（安全拦截等）
      4. 随 MCP Server 实例销毁

    核心字段创建后只读，extras 可读写（供工具间传递中间状态）。

    TODO: 以下 magic_vars 中的用户选中 ID 尚未纳入 ctx 管理，
          当 Claude 子 agent 的 MCP 工具需要访问时应补充为核心字段：
      - txt_id          文案/剧本 ID — 漫剧 agent 必需，混剪可选
      - story_board_id  故事板 ID — 混剪分镜相关工具需要
      - feishu_id       飞书表格 ID — 飞书数据同步场景
      - material_id     素材 ID — 素材操作工具需要
                        ⚠ 目前仅 run_async.py 的 MagicVarsDict 声明了此字段，
                        input.py 的 schema 缺失，需同步补齐
      - shooting_script_id  拍摄脚本 ID — mix_project_agent 会提取但无 schema 声明
                            ⚠ 两个 MagicVarsDict 均未声明，需补齐

    已有字段评估：
      - user_uid        ✅ JWT 身份，纯用户驱动，immutable 合理
      - project_id      ✅ 前端选中的项目，纯用户驱动，immutable 合理
      - session_id      ✅ 会话标识，基础设施级，immutable 合理
      - shooting_id     ✅ 前端选中的拍摄计划，纯用户驱动

    TODO(res_list): SSE 资产内容卡片 (data.res_list) 后端未正确对接前端协议
      现状：run.py 把 blue_api_client._build_ext_data 的 ext_data 原样 append 到
            res_list，ext_data 只含 {"operation": "query/update", "mix_project_id?": ...}
      前端期望的完整格式：
        {"id": int, "var_name": str, "var_type": str, "operation": str, "mix_project_id?": int}
        var_type 枚举: mix_project | story_board | feishu | image | video | audio
      差距：缺 id、var_name、var_type 三个字段，纯 query 操作也会触发空卡片
      修复方向：
        1. _build_ext_data 或 run.py 收集逻辑中，根据 api_code → 资源类型映射 +
           API 响应中的资源 id/name 构造完整资产条目
        2. query 类操作不产生资产变更，不应进入 res_list
        3. Claude 子 agent 侧（MCP 工具）同样需要对齐此协议
    """

    __slots__ = ("_data", "_extras")

    # 创建后不可变的核心字段
    _IMMUTABLE_KEYS = frozenset({"user_uid", "project_id", "session_id"})

    def __init__(
        self,
        *,
        user_uid: int | None = None,
        project_id: str | None = None,
        session_id: str | None = None,
        session_cwd: str = "",
        **extras: Any,
    ):
        self._data: dict[str, Any] = {
            "user_uid": user_uid,
            "project_id": project_id,
            "session_id": session_id,
            "session_cwd": session_cwd,
        }
        self._extras: dict[str, Any] = dict(extras)

    # ── 只读属性 ──────────────────────────────────────────────────────────

    @property
    def user_uid(self) -> int | None:
        return self._data["user_uid"]

    @property
    def project_id(self) -> str | None:
        return self._data["project_id"]

    @property
    def session_id(self) -> str | None:
        return self._data["session_id"]

    @property
    def session_cwd(self) -> str:
        return self._data["session_cwd"] or ""

    # ── extras: 工具间传递中间状态 ────────────────────────────────────────

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._data:
            return self._data[key]
        return self._extras.get(key, default)

    def set(self, key: str, value: Any) -> None:
        if key in self._IMMUTABLE_KEYS:
            raise ValueError(f"核心字段 '{key}' 不可修改")
        if key in self._data:
            self._data[key] = value
        else:
            self._extras[key] = value

    # ── 序列化（调试/日志用，脱敏） ───────────────────────────────────────

    def to_log_dict(self) -> dict[str, Any]:
        """返回脱敏后的字典，用于日志输出。"""
        d = dict(self._data)
        if d.get("user_uid") is not None:
            d["user_uid"] = f"***{str(d['user_uid'])[-4:]}"
        return d

    def __repr__(self) -> str:
        return f"CCToolCallCtx({self.to_log_dict()})"
