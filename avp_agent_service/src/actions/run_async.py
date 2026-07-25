import logging
from fastapi import APIRouter, Depends, Query, Request

import uuid
from src.actions.base import RespCode, RespStatus, BaseResponse
from src.sql.database import SessionLocal
from sqlalchemy import text

from pydantic import BaseModel
from src.session.session_service import enhanced_session_service as session_service, memory_service, FN_REFRESH_SHOT_TABLE, FN_REFRESH_MIX_PROJECT
from src.utils.response_parser import ResponseParser

from typing import Optional, Any
from google.adk.sessions import Session
from google.genai import types
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.apps.app import App
from google.adk.cli.utils import cleanup
from google.adk.runners import Runner
from src.agents.root_agent import root_agent as avp_root_agent
from src.agents.context_plugins import context_filter_plugin, events_compaction_config
from google.adk.events import event
from fastapi.responses import StreamingResponse
from src.auth_jwt import JWTBearer
from .session import AppNameEnum
from src.core.redis import redis_client
from src.core.redis_keys import RedisKey
from sse_starlette.sse import EventSourceResponse
from pydantic import BaseModel, Field
import threading
import time
from google.adk.events import event as adk_event
from enum import Enum
import asyncio
import traceback
import json
from typing import List, Dict

from src.agents.loop_prevention import AgentTransferTracker


router = APIRouter()
logger = logging.getLogger("avp_agent_service")


EVAL_SESSION_ID_PREFIX = "___eval___session___"

agent_map = {
    AppNameEnum.avp: avp_root_agent,
}

Event = event.Event


class MagicVarsDict(BaseModel):
    project_id: str = Field(default=None, description="项目id")
    mix_project_id: int = Field(default=None, description="混剪工程id")
    shooting_id: int = Field(default=None, description="分镜id")
    material_id: int = Field(default=None, description="素材id")
    txt_id: str = Field(default=None, description="文档id")
    var_name: str = Field(default=None, description="变量名")
    var_type: str = Field(default=None, description="变量类型")
    story_board_id: int = Field(default=None, description="故事板id")
    feishu_id: int = Field(default=None, description="飞书表格id")
    second_start: float = Field(default=None, description="切片开始时间")
    second_end: float = Field(default=None, description="切片结束时间")

class AgentRunRequest(BaseModel):
    app_name: str
    session_id: str
    # new_message: types.Content
    streaming: bool = False
    state_delta: Optional[dict[str, Any]] = None

    query: str = Field(description="The user query or request")
    magic_vars: Optional[List[MagicVarsDict]] = Field(default=None, description="Magic vars")
    ext: Optional[Dict[str, Any]] = Field(default=None, description="Extra data")


async def insert_form_to_events(session: Session, state_delta: dict) -> adk_event.Event:
    """将最新的 state_delta 插入到 session.events 中"""
    # 获取最新session以避免时间戳冲突
    latest_session = await session_service.get_session(app_name=session.app_name, user_id=session.user_id, session_id=session.id)

    for event in reversed(latest_session.events):  # 使用最新session的events
        parts = event.content.parts
        if not parts:
            continue

        part = parts[0]  # 每个 event 通常只有一个 part
        if part.function_response:
            fr = part.function_response

