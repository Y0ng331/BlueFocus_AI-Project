import logging
from fastapi import APIRouter, Depends, Query

import uuid

from src.actions.base import RespCode, RespStatus, BaseResponse
from pydantic import BaseModel, Field
from src.session.session_service import enhanced_session_service as session_service
from typing import Optional, Any, Dict
from fastapi import HTTPException
from sqlalchemy import event, exc
import json
import re
from google.genai import types
from google.adk.events import event as adk_event
import traceback
import os
from src.auth_jwt import JWTBearer
from src.sql.database import SessionLocal
from src.sql.models import Sessions as DbSession

from src.actions.resp import SessionCreateResponse, SessionListResponse, SessionDetailResponse, SessionItem
from src.actions.exception import BadRequestException
# from google.adk.sessions import Session
from sqlalchemy import text

from enum import Enum


router = APIRouter()
logger = logging.getLogger("avp_agent_service")


class AppNameEnum(str, Enum):
    avp = "avp"

EVAL_SESSION_ID_PREFIX = "___eval___session___"


def get_last_session_title_regex(json_str: str) -> str:
    """
    使用正则表达式快速查找最后一个 session_title 字段的值
    """
    # 查找所有session_title字段
    pattern = r'"session_title"\s*:\s*"([^"]+)"'
    matches = re.findall(pattern, json_str)

    # 返回最后一个匹配项
    return matches[-1] if matches else ""


@router.get("/api/{app_name}/sessions/detail", response_model_exclude_none=True, name="获取指定Session")
async def get_session(app_name: AppNameEnum, user_info: dict = Depends(JWTBearer()), session_id: str = Query(...)):
    user_id = str(user_info.get("user_uid"))
    with SessionLocal() as db:
        session_obj = db.query(DbSession).filter(
            DbSession.user_id == user_id,
            DbSession.id == session_id
        ).first()
        if not session_obj:
            raise BadRequestException(msg="Session not found")

        session_item = SessionItem(
            id=session_obj.id,
            appName=session_obj.app_name,
            userId=session_obj.user_id,
            createTime=int(session_obj.create_time.timestamp()),
            lastUpdateTime=int(session_obj.update_time.timestamp()),
            state=session_obj.state
        )

        return SessionDetailResponse(data=session_item)


class sessionInfo(BaseModel):
    id: str
    appName: str
    userId: str
    createTime: int
    lastUpdateTime: int
    state: dict


@router.get("/api/{app_name}/sessions/list", name="分页列出用户的Session", response_model_exclude_none=True)
async def list(
    app_name: AppNameEnum,
    user_info: dict = Depends(JWTBearer()),
    page: int = Query(default=1, description="页码"),
    page_size: int = Query(default=50, description="每页大小"),
):
    user_id = str(user_info.get("user_uid"))
    with SessionLocal() as db:
        query = db.query(DbSession).filter(
            DbSession.app_name == app_name,
            DbSession.user_id == user_id
        ).order_by(DbSession.create_time.desc())
        total_count = query.count()
        sessions = query.offset((page - 1) * page_size).limit(page_size).all()

        res_list = []
        for session in sessions:
            res_list.append(
                sessionInfo(
                    id=session.id,
                    appName=session.app_name,
                    userId=session.user_id,
                    createTime=int(session.create_time.timestamp() + 60 * 60 * 8),
                    lastUpdateTime=int(session.update_time.timestamp() + 60 * 60 * 8),
                    state=session.state,
                )
            )

        total_page = (total_count + page_size - 1) // page_size

        data = {
            "pagination": {
                "total_count": total_count,
                "total_page": total_page,
                "page_index": page,
                "page_size": page_size,
            },
            "res_list": res_list
        }
    return SessionListResponse(data=data)


# 创建session
@router.post("/api/{app_name}/sessions/create", response_model_exclude_none=True, name="创建Session")
async def create_session(
    app_name: AppNameEnum,
    user_info: dict = Depends(JWTBearer()),
    state: Optional[dict[str, Any]] = None,
):
    state = state or {}
    state.update({"user:user_id": user_info.get("user_uid")})
    logger.info("New session created")
    user_id = str(user_info.get("user_uid"))

    try:
        session = await session_service.create_session(app_name=app_name, user_id=user_id, state=state)
    except Exception as e:
        logger.error(f"创建session失败: {str(e)}, {traceback.format_exc()}")
        raise BadRequestException(msg="创建session失败，请稍后重试")

    return SessionCreateResponse(data=session.model_dump())


# ============ 内部接口：Session 预创建池补充 ============
# 此接口不需要 JWT 认证，用于后台定时任务预创建 session
# 创建的 session 使用占位符 user_id="pool"，在 Engine 层申领时再绑定到具体用户

@router.post("/internal/api/{app_name}/sessions/create", response_model_exclude_none=True, name="[内部]创建池Session")
async def create_pool_session(
    app_name: AppNameEnum,
    state: Optional[dict[str, Any]] = None,
):
    """
    内部接口：为 Session 预创建池创建 session
    
    - 不需要 JWT 认证
    - 使用占位符 user_id="pool"
    - 用户绑定在 Engine 层申领时进行
    
    注意：此接口仅供内部后台任务调用，不应暴露给外部
    """
    state = state or {}
    # 使用占位符 user_id，后续在 Engine 层申领时会更新
    pool_user_id = "pool"
    
    logger.info(f"[Pool] 创建预创建池 session, app_name={app_name}")

    try:
        session = await session_service.create_session(
            app_name=app_name, 
            user_id=pool_user_id, 
            state=state
        )
        logger.info(f"[Pool] session 创建成功: id={session.id}")
    except Exception as e:
        logger.error(f"[Pool] 创建session失败: {str(e)}, {traceback.format_exc()}")
        raise BadRequestException(msg="创建pool session失败")

    return SessionCreateResponse(data=session.model_dump())


