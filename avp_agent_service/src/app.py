"""
FastAPI应用入口文件
"""
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi import Request
from google.adk.tools.tool_context import ToolContext

import uvicorn
from src.auth_jwt import JWTBearer
from typing import Dict, Any
import logging
import logging.config
import asyncio
import json
import signal
import sys
import warnings
import os
from google.genai import types

from src.actions.session import router as session_router
from conf import cnf

from bf_pylibs.atlantis import monitor
from bf_pylibs.sdk import Atlantis, Alarm

from src.observability import setup_langfuse

atls = Atlantis(
    exec_path=os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    ),  # get current exec path's upper dir
    svc_name="avp_agent_service",
    version="__BUILD_VERSION__",
    port=cnf.service["monitor_port"],
    alarm=True,
)

# 配置日志系统
logger = logging.getLogger("avp_agent_service")

# 初始化 Langfuse（ADK OTEL 追踪 + Claude sub-agent 手动埋点）
# 依赖 LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY 环境变量，未配置时静默跳过
setup_langfuse()

# 全局变量用于优雅关闭
shutdown_event_flag = asyncio.Event()

def signal_handler(signum, frame):
    """信号处理器，用于优雅关闭"""
    logger.info(f"Received signal {signum}, initiating graceful shutdown...")
    shutdown_event_flag.set()

# 注册信号处理器
# signal.signal(signal.SIGINT, signal_handler)
# signal.signal(signal.SIGTERM, signal_handler)

# 创建FastAPI应用实例
app = FastAPI(
    title="AVP Agent Service",
    description="基于FastAPI的智能代理服务",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# 添加CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境中应该指定具体的域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(session_router, prefix="")

# adk 工作流相关
from src.actions.run import router

app.include_router(router, prefix="/api/avp/adk/run", tags=["avp"])

from src.actions.run_async import router

app.include_router(router, prefix="/api/avp/adk/run_async", tags=["avp"])

from src.actions.result import router

app.include_router(router, prefix="/api/avp/adk/result", tags=["avp"])

# Claude SDK 监控
from src.actions.monitor import router as monitor_router

app.include_router(monitor_router, prefix="/api/avp/monitor", tags=["monitor"])

# 外部 API 异步回调
from src.actions.callback import callback_router

app.include_router(callback_router, tags=["callback"])

# HITL 工具审批
from src.actions.hitl import hitl_router

app.include_router(hitl_router, prefix="/api/avp/adk/hitl", tags=["hitl"])


# ── Claude Monitor 定时上报生命周期 ──
from src.monitor import claude_monitor

# ── 异步任务轮询引擎 ──
from src.async_poll import async_task_poller

# ── HITL 监听器 ──
from src.tools.hitl import hitl_listener


@app.on_event("startup")
async def _start_claude_monitor():
    claude_monitor.start_reporting()

@app.on_event("startup")
async def _start_async_poller():
    async_task_poller.start()

@app.on_event("startup")
async def _start_hitl_listener():
    hitl_listener.start()


@app.on_event("shutdown")
async def _stop_claude_monitor():
    claude_monitor.stop_reporting()


@app.on_event("shutdown")
async def _stop_async_poller():
    async_task_poller.stop()

@app.on_event("shutdown")
async def _stop_hitl_listener():
    hitl_listener.stop()

# 全局异常处理
# @app.exception_handler(HTTPException)
# async def http_exception_handler(request, exc):
#     """HTTP异常处理器"""
#     return JSONResponse(
#         status_code=exc.status_code,
#         content={
#             "error": exc.detail,
#             "status_code": exc.status_code,
#             "path": str(request.url)
#         }
#     )


# @app.exception_handler(Exception)
# async def general_exception_handler(request, exc):
#     """通用异常处理器"""
#     logger.error(f"Unhandled exception: {exc}", exc_info=True)
#     return JSONResponse(
#         status_code=500,
#         content={
#             "error": "Internal server error",
#             "status_code": 500,
#             "path": str(request.url)
#         }
#     )


# # 启动事件
# @app.on_event("startup")
# async def startup_event():
#     """应用启动时的初始化操作"""
#     logger.info("AVP Agent Service is starting up...")
    
#     if AGENTS_AVAILABLE:
#         logger.info("Agents are available and loaded")
#         try:
#             # Initialize root agent session
#             await root_session_service.create_session(
#                 app_name="avp",
#                 user_id="system",
#                 session_id="system_session"
#             )
#             logger.info("Root agent session initialized")
#         except Exception as e:
#             logger.error(f"Failed to initialize root agent session: {e}")
#     else:
#         logger.warning("Agents are not available - running in API-only mode")