async def event_generator(new_message, streaming, user_id, session_id, state_delta, app_name):
    redis_key = RedisKey.adk_stream_response(session_id)
    runner = None
    runner_closed = False  # 标记runner是否已清理，避免重复清理
    
    try:
        if redis_client.exists(redis_key):
            redis_client.delete(redis_key)
            
        stream_mode = StreamingMode.SSE if streaming else StreamingMode.NONE
        # 确保 app_name 是字符串类型
        app_name_str = str(app_name) if app_name else "avp"
        _agent = agent_map.get(app_name)
        _app = App(
            name=app_name_str,
            root_agent=_agent,
            plugins=[context_filter_plugin],
            events_compaction_config=events_compaction_config,
        )
        runner = Runner(
            app=_app,
            session_service=session_service._session_service,  # 必须传原始的 session_service，不能传封装过的
            memory_service=memory_service,
        )
        print(new_message)
        print("#" * 30)
        if state_delta:
            try:
                query_session = await session_service.get_session(app_name=app_name_str, user_id=user_id, session_id=session_id)
            except Exception as e:
                logger.error(f"获取session失败: {str(e)}")
                raise

        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=new_message,
            state_delta=state_delta,
            run_config=RunConfig(streaming_mode=stream_mode),
        ):
            # Format as SSE data
            sse_event = event.model_dump_json(exclude_none=True, by_alias=True)
            logger.debug("Generated event in agent run streaming: %s", sse_event)
            print("???  ::: ", sse_event)

            # 为 Event 中的 functionCall 添加一个key，作为对调用该工具的描述
            event_dict = json.loads(sse_event)
            if "content" in event_dict and "parts" in event_dict["content"] and len(event_dict["content"]["parts"]) > 0:
                part = event_dict["content"]["parts"][0]
                function_call = part.get("functionCall")
                function_response = part.get("functionResponse")

                # 获取当前session的语言偏好
                _query_session = await session_service.get_session(app_name=app_name_str, user_id=user_id, session_id=session_id)
                if function_call:
                    fn_name = function_call.get("name")
                    description = session_service.get_description(fn_name, is_response=False)
                    event_dict["content"]["parts"][0]["functionCall"]["description"] = description

                elif function_response:
                    fn_name = function_response.get("name")
                    response_data = function_response.get("response", {})
                    tool_description = session_service.FN_NAME_TO_DESCRIPTION.get(fn_name, "")

                    # 使用统一的响应解析器生成 description
                    display_text, has_error, error_detail = ResponseParser.parse_response(
                        response=response_data,
                        tool_name=fn_name,
                        tool_description=tool_description,
                        default_success_msg=f"{tool_description}成功" if tool_description else "工具调用成功",
                        default_error_msg=f"{tool_description}失败" if tool_description else "工具调用失败"
                    )

                    event_dict["content"]["parts"][0]["functionResponse"]["description"] = display_text

                    # 可选：将详细错误信息也注入到 event 中（便于前端调试）
                    if error_detail:
                        event_dict["content"]["parts"][0]["functionResponse"]["error_detail"] = error_detail

                    # 为需要刷新镜头制作表的工具添加refresh字段和refresh_copy_id
                    if fn_name in FN_REFRESH_SHOT_TABLE:
                        event_dict["content"]["parts"][0]["functionResponse"]["refresh"] = "shot_table"
                        # 从response中获取copy_id作为刷新的表ID
                        if isinstance(response_data, dict):
                            data_obj = response_data.get("data", {})
                            if isinstance(data_obj, dict) and data_obj.get("copy_id"):
                                event_dict["content"]["parts"][0]["functionResponse"]["refresh_copy_id"] = data_obj.get("copy_id")
                    # 为需要刷新mix_project的工具添加refresh字段
                    elif fn_name in FN_REFRESH_MIX_PROJECT:
                        event_dict["content"]["parts"][0]["functionResponse"]["refresh"] = "mix_project"

                sse_event = json.dumps(event_dict, ensure_ascii=False)

            redis_client.xadd(redis_key, {"value": sse_event, "event": "result"})
            # yield f"{sse_event}"
        
        # 正常结束或中断结束，统一在finally中清理runner
            
    except Exception as e:
        logger.error(f"Error in event_generator: {str(e)}, {traceback.format_exc()}")
        error_event = Event(
            author=agent_map.get(app_name).name,
            content=types.Content(
                role="model",
                parts=[types.Part(text="The system encountered an error. Please try again later.")],
            ),
        )
        try:
            await session_service.append_event(
                session=await session_service.get_session(app_name=app_name_str, user_id=user_id, session_id=session_id), event=error_event
            )  # 记录错误事件
        except Exception as ex:
            logger.error(f"添加错误事件到session失败: {str(ex)}, {traceback.format_exc()}")

        redis_client.xadd(redis_key, {"value": f'{{"error": "{str(e)}"}}', "event": "errMsg"})

    finally:
        redis_client.xadd(redis_key, {"value": "", "end": 1})
        redis_client.expire(redis_key, 60 * 60 * 24 * 3)  # 3天后过期
        
        # 统一在finally中清理runner，避免重复清理
        if runner and not runner_closed:
            try:
                await cleanup.close_runners(list([runner]))
                runner_closed = True
            except Exception as e:
                logger.error(f"Error closing runner: {str(e)}")


def run_generator_thread(new_message, streaming, user_id, session_id, state_delta, app_name):
    def run_in_thread():
        asyncio.run(event_generator(new_message, streaming, user_id, session_id, state_delta, app_name))

    thread = threading.Thread(target=run_in_thread)
    thread.start()
    time.sleep(0.3)  # 确保线程启动


