"""
HITL 审批端点


路由：/api/avp/adk/hitl
"""
import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.actions.base import BaseResponse, RespCode, RespStatus
from src.auth_jwt import JWTBearer
from src.core.redis import redis_client
from src.core.redis_keys import RedisKey
from src.sql.database import SessionLocal
from src.sql.models import CcAgentToolCallLog

logger = logging.getLogger("avp_agent_service")

hitl_router = APIRouter()

# 放行凭证 TTL（秒）：Reconnect 场景，用户批准后 Claude 需在此时间内重连
_APPROVED_KEY_TTL = 600  # 10 分钟


# ── Request 模型 ──────────────────────────────────────────────────────────────

class UserApprovalRequest(BaseModel):
    tool_use_id: str
    approved: bool
    reason: Optional[str] = None


# ── 辅助函数 ─────────────────────────────────────────────────────────────────

def _get_pending_row(session_id: str, tool_use_id: str) -> Optional[CcAgentToolCallLog]:
    try:
        with SessionLocal() as db:
            return db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.session_id == session_id,
                CcAgentToolCallLog.tool_use_id == tool_use_id,
                CcAgentToolCallLog.hitl_status == "pending",
            ).first()
    except Exception as e:
        logger.error(f"[HITL] 查询 pending 行失败: {e}")
        return None


def _is_session_alive(session_id: str) -> bool:
    return bool(redis_client.exists(RedisKey.running_session(session_id)))


# ── 端点 ──────────────────────────────────────────────────────────────────────

@hitl_router.post("/user_approval")
async def user_approval(
    session_id: str,
    body: UserApprovalRequest,
    user_info=Depends(JWTBearer()),
):
    """提交审批决策。

    Live 路径（SSE 存活）：publish 到 Redis hitl:callbacks 频道，
                          HITLListener 线程接收后 signal asyncio.Event，run_hitl_check 立即返回。
    Reconnect 路径（SSE 已断开）：
      - 同意：写 hitl_approved:{session_id}:{tool_use_id}（TTL 10min），
              Claude 重连后 run_hitl_check 发现凭证自动放行。
      - 拒绝：注入拒绝消息到 session，AI 收到后继续任务。
    """
    tool_use_id = body.tool_use_id
    approved = body.approved
    reason = body.reason or ("已批准" if approved else "用户拒绝了此操作。")

    row = _get_pending_row(session_id, tool_use_id)
    if not row:
        return BaseResponse(
            code=RespCode.RECORD_NOT_FOUND,
            status=RespStatus.FAIL,
            message="未找到对应的待审批记录，可能已处理或超时。",
        )

    if _is_session_alive(session_id):
        from src.tools.hitl.hitl_listener import HITL_CALLBACKS_CHANNEL
        payload = json.dumps({
            "tool_use_id": tool_use_id,
            "session_id": session_id,
            "approved": approved,
            "reason": reason,
        }, ensure_ascii=False)
        redis_client.publish(HITL_CALLBACKS_CHANNEL, payload)
        logger.info(f"[HITL] Live 决策已发布: session={session_id} tool_use_id={tool_use_id} approved={approved}")
    else:
        if approved:
            approved_key = RedisKey.hitl_approved(session_id, tool_use_id)
            redis_client.set(approved_key, "1", ex=_APPROVED_KEY_TTL)
            logger.info(f"[HITL] 放行凭证已写入: session={session_id} tool_use_id={tool_use_id}")
        else:
            await _inject_rejection(session_id, row, reason)

    return BaseResponse(
        code=RespCode.SUCCESS,
        status=RespStatus.SUCCESS,
        message="审批决策已提交。",
    )


