"""
CcObserver — CC 工具调用观测器（纯观测，不含安全策略）

设计原则：
  - think_before 桥接：从 AssistantMessage 的 ThinkingBlock 提前收集思考内容，
    以 ToolUseBlock.id（即 tool_use_id）为键存入 think_map。
    PreToolUse hook 回调时按相同 tool_use_id 取出，附加到 cc_tool_call_log 行。
  - 非阻塞：所有 DB 写操作通过 asyncio.to_thread 在线程池执行，不阻塞事件循环。
  - 失败静默：任何 DB 异常只打 warning，不影响主流程。

安全策略已独立至 security_guard.py。
"""
import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from claude_agent_sdk import AssistantMessage, ResultMessage, ThinkingBlock, ToolUseBlock
from claude_agent_sdk.types import (
    HookContext,
    HookEvent,
    HookInput,
    HookJSONOutput,
    HookMatcher,
)

logger = logging.getLogger("avp_agent_service")

# blue api 动态执行工具名（需要额外记录 api_code / api_body / api_response）
_BLUE_API_TOOLS = frozenset({
    "mcp__blue-api__blue_query_api_docs",
    "mcp__blue-api__blue_exec_api",
})


class CcObserver:
    """
    观测一次 ClaudeSubAgent turn 的工具调用链路。

    生命周期：
      1. observe_turn_start(prompt)         ← before client.query()
      2. observe_assistant_message(message) ← on each AssistantMessage (sync, 纯内存)
      3. make_hooks()                       ← 注入 ClaudeAgentOptions.hooks
      4. observe_turn_end(result)           ← on ResultMessage
    """

    def __init__(self, session_id: str, agent_name: str):
        self._session_id = session_id
        self._agent_name = agent_name
        self._turn_log_id: int | None = None
        self._call_seq: int = 0
        # tool_use_id → preceding think text (keyed by ToolUseBlock.id)
        self._think_map: dict[str, str] = {}
        # pending think not yet assigned to a tool_use_id
        self._pending_think: str = ""
        # tool_use_id → cc_tool_call_log.id (set in PreToolUse, read in Post*)
        self._row_id_map: dict[str, int] = {}
        # tool_use_id → tool_name (set in PreToolUse, read in Post*)
        self._tool_name_map: dict[str, str] = {}

    # ── Message-stream callbacks (called from _run_async_impl) ──────────────

    def observe_assistant_message(self, message: AssistantMessage) -> None:
        """
        从 AssistantMessage 中提取 ThinkingBlock 内容，并按 tool_use_id 建立映射。
        同步纯内存操作，不阻塞事件循环。
        """
        for block in message.content:
            if isinstance(block, ThinkingBlock) and block.thinking:
                self._pending_think += block.thinking + "\n"
            elif isinstance(block, ToolUseBlock):
                think = self._pending_think.strip()
                if think:
                    self._think_map[block.id] = think
                self._pending_think = ""

    async def observe_turn_start(self, prompt: str) -> None:
        """在 client.query() 前调用，创建 cc_turn_log 行并记录 _turn_log_id。"""
        await asyncio.to_thread(self._db_create_turn, prompt)

    async def observe_turn_end(self, result: ResultMessage) -> None:
        """在 ResultMessage 时调用，更新 cc_turn_log 行的完成状态。"""
        if self._turn_log_id is None:
            return
        await asyncio.to_thread(self._db_update_turn, result)

    def make_hooks(self) -> dict[HookEvent, list[HookMatcher]]:
        """返回观测记录 hooks（不含安全拦截，安全策略由 security_guard.py 提供）。"""
        observer = self

        async def _pre_tool_use(
            hook_input: HookInput, tool_use_id: str | None, ctx: HookContext
        ) -> HookJSONOutput:
            tuid = hook_input.get("tool_use_id") or tool_use_id or ""
            await asyncio.to_thread(observer._db_create_tool_call, hook_input, tuid)
            return {}

        async def _post_tool_use(
            hook_input: HookInput, tool_use_id: str | None, ctx: HookContext
        ) -> HookJSONOutput:
            tuid = hook_input.get("tool_use_id") or tool_use_id or ""
            await asyncio.to_thread(
                observer._db_update_tool_call,
                tuid,
                hook_input.get("tool_response"),
                False,
                None,
            )
            return {}

        async def _post_tool_use_failure(
            hook_input: HookInput, tool_use_id: str | None, ctx: HookContext
        ) -> HookJSONOutput:
            tuid = hook_input.get("tool_use_id") or tool_use_id or ""
            await asyncio.to_thread(
                observer._db_update_tool_call,
                tuid,
                None,
                True,
                hook_input.get("error", ""),
            )
            return {}

        return {
            "PreToolUse": [HookMatcher(hooks=[_pre_tool_use])],
            "PostToolUse": [HookMatcher(hooks=[_post_tool_use])],
            "PostToolUseFailure": [HookMatcher(hooks=[_post_tool_use_failure])],
        }

    # ── Sync DB helpers (run via asyncio.to_thread) ──────────────────────────

    def _db_create_turn(self, prompt: str) -> None:
        try:
            from src.sql.database import SessionLocal
            from src.sql.models import CcAgentTurnLog as CcTurnLog

            with SessionLocal() as db:
                row = CcTurnLog(
                    session_id=self._session_id,
                    agent_name=self._agent_name,
                    user_prompt=prompt[:4000],
                    create_time=datetime.now(timezone.utc),
                )
                db.add(row)
                db.commit()
                db.refresh(row)
                self._turn_log_id = row.id
        except Exception as e:
            logger.warning(f"[CcObserver] _db_create_turn 失败: {e}")

    def _db_update_turn(self, result: ResultMessage) -> None:
        if self._turn_log_id is None:
            return
        try:
            from src.sql.database import SessionLocal
            from src.sql.models import CcAgentTurnLog as CcTurnLog

            with SessionLocal() as db:
                db.query(CcTurnLog).filter(CcTurnLog.id == self._turn_log_id).update({
                    "num_turns": result.num_turns,
                    "stop_reason": result.stop_reason,
                    "is_error": result.is_error,
                    "total_cost_usd": result.total_cost_usd,
                    "end_time": datetime.now(timezone.utc),
                })
                db.commit()
        except Exception as e:
            logger.warning(f"[CcObserver] _db_update_turn 失败: {e}")

    def _db_create_tool_call(self, hook_input: HookInput, tool_use_id: str) -> None:
        if self._turn_log_id is None:
            return
        try:
            from src.sql.database import SessionLocal
            from src.sql.models import CcAgentToolCallLog as CcToolCallLog

            self._call_seq += 1
            think = self._think_map.pop(tool_use_id, None)
            tool_name = hook_input.get("tool_name", "")
            tool_input = hook_input.get("tool_input") or {}

            # blue api 专属字段
            api_code = None
            api_body = None
            if tool_name in _BLUE_API_TOOLS and isinstance(tool_input, dict):
                api_code = tool_input.get("api_code")
                api_body = tool_input.get("body") or tool_input.get("params")

            with SessionLocal() as db:
                row = CcToolCallLog(
                    turn_id=self._turn_log_id,
                    session_id=self._session_id,
                    seq=self._call_seq,
                    tool_use_id=tool_use_id,
                    tool_name=tool_name,
                    think_before=think,
                    input_params=tool_input,
                    api_code=api_code,
                    api_body=api_body,
                    create_time=datetime.now(timezone.utc),
                )
                db.add(row)
                db.commit()
                db.refresh(row)
                self._row_id_map[tool_use_id] = row.id
                # 记录 tool_name 供 PostToolUse 判断是否需要解析 api_response
                self._tool_name_map[tool_use_id] = tool_name
        except Exception as e:
            logger.warning(f"[CcObserver] _db_create_tool_call 失败: {e}")

    def _db_update_tool_call(
        self,
        tool_use_id: str,
        raw_response: Any,
        is_error: bool,
        err_msg: str | None,
    ) -> None:
        row_id = self._row_id_map.get(tool_use_id)
        if row_id is None:
            return
        try:
            from src.sql.database import SessionLocal
            from src.sql.models import CcAgentToolCallLog as CcToolCallLog

            result_json = _to_json(raw_response)
            tool_name = self._tool_name_map.get(tool_use_id, "")

            # blue api 工具：提取 api_response + 检测应用级错误
            api_response = None
            if tool_name in _BLUE_API_TOOLS and isinstance(result_json, dict):
                api_response = result_json
                # 应用级错误检测：SDK hook 没报错，但 response 含 error/code=-1
                if not is_error:
                    app_error = _detect_app_error(result_json)
                    if app_error:
                        is_error = True
                        err_msg = app_error

            update_fields: dict[str, Any] = {
                "result": result_json,
                "is_error": is_error,
                "err_msg": err_msg[:2000] if err_msg else None,
                "end_time": datetime.now(timezone.utc),
            }
            if api_response is not None:
                update_fields["api_response"] = api_response

            with SessionLocal() as db:
                db.query(CcToolCallLog).filter(CcToolCallLog.id == row_id).update(update_fields)
                db.commit()
        except Exception as e:
            logger.warning(f"[CcObserver] _db_update_tool_call 失败: {e}")


