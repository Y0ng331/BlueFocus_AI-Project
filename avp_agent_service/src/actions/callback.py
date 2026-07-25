"""
Callback Endpoint: 外部异步 API 回调入口

流程：
  1. 外部 API 完成后 POST /api/avp/adk/callback/{token}
  2. 查 cc_agent_callback 表找到原始 session
  3. 更新表状态 + 存储回调 payload
  4. 构造模拟用户消息，通过 run_async 核心逻辑注入到原 session
  5. Agent 在原 session 中收到 "[系统回调通知]" 消息，继续工作流
"""
import json
import logging
import asyncio
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request
from src.actions.base import BaseResponse, RespCode, RespStatus
from src.sql.database import SessionLocal
from src.sql.models import CcAgentCallback
from src.core.redis_keys import RedisKey

logger = logging.getLogger("avp_agent_service")

callback_router = APIRouter()


def get_callback_url_path(token: str) -> str:
    """根据 router 路由定义动态生成回调 URL 路径（不含 base_url）。

    从 handle_callback 端点的路由模板中读取，避免硬编码路径。
    """
    for route in callback_router.routes:
        if getattr(route, "name", None) == "handle_callback":
            # route.path = "/api/avp/adk/callback/{callback_token}"
            return route.path.replace("{callback_token}", token)
    # fallback（理论上不会走到）
    return f"/api/avp/adk/callback/{token}"


def _get_callback_by_token(token: str) -> Optional[CcAgentCallback]:
    """查询回调记录。"""
    try:
        with SessionLocal() as db:
            return db.query(CcAgentCallback).filter(
                CcAgentCallback.callback_token == token,
            ).first()
    except Exception as e:
        logger.error(f"[Callback] 查询回调记录失败: {e}")
        return None


def _update_callback_status(
    token: str,
    status: str,
    response_payload: Optional[Dict[str, Any]] = None,
) -> bool:
    """更新回调记录状态。"""
    try:
        with SessionLocal() as db:
            row = db.query(CcAgentCallback).filter(
                CcAgentCallback.callback_token == token,
            ).first()
            if not row:
                return False
            row.status = status
            if response_payload is not None:
                row.response_payload = response_payload
            row.complete_time = datetime.now(timezone.utc)
            db.commit()
            return True
    except Exception as e:
        logger.error(f"[Callback] 更新回调状态失败: {e}")
        return False


# ── Session 注入互斥 ──────────────────────────────────────────────────────────
# 回调/轮询注入复用 SSE 端点的 running_session 标记作为互斥锁：
# - SSE 端点设置 running_session_{sid}（值="1"，TTL 5min）表示用户正在交互
# - 注入前先等待 running_session 释放，再用 NX 抢占同一 key（值="inject"）
# - 确保同一 session 任何时刻只有一个 writer（无论是 SSE、回调还是轮询注入）
# - 锁带 TTL 兜底，即使进程崩溃也能自动过期释放
_INJECT_LOCK_OWNER = "inject"
_INJECT_LOCK_TTL = 300          # 注入锁 TTL（秒），兜底防死锁（进程崩溃时自动过期）
_INJECT_MAX_WAIT = 120          # 最长等待时间（秒），超时放弃注入