async def _inject_rejection(
    session_id: str,
    row: CcAgentToolCallLog,
    reason: str,
) -> None:
    """Reconnect 拒绝路径：将拒绝消息注入 session，让 AI 在下次恢复时感知到。"""
    from src.actions.callback import _inject_callback_to_session

    api_code = row.api_code or row.tool_name
    api_name = api_code

    try:
        from src.sql.blue_api_repo import get_api_by_code
        info = get_api_by_code(api_code)
        if info:
            api_name = info.get("api_name") or api_code
    except Exception:
        pass

    try:
        from src.sql.models import Sessions
        with SessionLocal() as db:
            sess_row = db.query(Sessions).filter(Sessions.id == session_id).first()
            user_uid = int(sess_row.user_id) if sess_row and sess_row.user_id else 0
    except Exception:
        user_uid = 0

    msg = (
        f"[HITL 审批拒绝] 工具 {api_name}（{api_code}）已被用户拒绝执行。"
        f"拒绝原因：{reason}。请根据此结果调整后续操作。"
    )
    logger.info(f"[HITL] 注入拒绝消息: session={session_id} api={api_code}")
    await _inject_callback_to_session(
        app_name="avp",
        session_id=session_id,
        user_uid=user_uid,
        query=msg,
    )

import json
import logging
from typing import Optional, List

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.actions.base import BaseResponse, RespCode, RespStatus
from src.auth_jwt import JWTBearer
from src.core.redis import redis_client
from src.core.redis_keys import RedisKey
from src.sql.database import SessionLocal
from src.sql.models import CcAgentToolCallLog

logger = logging.getLogger("avp_agent_service")

hitl_router = APIRouter()

# 放行凭证 TTL（秒）：Reconnect 场景，用户批准后 Claude 需在此时间内重连
_APPROVED_KEY_TTL = 600  # 10 分钟


# ── Request / Response 模型 ──────────────────────────────────────────────────

class UserApprovalRequest(BaseModel):
    tool_use_id: str
    approved: bool
    reason: Optional[str] = None


class PendingItem(BaseModel):
    tool_use_id: str
    tool_name: str
    api_code: str
    api_body: Optional[dict]
    create_time: Optional[str]


# ── 辅助函数 ─────────────────────────────────────────────────────────────────

def _query_pending(session_id: str) -> List[CcAgentToolCallLog]:
    try:
        with SessionLocal() as db:
            return db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.session_id == session_id,
                CcAgentToolCallLog.hitl_status == "pending",
            ).order_by(CcAgentToolCallLog.create_time).all()
    except Exception as e:
        logger.error(f"[HITL] 查询 pending 列表失败: {e}")
        return []


def _get_pending_row(session_id: str, tool_use_id: str) -> Optional[CcAgentToolCallLog]:
    try:
        with SessionLocal() as db:
            return db.query(CcAgentToolCallLog).filter(
                CcAgentToolCallLog.session_id == session_id,
                CcAgentToolCallLog.tool_use_id == tool_use_id,
                CcAgentToolCallLog.hitl_status == "pending",
            ).first()
    except Exception as e:
        logger.error(f"[HITL] 查询 pending 行失败: {e}")
        return None


def _is_session_alive(session_id: str) -> bool:
    """检查 session SSE 连接是否仍然活跃。"""
    return bool(redis_client.exists(RedisKey.running_session(session_id)))


# ── 端点 ──────────────────────────────────────────────────────────────────────

@hitl_router.get("/{session_id}/pending")
async def get_pending_approvals(
    session_id: str,
    user_info=Depends(JWTBearer()),
):
    """获取指定 session 下所有等待用户审批的工具调用。"""
    rows = _query_pending(session_id)
    items = [
        PendingItem(
            tool_use_id=r.tool_use_id or "",
            tool_name=r.tool_name,
            api_code=r.api_code or "",
            api_body=r.api_body,
            create_time=r.create_time.isoformat() if r.create_time else None,
        )
        for r in rows
    ]
    return BaseResponse(
        code=RespCode.SUCCESS,
        status=RespStatus.SUCCESS,
        data={"items": [i.model_dump() for i in items]},
    )