# ============ 内部接口：Session 用户绑定 ============
# 当 Engine 层从预创建池领用 session 后，调用此接口绑定真实用户

class BindUserRequest(BaseModel):
    session_id: str = Field(..., description="要绑定的 session ID")
    user_id: str = Field(..., description="要绑定的真实用户 ID")


@router.post("/internal/api/{app_name}/sessions/bind_user", response_model_exclude_none=True, name="[内部]绑定Session用户")
async def bind_session_user(
    app_name: AppNameEnum,
    request: BindUserRequest,
):
    """
    内部接口：将预创建的 session 绑定到真实用户
    
    - 不需要 JWT 认证
    - 仅更新 session 的 user_id 字段
    - 用于 Engine 层从预创建池领用 session 后的用户绑定
    
    注意：此接口仅供 Engine 层内部调用，不应暴露给外部
    """
    logger.info(f"[Pool] 绑定 session 用户: session_id={request.session_id}, user_id={request.user_id}")

    try:
        with SessionLocal() as db:
            # 查找 session（不校验 user_id，因为预创建的 session user_id 是 "pool"）
            session_obj = db.query(DbSession).filter(
                DbSession.id == request.session_id,
                DbSession.app_name == app_name.value
            ).first()
            
            if not session_obj:
                logger.warning(f"[Pool] session 不存在: session_id={request.session_id}")
                raise BadRequestException(msg="Session not found")
            
            # 检查是否已经绑定了其他用户（防止重复绑定）
            if session_obj.user_id != "pool" and session_obj.user_id != request.user_id:
                logger.warning(f"[Pool] session 已绑定其他用户: session_id={request.session_id}, current_user={session_obj.user_id}, new_user={request.user_id}")
                raise BadRequestException(msg="Session already bound to another user")
            
            # 更新 user_id
            session_obj.user_id = request.user_id
            
            # ====== ADK 1.29.0 兼容修复 ======
            # ADK 1.29.0 的 append_event 会严格校验 user_states 表中必须存在
            # 对应 (app_name, user_id) 的记录（通过 _select_required_state）。
            # 预创建池的 session 只为 user_id="pool" 创建了 user_states 行，
            # 绑定新用户时必须确保新 user_id 也有对应的 user_states 行。
            # 使用 INSERT ... ON CONFLICT DO NOTHING 保证幂等性。
            db.execute(
                text(
                    "INSERT INTO user_states (app_name, user_id, state, update_time) "
                    "VALUES (:app_name, :user_id, :state, NOW()) "
                    "ON CONFLICT (app_name, user_id) DO NOTHING"
                ),
                {"app_name": app_name.value, "user_id": request.user_id, "state": "{}"}
            )
            logger.info(f"[Pool] 确保 user_states 行存在: app_name={app_name.value}, user_id={request.user_id}")
            
            db.commit()
            
            logger.info(f"[Pool] session 用户绑定成功: session_id={request.session_id}, user_id={request.user_id}")
            
            return BaseResponse.success()
            
    except BadRequestException:
        raise
    except Exception as e:
        logger.error(f"[Pool] 绑定session用户失败: {str(e)}, {traceback.format_exc()}")
        raise BadRequestException(msg="绑定session用户失败")


@router.post("/api/{app_name}/sessions/delete", response_model_exclude_none=True, name="删除Session")
async def delete_session(app_name: AppNameEnum, user_info: dict = Depends(JWTBearer()), session_id: str = Query(...)):
    user_id = str(user_info.get("user_uid"))

    try:
        await session_service.delete_session(app_name=app_name, user_id=user_id, session_id=session_id)
    except Exception as e:
        logger.error(f"删除session失败: {str(e)}")
        raise BadRequestException(msg="删除session失败，请稍后重试")

    return BaseResponse.success()


#  error with status PGRES_TUPLES_OK and no message from the libpq  错误测试
# 测试 参考： https://github.com/psycopg/psycopg2/issues/281#issuecomment-983253030
# 注意：对于异步引擎，需要使用 .sync_engine 属性来注册同步事件监听器
_sync_engine = session_service.db_engine.sync_engine


@event.listens_for(_sync_engine, "connect")
def connect(dbapi_connection, connection_record):
    connection_record.info["pid"] = os.getpid()


@event.listens_for(_sync_engine, "checkout")
def checkout(dbapi_connection, connection_record, connection_proxy):
    pid = os.getpid()
    # 检查是否存在'pid'键，如果不存在则设置它
    if "pid" not in connection_record.info:
        connection_record.info["pid"] = pid
    elif connection_record.info["pid"] != pid:
        connection_record.dbapi_connection = connection_proxy.dbapi_connection = None
        raise exc.DisconnectionError("Connection record belongs to pid %s, " "attempting to check out in pid %s" % (connection_record.info["pid"], pid))