async def _inject_callback_to_session(
    app_name: str,
    session_id: str,
    user_uid: int,
    query: str,
) -> None:
    """将回调消息作为新的用户输入注入到原 session，复用 run_async 核心逻辑。

    互斥保证：通过 Redis NX 锁确保同一 session 同时只有一个写入者。
    """
    from google.genai import types
    from google.adk.agents.run_config import RunConfig, StreamingMode
    from google.adk.apps.app import App
    from google.adk.cli.utils import cleanup
    from google.adk.runners import Runner
    from src.session.session_service import enhanced_session_service as session_service, memory_service
    from src.agents.root_agent import root_agent as avp_root_agent
    from src.core.redis import redis_client
    from src.agents.loop_prevention import AgentTransferTracker
    from src.actions.callback_event_writer import save_callback_event, save_callback_user_message
    from src.agents.context_plugins import context_filter_plugin, events_compaction_config
    from src.utils.redis_lock import wait_and_acquire, release

    user_id = str(user_uid)

    # ── 互斥：等待 session 空闲并抢占锁 ──
    running_key = RedisKey.running_session(session_id)
    lock_acquired = await wait_and_acquire(
        key=running_key,
        owner=_INJECT_LOCK_OWNER,
        ttl=_INJECT_LOCK_TTL,
        timeout=_INJECT_MAX_WAIT,
        log_prefix="[Callback] ",
    )
    if not lock_acquired:
        logger.error(f"[Callback] 注入放弃：session {session_id} 长时间被占用，无法获取互斥锁")
        return

    # 从这里开始持有锁，所有退出路径都必须释放
    try:
        session = await session_service.get_session(
            app_name=app_name, user_id=user_id, session_id=session_id,
        )
        if not session:
            logger.error(f"[Callback] session 不存在: {session_id}")
            return

        # 重置防循环状态
        if hasattr(session, "state") and session.state is not None:
            AgentTransferTracker.clear_history(session.state)

        # 构建 state_delta（保留 user_uid）
        state_delta = {"user_uid": user_uid}

        # 构造用户消息（与 run_async 格式一致）
        query_data = {
            "query": query,
            "magic_vars": None,
            "ext": {"callback": True},
            "user_id": user_uid,
        }
        query_json = json.dumps(query_data, ensure_ascii=False)
        user_content = types.Content(role="user", parts=[types.Part(text=query_json)])

        # 结果写入 Redis stream（与 run_async.event_generator 一致）
        redis_key = RedisKey.adk_stream_response(session_id)
        runner = None
        try:
            if redis_client.exists(redis_key):
                redis_client.delete(redis_key)

            _app = App(
                name=app_name,
                root_agent=avp_root_agent,
                plugins=[context_filter_plugin],
                events_compaction_config=events_compaction_config,
            )
            runner = Runner(
                app=_app,
                session_service=session_service._session_service,
                memory_service=memory_service,
            )

            # 恢复 Redis 中缓存的 auth（回调场景没有 JWT，需要从缓存读取）
            auth_key = RedisKey.authorization(user_id)
            if not redis_client.exists(auth_key):
                logger.warning(f"[Callback] 用户 {user_id} 的 auth 缓存已过期，回调可能无法调用需鉴权的 API")

            # 将回调触发的用户消息写入 avp_event，使前端历史可见
            save_callback_user_message(session_id, query)

            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=user_content,
                state_delta=state_delta,
                run_config=RunConfig(streaming_mode=StreamingMode.NONE),
            ):
                sse_event = event.model_dump_json(exclude_none=True, by_alias=True)
                redis_client.xadd(redis_key, {"value": sse_event, "event": "result"})
                # 同步写入 avp_event 表，补齐 engine 侧的事件记录
                save_callback_event(session_id, event)

        except Exception as e:
            logger.error(f"[Callback] 注入 session 失败: {e}", exc_info=True)
            redis_client.xadd(redis_key, {"value": json.dumps({"error": str(e)}), "event": "errMsg"})
        finally:
            redis_client.xadd(redis_key, {"value": "", "end": 1})
            redis_client.expire(redis_key, 60 * 60 * 24 * 3)
            if runner:
                try:
                    await cleanup.close_runners([runner])
                except Exception as e:
                    logger.error(f"[Callback] 清理 runner 失败: {e}")

    finally:
        # ── 兜底释放：无论成功、异常、提前 return，都释放锁 ──
        release(running_key, _INJECT_LOCK_OWNER)


def _run_inject_in_thread(app_name: str, session_id: str, user_uid: int, query: str):
    """在独立线程中运行 async 注入逻辑（回调 endpoint 不能阻塞响应）。"""
    def _target():
        asyncio.run(_inject_callback_to_session(app_name, session_id, user_uid, query))

    thread = threading.Thread(target=_target, daemon=True)
    thread.start()


@callback_router.post("/api/avp/adk/callback/{callback_token}", name="handle_callback")
async def handle_callback(callback_token: str, request: Request):
    """外部 API 异步回调入口。

    外部 API 完成后 POST 到此 URL，系统自动将结果注入到原始 session 中，
    Agent 会收到 "[系统回调通知]" 消息并继续工作流。
    """
    # 1. 查表
    record = _get_callback_by_token(callback_token)
    if not record:
        return {"code": -1, "message": "invalid callback token"}
    if record.status != "pending":
        return {"code": -1, "message": f"callback already processed, status={record.status}"}

    # 2. 检查是否过期
    if record.expire_time and datetime.now(timezone.utc) > record.expire_time.replace(tzinfo=timezone.utc):
        _update_callback_status(callback_token, status="expired")
        return {"code": -1, "message": "callback token expired"}

    # 3. 读取回调 payload
    try:
        payload = await request.json()
    except Exception:
        payload = {"raw": (await request.body()).decode("utf-8", errors="replace")}

    # 4. 更新表状态
    _update_callback_status(callback_token, status="completed", response_payload=payload)

    # 5. 构造回调上下文消息（只提供映射信息，agent 自行调查询接口）
    callback_payload_str = json.dumps(payload, ensure_ascii=False) if payload else "无"
    api_response_str = json.dumps(record.api_response, ensure_ascii=False) if record.api_response else "无"
    query = (
        f"[系统回调通知]\n"
        f"- 触发 API: {record.api_code}\n"
        f"- 当时返回结果: {api_response_str}\n"
        f"- 云商推送数据: {callback_payload_str}\n"
        f"请根据触发 API 调用对应的查询接口获取最新状态和结果，并将结果返回给用户。"
    )

    # 6. 异步注入到原 session（不阻塞 HTTP 响应）
    _run_inject_in_thread(
        app_name=record.app_name,
        session_id=record.session_id,
        user_uid=record.user_uid,
        query=query,
    )

    logger.info(
        f"[Callback] 回调已接收 token={callback_token} api_code={record.api_code} "
        f"session_id={record.session_id}"
    )

    return {"code": 0, "message": "callback received, session resuming"}