@hitl_router.post("/{session_id}/user_approval")
async def user_approval(
    session_id: str,
    body: UserApprovalRequest,
    user_info=Depends(JWTBearer()),
):
    """提交审批决策。

    Live 路径（SSE 存活）：publish 到 Redis hitl:callbacks 频道，
                          HITLListener 线程接收后 signal asyncio.Event，can_use_tool 立即返回。
    Reconnect 路径（SSE 已断开）：
      - 同意：写 hitl_approved:{session_id}:{tool_use_id}（TTL 10min），
              Claude 重连后 can_use_tool 发现凭证自动放行。
      - 拒绝：注入拒绝消息到 session，AI 收到后继续任务。
    """
    tool_use_id = body.tool_use_id
    approved = body.approved
    reason = body.reason or ("已批准" if approved else "用户拒绝了此操作。")

    # 校验 pending 行是否存在
    row = _get_pending_row(session_id, tool_use_id)
    if not row:
        return BaseResponse(
            code=RespCode.RECORD_NOT_FOUND,
            status=RespStatus.FAIL,
            message="未找到对应的待审批记录，可能已处理或超时。",
        )

    if _is_session_alive(session_id):
        # ── Live 路径：publish 到 Redis 频道，HITLListener 线程接收后 set asyncio.Event ──
        from src.tools.hitl.hitl_listener import HITL_CALLBACKS_CHANNEL
        payload = json.dumps({
            "tool_use_id": tool_use_id,
            "session_id": session_id,
            "approved": approved,
            "reason": reason,
        }, ensure_ascii=False)
        redis_client.publish(HITL_CALLBACKS_CHANNEL, payload)
        logger.info(f"[HITL] Live 决策已发布: session={session_id} tool_use_id={tool_use_id} approved={approved}")
    else:
        # ── Reconnect 路径 ──
        if approved:
            # 写放行凭证；can_use_tool 重连后查 DB pending 行，匹配此 key 放行
            approved_key = RedisKey.hitl_approved(session_id, tool_use_id)
            redis_client.set(approved_key, "1", ex=_APPROVED_KEY_TTL)
            logger.info(f"[HITL] 放行凭证已写入: session={session_id} tool_use_id={tool_use_id}")
        else:
            # 注入拒绝消息，唤醒 session 让 AI 知晓并继续
            await _inject_rejection(session_id, row, reason)

    return BaseResponse(
        code=RespCode.SUCCESS,
        status=RespStatus.SUCCESS,
        message="审批决策已提交。",
    )


async def _inject_rejection(
    session_id: str,
    row: CcAgentToolCallLog,
    reason: str,
) -> None:
    """Reconnect 拒绝路径：将拒绝消息注入 session，让 AI 在下次恢复时感知到。"""
    from src.actions.callback import _inject_callback_to_session

    api_code = row.api_code or row.tool_name
    api_name = api_code

    # 尝试从注册表取 api_name（带缓存，不影响性能）
    try:
        from src.sql.blue_api_repo import get_api_by_code
        info = get_api_by_code(api_code)
        if info:
            api_name = info.get("api_name") or api_code
    except Exception:
        pass

    # 查 session 元信息（从 ADK Sessions 表按 session_id 找 user_id）
    try:
        from src.sql.models import Sessions
        with SessionLocal() as db:
            sess_row = db.query(Sessions).filter(Sessions.id == session_id).first()
            user_uid = int(sess_row.user_id) if sess_row and sess_row.user_id else 0
    except Exception:
        user_uid = 0

    msg = (
        f"[HITL 审批拒绝] 工具 {api_name}（{api_code}）已被用户拒绝执行。"
        f"拒绝原因：{reason}。请根据此结果调整后续操作。"
    )
    logger.info(f"[HITL] 注入拒绝消息: session={session_id} api={api_code}")
    await _inject_callback_to_session(
        app_name="avp",
        session_id=session_id,
        user_uid=user_uid,
        query=msg,
    )
