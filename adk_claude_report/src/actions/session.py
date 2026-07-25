"""Session management endpoints — 简化版。

ADK InMemorySessionService 已在 run.py 中统一管理会话状态。
"""
from fastapi import APIRouter
from loguru import logger

router = APIRouter()


@router.get("/")
async def list_sessions():
    """列出当前活跃的 session。"""
    return {"message": "Session 由 ADK InMemorySessionService 管理"}


@router.delete("/{session_id}")
async def delete_session(session_id: str):
    """删除指定 session。"""
    logger.info(f"请求删除 session: {session_id}")
    return {"status": "ok", "message": f"Session {session_id} 标记删除"}