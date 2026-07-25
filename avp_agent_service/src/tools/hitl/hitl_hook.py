"""
HITL (Human-In-The-Loop) 工具审批核心逻辑

职责：
  - run_hitl_check：blue_exec_api MCP handler 调用的入口，阻塞等待用户审批
  - 需要审批时：将已有工具调用日志行标记为 pending（tool_use_id = Claude function_call_id），
    通过 asyncio.Event 等待决策
  - 审批通过返回 None，审批拒绝/超时返回拒绝消息字符串
  - 放行凭证检查：Reconnect 路径查 DB pending 行，匹配 hitl_approved:{sid}:{tool_use_id} 放行

tool_use_id 设计：
  - 工具调用日志在 tool handler 执行前已写入（tool_use_id = Claude function_call_id，如 toolu_bdrk_...）
  - HITL 直接复用该行，无需新建，tool_use_id 与 SSE 事件的 function_call_id 完全一致
  - 前端可直接从 functionCall SSE 事件的 function_call_id 字段获取，无需额外查询

信号机制：
  - 决策端点 publish 到 Redis 频道 avp_agent_service:hitl:callbacks
  - HITLListener 线程接收，调用 HITLManager.signal_decision → loop.call_soon_threadsafe(event.set)
  - 同 worker：直接 set Event，无 Redis 往返
  - 跨 worker：Redis pub/sub 广播，只有持有 Event 的 worker 响应

设计约束：
  - 不阻塞事件循环：asyncio.wait_for(event.wait(), timeout) 正确释放控制权
  - 无状态：审批状态持久化到 cc_agent_tool_call_log，放行凭证存 Redis（TTL 10min）
  - Reconnect 放行：查 DB 找本 session 同 api_code 的 pending 行，
    检查 hitl_approved:{session_id}:{original_tool_use_id} 是否存在
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("avp_agent_service")


async def _wait_for_decision(tool_use_id: str, timeout: int = 300) -> dict | None:
    """
    asyncio.Event 等待 — 事件驱动，无轮询，无专用 Redis 连接。
    HITLListener 线程收到 pub/sub 消息后 signal_decision → event.set()。
    超时或 CancelledError 时 consume_decision 清理注册表。
    """
    from src.tools.hitl.hitl_manager import register_event, consume_decision
    event = register_event(tool_use_id)
    try:
        await asyncio.wait_for(event.wait(), timeout=timeout)
        return consume_decision(tool_use_id)
    except asyncio.TimeoutError:
        consume_decision(tool_use_id)
        return None
    except asyncio.CancelledError:
        consume_decision(tool_use_id)
        raise


def _db_find_approved_pending(
    session_id: str, api_code: str, api_body: dict | None
) -> Optional[str]:
    """查找本 session 同 api_code + api_body 的 pending 行，并检查是否已有放行凭证。

    Reconnect 路径专用：Claude 重连后生成新 tool_use_id，无法直接命中凭证。
    同时校验 api_body，确保放行的是原始被审批的那次调用，而非参数不同的新调用。

    Returns:
        匹配到放行凭证的原始 tool_use_id，未找到返回 None。
    """
    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAgentToolCallLog
        from src.core.redis import redis_client
        from src.core.redis_keys import RedisKey
        with SessionLocal() as db:
            rows = db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.session_id == session_id,
                CcAgentToolCallLog.api_code == api_code,
                CcAgentToolCallLog.hitl_status == "pending",
            ).all()
            for row in rows:
                tuid = row.tool_use_id or ""
                if not tuid:
                    continue
                # 参数不同视为新调用，需重新审批
                if row.api_body != api_body:
                    continue
                approved_key = RedisKey.hitl_approved(session_id, tuid)
                if redis_client.exists(approved_key):
                    redis_client.delete(approved_key)
                    return tuid
        return None
    except Exception as e:
        logger.warning(f"[HITL] 查找放行凭证失败: {e}")
        return None


def _db_mark_hitl_pending(session_id: str, api_code: str) -> Optional[str]:
    """将已有工具调用日志行标记为 hitl pending，返回其 tool_use_id。

    工具调用日志在 tool handler 执行前已写入（tool_use_id = Claude function_call_id）。
    直接复用该行，无需新建，tool_use_id 与 SSE 事件的 function_call_id 一致。
    """
    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAgentToolCallLog
        with SessionLocal() as db:
            row = db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.session_id == session_id,
                CcAgentToolCallLog.api_code == api_code,
                CcAgentToolCallLog.hitl_status.is_(None),
            ).order_by(CcAgentToolCallLog.id.desc()).first()
            if row:
                row.hitl_status = "pending"
                db.commit()
                return row.tool_use_id
        return None
    except Exception as e:
        logger.warning(f"[HITL] 标记 pending 失败: {e}")
        return None


def _db_update_hitl_status(tool_use_id: str, status: str) -> None:
    """更新 HITL 行状态（在 asyncio.to_thread 中执行）。"""
    try:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAgentToolCallLog
        with SessionLocal() as db:
            db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.tool_use_id == tool_use_id,
                CcAgentToolCallLog.hitl_status.isnot(None),
            ).update({"hitl_status": status, "end_time": datetime.now(timezone.utc)})
            db.commit()
    except Exception as e:
        logger.warning(f"[HITL] 更新 hitl_status 失败: {e}")


async def run_hitl_check(
    session_id: str,
    api_code: str,
    api_name: str,
    tool_input: dict,
) -> str | None:
    """执行 HITL 审批流程。

    返回 None 表示放行；返回 str 表示拒绝原因（供调用方作为工具结果返回给 Claude）。
    由 blue_exec_tool handler（MCP 层）调用，是 HITL 的唯一入口。
    """
    current_api_body = tool_input.get("body") or tool_input.get("params")

    # ── Reconnect 放行凭证检查 ──
    original_tuid = await asyncio.to_thread(
        _db_find_approved_pending, session_id, api_code, current_api_body
    )
    if original_tuid:
        await asyncio.to_thread(_db_update_hitl_status, original_tuid, "approved")
        logger.info(f"[HITL] 放行凭证命中: session={session_id} api={api_code}")
        return None

    # ── 标记已有工具调用日志行为 pending ──
    tuid = await asyncio.to_thread(_db_mark_hitl_pending, session_id, api_code)
    if not tuid:
        # 找不到日志行时放行，避免 HITL 卡死正常流程
        logger.warning(f"[HITL] 未找到工具调用日志行，直接放行: session={session_id} api={api_code}")
        return None

    logger.info(f"[HITL] 等待用户审批: session={session_id} api={api_code} tool_use_id={tuid}")

    # ── 等待决策 ──
    decision = await _wait_for_decision(tuid, timeout=300)

    if decision is None:
        await asyncio.to_thread(_db_update_hitl_status, tuid, "timeout")
        logger.info(f"[HITL] 审批超时: session={session_id} api={api_code}")
        return (
            f"[审批超时] {api_name}（{api_code}）的审批请求等待超时（5 分钟），"
            f"操作已自动取消。如需继续请重新发起。"
        )

    if decision["approved"]:
        await asyncio.to_thread(_db_update_hitl_status, tuid, "approved")
        logger.info(f"[HITL] 审批通过: session={session_id} api={api_code}")
        return None

    reason = decision.get("reason") or "用户拒绝了此操作。"
    await asyncio.to_thread(_db_update_hitl_status, tuid, "rejected")
    logger.info(f"[HITL] 审批拒绝: session={session_id} api={api_code} reason={reason}")
    return f"[用户拒绝] {api_name}（{api_code}）：{reason}"