def _to_json(value: Any) -> Any:
    """将 hook 返回的任意值规整为 JSON-serializable dict。"""
    if value is None:
        return None
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return {"_raw": value[:4000]}
    if isinstance(value, list):
        return {"_list": str(value)[:4000]}
    return {"_raw": str(value)[:4000]}


def _detect_app_error(result: dict) -> str | None:
    """检测 blue api 返回中的应用级错误。

    SDK hook PostToolUse 不代表业务成功，需要从 response 内容判断：
    - 存在 "error" 字段
    - code 字段为负数或非零
    - is_error 字段为 True

    返回错误消息或 None。
    """
    # _list 包装：PostToolUse hook 返回的是 list[ContentBlock] 格式
    raw_list = result.get("_list")
    if raw_list and isinstance(raw_list, str):
        try:
            items = json.loads(raw_list.replace("'", '"'))
            if isinstance(items, list) and items:
                first = items[0]
                text = first.get("text", "") if isinstance(first, dict) else str(first)
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        return _detect_app_error(parsed)
                except (json.JSONDecodeError, TypeError):
                    pass
        except (json.JSONDecodeError, TypeError):
            pass
        return None

    # 直接 dict 格式
    if result.get("is_error") is True:
        return result.get("error") or result.get("message") or "应用级错误"
    if "error" in result:
        return str(result["error"])[:500]
    code = result.get("code")
    if code is not None and code != 0 and code != "0":
        return result.get("message") or result.get("error") or f"API 返回错误码: {code}"
    return None