@router.post("/", name="提交新消息，后台开始处理")
async def agent_run_sse(req: AgentRunRequest, user_info: dict = Depends(JWTBearer())) -> EventSourceResponse:
    # SSE endpoint
    user_id = str(user_info.get("user_uid", "0"))
    try:
        session = await session_service.get_session(app_name=req.app_name, user_id=user_id, session_id=req.session_id)
        if not session:
            return BaseResponse(code=RespCode.PARAM_ERROR, status=RespStatus.FAIL, message="session not found").model_dump_json()
    except Exception as e:
        logger.error(f"获取session失败: {str(e)}")
        return BaseResponse(code=RespCode.PARAM_ERROR, status=RespStatus.FAIL, message="获取session失败，请稍后重试").model_dump_json()

    print(session.model_dump_json())
    
    # ====== ADK 1.29.0 兼容：确保 user_states 行存在 ======
    # ADK 1.29.0 的 append_event 严格要求 user_states 表有对应 (app_name, user_id) 记录。
    # 对于通过 session pool bind_user 绑定的用户，或升级前创建的老用户，
    # user_states 行可能不存在。这里做防御性补偿。
    try:
        app_name_str = str(req.app_name) if req.app_name else "avp"
        with SessionLocal() as db:
            db.execute(
                text(
                    "INSERT INTO user_states (app_name, user_id, state, update_time) "
                    "VALUES (:app_name, :user_id, :state, NOW()) "
                    "ON CONFLICT (app_name, user_id) DO NOTHING"
                ),
                {"app_name": app_name_str, "user_id": user_id, "state": "{}"}
            )
            db.commit()
    except Exception as e:
        logger.warning(f"[UserState] 确保 user_states 行存在时出错（非致命）: {str(e)}")

    # ==================== 强制重置防循环状态 ====================
    # 这是每个新请求的入口，必须在这里重置
    # 确保每个新请求都是干净的状态，不受上一个请求的影响
    if session and hasattr(session, 'state') and session.state is not None:
        AgentTransferTracker.clear_history(session.state)
        logger.info(f"[LoopPrevention] 新请求入口(async)，已重置防循环状态，session_id={req.session_id}")
    
    # ==================== 参数预处理：构建 state_delta ====================
    # 将 magic_vars 中的参数写入 session.state，确保所有 Agent 都能访问
    # 【重要】只有所有 magic_vars 中值一致的参数才展开到 state_delta 顶层
    # 不一致的参数（如 second_start/second_end）保留在 magic_vars 列表中，避免被覆盖
    state_delta = req.state_delta.copy() if req.state_delta else {}
    if req.magic_vars:
        # 收集每个 key 在所有 magic_vars 中出现的非 None 值集合
        all_values = {}
        for mv in req.magic_vars:
            mv_dict = mv.model_dump() if hasattr(mv, 'model_dump') else dict(mv)
            for key, value in mv_dict.items():
                if value is not None:
                    if key not in all_values:
                        all_values[key] = set()
                    all_values[key].add(value)
        
        # 只将所有 magic_vars 中值一致（唯一值）的参数写入 state_delta
        # 值不一致的参数（如不同的 second_start/second_end）不展开，保留在 magic_vars 列表中
        for key, values in all_values.items():
            if len(values) == 1:
                state_delta[key] = next(iter(values))
            else:
                logger.info(f"[参数预处理] 参数 {key} 在多个 magic_vars 中值不一致（{len(values)}个不同值），跳过展开到 state_delta")
    
    # 写入 user_uid
    if user_id:
        try:
            state_delta['user_uid'] = int(user_id)
        except (ValueError, TypeError):
            logger.warning(f"[参数预处理] user_id 转换失败: {user_id}")
    
    logger.info(f"[参数预处理] state_delta 已构建: {state_delta}")
    
    # ==================== 正确序列化 magic_vars 为 JSON ====================
    magic_vars_list = None
    if req.magic_vars:
        magic_vars_list = [mv.model_dump() if hasattr(mv, 'model_dump') else dict(mv) for mv in req.magic_vars]
    
    query_data = {
        "query": req.query,
        "magic_vars": magic_vars_list,
        "ext": req.ext,
        "user_id": int(user_id) if user_id else None
    }
    query_json = json.dumps(query_data, ensure_ascii=False)
    logger.info(f"query_json: {query_json}")
    user_content = types.Content(role='user', parts=[types.Part(text=query_json)])
    
    run_generator_thread(user_content, req.streaming, user_id, req.session_id, state_delta, req.app_name)
    # Returns a streaming response with the proper media type for SSE
    return BaseResponse(code=RespCode.SUCCESS, status=RespStatus.SUCCESS, message="ok").model_dump_json()


class InterruptRequest(BaseModel):
    session_id: str = Field(description="会话ID")


@router.post("/interrupt", name="中断当前对话")
async def interrupt_session(req: InterruptRequest, user_info: dict = Depends(JWTBearer())) -> dict:
    """
    中断指定session的对话
    
    - 设置Redis中断标志位
    - run.py 的 event_generator 会在下一次循环时检测到标志并停止
    - 返回中断请求已发送的确认
    """
    session_id = req.session_id
    interrupt_key = RedisKey.interrupt(session_id)
    
    # 检查是否有正在进行的对话
    # running_key 由 run.py 在对话开始时设置，对话结束时清理
    running_key = RedisKey.running_session(session_id)
    
    running_exists = redis_client.exists(running_key)
    logger.info(f"[Interrupt] 检查 session_id: {session_id}, running_key exists: {running_exists}")
    
    if not running_exists:
        return BaseResponse(
            code=RespCode.PARAM_ERROR, 
            status=RespStatus.FAIL, 
            message="没有正在进行的对话"
        ).model_dump()
    
    # 设置中断标志，5分钟过期（防止遗留）
    redis_client.set(interrupt_key, "1", ex=300)
    
    logger.info(f"[Interrupt] 设置中断标志，session_id={session_id}, user_uid={user_info.get('user_uid')}")
    
    return BaseResponse(
        code=RespCode.SUCCESS, 
        status=RespStatus.SUCCESS, 
        message="中断请求已发送"
    ).model_dump()
