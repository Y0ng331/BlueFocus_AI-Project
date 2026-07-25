import asyncio
import logging
from fastapi import APIRouter, Depends, Query, Request

import uuid
from src.actions.base import RespCode, RespStatus, BaseResponse
from src.sql.database import SessionLocal
from sqlalchemy import text
from src.session.session_service import enhanced_session_service as session_service, memory_service
from src.core.redis import redis_client
from src.core.redis_keys import RedisKey
from sse_starlette.sse import EventSourceResponse

from pydantic import BaseModel

from src.agents.root_agent import root_agent as avp_root_agent
# from src.agents.anime_agent import blueneo_main_agent as avp_root_agent

from src.agents.input import ROOT_AGENT_NAME
from src.agents.loop_prevention import AgentTransferTracker
from src.agents.intent_safety import save_user_message, clear_safety_states
from src.agents.claude_agent.claude_agent import claude_agent
from src.agents.claude_agent.skill_creator_agent import claude_skill_creator_agent
from src.agents.context_plugins import context_filter_plugin, events_compaction_config

# 允许标记为 final 的 agent 列表（root_agent 及其直接子 agent）
# 更深层的子 agent（如 mixproject_shot_sticker_manager）不应该标记为 final

FINAL_ALLOWED_AGENTS = {
    ROOT_AGENT_NAME,  # avp_agent
    "mix_project_agent_v2",
    "mix_project_agent_v3",  # 添加 v3 支持
    "blueneo_main_agent",
    claude_agent.name,
    claude_skill_creator_agent.name,
}

# 允许显示文本内容的 agent 列表
# 子 agent 的文本总结会被过滤，只保留顶级 agent 的结果，避免重复显示
DISPLAY_TEXT_ALLOWED_AGENTS = {
    ROOT_AGENT_NAME,  # avp_agent
    "mix_project_agent_v2",
    "mix_project_agent_v3",
    "blueneo_main_agent",
    claude_agent.name,
    claude_skill_creator_agent.name,
}

from typing import Optional, Any
from google.genai import types
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.apps.app import App
from google.adk.cli.utils import cleanup
from google.adk.runners import Runner
from google.adk.events import event
from fastapi.responses import StreamingResponse
from src.auth_jwt import JWTBearer
from .session import AppNameEnum
from .run_async import AgentRunRequest
from src.session.session_service import FN_NAME_TO_DESCRIPTION, AGENT_NAME_TO_DESCRIPTION, FN_REFRESH_SHOT_TABLE, FN_REFRESH_MIX_PROJECT, APP_NAME
from src.tools.get_capital_tool import OP_UPDATE, OP_QUERY, OP_CREATE
from src.utils.response_parser import ResponseParser

import traceback
import json
from typing import List, Dict

from src.actions.run_cc_event import wrap_cc_event_stream, wrap_cc_sse_stream
from src.utils.redis_lock import try_acquire, release

router = APIRouter()
logger = logging.getLogger("avp_agent_service")


EVAL_SESSION_ID_PREFIX = "___eval___session___"

agent_map = {AppNameEnum.avp: avp_root_agent}

Event = event.Event


# class AgentRunRequest(BaseModel):
#     app_name: AppNameEnum
#     session_id: str
#     new_message: types.Content
#     streaming: bool = True
#     state_delta: Optional[dict[str, Any]] = None


# {"appName":"avp_agent",
#  "userId":"default",
#  "sessionId":"session_1756201090777",
#  "newMessage":{"role":"user","parts":[{"text":"nihao"}]},
#  "streaming":true,
#  "stateDelta":{}}


@router.post("/", name="提交新消息, 同步返回sse结果")
async def agent_run_sse(req: AgentRunRequest, user_info: dict = Depends(JWTBearer())) -> EventSourceResponse:
    # SSE endpoint
    print(user_info)
    user_id = str(user_info.get("user_uid", "0"))
    # 确保 app_name 是字符串类型
    app_name_str = str(req.app_name) if req.app_name else "avp"
    try:
        session = await session_service.get_session(app_name=app_name_str, user_id=user_id, session_id=req.session_id)
        if not session:
            return BaseResponse(code=RespCode.PARAM_ERROR, status=RespStatus.FAIL, message="session not found")
    except Exception as e:
        logger.error(f"获取session失败: {str(e)}")
        return BaseResponse(code=RespCode.PARAM_ERROR, status=RespStatus.FAIL, message="获取session失败，请稍后重试").model_dump_json()

    # ====== ADK 1.29.0 兼容：确保 user_states 行存在 ======
    # ADK 1.29.0 的 append_event 严格要求 user_states 表有对应 (app_name, user_id) 记录。
    # 对于通过 session pool bind_user 绑定的用户，或升级前创建的老用户，
    # user_states 行可能不存在。这里做防御性补偿，确保不会因缺少该行而报错。
    try:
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

    # 中断相关的 key - 在返回 EventSourceResponse 之前就设置，确保中断接口能检测到
    interrupt_key = RedisKey.interrupt(req.session_id)
    running_key = RedisKey.running_session(req.session_id)

    # 互斥：尝试用 NX 抢占 session 锁，防止与回调/轮询注入并发写同一 session
    lock_acquired = try_acquire(running_key, "1", ttl=300)
    if not lock_acquired:
        # session 正在被占用（可能是回调注入或其他 SSE），等待短暂后重试一次
        await asyncio.sleep(1)
        lock_acquired = try_acquire(running_key, "1", ttl=300)
        if not lock_acquired:
            logger.warning(f"[Run] session 正忙，拒绝请求: {req.session_id}")
            async def busy_generator():
                yield json.dumps({"text": "当前会话正在处理中，请稍后再试", "final": "true"})
            return EventSourceResponse(wrap_cc_sse_stream(busy_generator()))
    logger.info(f"[Run] 获取 session 锁: {running_key}, session_id={req.session_id}")

    # 清理可能存在的旧中断标志
    if redis_client.exists(interrupt_key):
        redis_client.delete(interrupt_key)

    async def event_generator():
        interrupted = False
        runner = None
        
        try:
            logger.info(f"开始执行agent_run_sse, session_id={req.session_id}")
            
            # ==================== 强制重置防循环状态和安全状态 ====================
            # 这是每个新请求的入口，必须在这里重置
            # 确保每个新请求都是干净的状态，不受上一个请求的影响
            if session and hasattr(session, 'state') and session.state is not None:
                AgentTransferTracker.clear_history(session.state)
                clear_safety_states(session.state)
                logger.info(f"[LoopPrevention] 新请求入口，已重置防循环状态，session_id={req.session_id}")
                
                # ==================== 保存用户消息用于意图安全检查 ====================
                # 在这里保存用户消息，后续的 Agent 可以从 state 中读取
                # 用于检测 LLM 幻觉（如用户说"打开咖啡"但 LLM 执行删除）
                if req.query:
                    save_user_message(session.state, req.query)
                    logger.info(f"[IntentSafety] 已保存用户消息用于意图检查: {req.query[:50]}...")
            
            stream_mode = StreamingMode.SSE if req.streaming else StreamingMode.NONE
            _agent = agent_map.get(req.app_name)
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
            logger.info(f"runner: {runner}")
            redis_client.set(RedisKey.authorization(user_id), "Bearer " + user_info.get("jwt_token", ""), ex=60 * 20)
            logger.info(f"redis_client: {redis_client}")
            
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
                            # 使用 str 转换以支持 set 比较（float 等类型）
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
                # exclude_none=True 避免将 None 字段序列化进 JSON，
                # 否则 {"mix_project_id": null} 会触发 ROOT_INSTRUCTION 的 magic_vars 路由规则
                magic_vars_list = [
                    mv.model_dump(exclude_none=True) if hasattr(mv, 'model_dump') else {k: v for k, v in dict(mv).items() if v is not None}
                    for mv in req.magic_vars
                ]
                # 全部为空对象时，不传 magic_vars，避免 LLM 误判
                if all(len(m) == 0 for m in magic_vars_list):
                    magic_vars_list = None
            
            query_data = {
                "query": req.query,
                "magic_vars": magic_vars_list,
                "ext": req.ext,
                "user_id": int(user_id) if user_id else None
            }
            query_json = json.dumps(query_data, ensure_ascii=False)
            logger.info(f"query_json: {query_json}")
            user_content = types.Content(role='user', parts=[types.Part(text=query_json)])
            logger.info(f"user_content: {user_content}")

            res_list = []
            text = ""
            author = ""
            # 用于去重 transfer_to_agent 事件，避免 partial 和完整事件都被打印
            seen_transfer_events = set()
            async for event in wrap_cc_event_stream(runner.run_async(
                user_id=user_id,
                session_id=req.session_id,
                new_message=user_content,
                state_delta=state_delta,  # 使用新构建的 state_delta
                run_config=RunConfig(streaming_mode=stream_mode),
            )):
                # ========== 中断检查 ==========
                if redis_client.exists(interrupt_key):
                    logger.info(f"[Interrupt] 检测到中断请求，session_id={req.session_id}")
                    redis_client.delete(interrupt_key)
                    interrupted = True
                    
                    # 发送中断事件给前端（JSON 格式）
                    interrupt_data = {
                        "interrupted": True,
                        "message": "用户主动中断对话",
                        "author": "system",
                        "final": True  # 标记为最终事件，通知 Engine 层对话已结束
                    }
                    yield json.dumps(interrupt_data, ensure_ascii=False)
                    break  # 退出生成器循环
                # ========== 中断检查结束 ==========
                
                if event:
                    logger.info(f"event: {event}")
                # Format as SSE data
                sse_event = event.model_dump_json(exclude_none=True, by_alias=True)
                logger.debug("Generated event in agent run streaming: %s", sse_event)
                
                # 过滤 partial=True 的事件，避免重复处理
                # ADK 会先发送 partial=True 的部分事件，再发送 partial=False 的完整事件
                if event and event.partial:
                    # 检查是否有 transfer_to_agent 的 function_call
                    has_transfer_to_agent = False
                    if event.content and event.content.parts:
                        for part in event.content.parts:
                            if part.function_call and part.function_call.name == "transfer_to_agent":
                                has_transfer_to_agent = True
                                agent_name = part.function_call.args.get('agent_name', '') if part.function_call.args else ''
                                transfer_key = f"{event.author}:transfer_to_agent:{agent_name}:call"
                                seen_transfer_events.add(transfer_key)
                                logger.debug(f"记录 partial transfer_to_agent 事件: {transfer_key}")
                    
                    # 如果有 transfer_to_agent，需要立即处理并返回给 engine
                    # 不能跳过，否则 function_call 不会被返回
                    if has_transfer_to_agent:
                        # 先输出累积的文本（如果有）
                        if text:
                            data = {
                                "display": True,
                                "text": text,
                                "author": author
                            }
                            yield json.dumps(data, ensure_ascii=False)
                            text = ""
                            author = ""
                        # 然后处理 transfer_to_agent 事件
                        answer = print_event(event, res_list)
                        for data in answer:
                            if data.get("display") is not False:
                                yield json.dumps(data, ensure_ascii=False)
                        continue

                    # 只累积允许显示的 agent 的文本内容
                    # 子 agent 的文本总结会被过滤，避免重复显示
                    if event.author in DISPLAY_TEXT_ALLOWED_AGENTS:
                        for i in range(len(event.content.parts)):
                            part = event.content.parts[i]
                            # 跳过没有text内容的part（如function_call）
                            if part.text is None:
                                continue
                            if not part.thought:
                                text += part.text
                                author = event.author
                            else:
                                data = {
                                    "text": part.text,
                                    "author": event.author,
                                    "thought": True
                                }
                                yield json.dumps(data, ensure_ascii=False)
                    else:
                        # 子 agent 的文本内容不累积，但 thought 仍然可以显示（用于调试）
                        for i in range(len(event.content.parts)):
                            part = event.content.parts[i]
                            if part.text and part.thought:
                                data = {
                                    "text": part.text,
                                    "author": event.author,
                                    "thought": True
                                }
                                yield json.dumps(data, ensure_ascii=False)
                        logger.debug(f"跳过子 agent {event.author} 的文本内容累积")
                    # partial 事件处理完毕，跳过后续的 print_event 处理
                    # 这样可以避免 transfer_to_agent 等 function_call 被重复打印
                    continue

                # ========== 移除 partial=False 时的提前输出 ==========
                # 原逻辑：在 partial=False 事件到达时立即输出累积的文本
                # 问题：ADK streaming 事件顺序可能乱序，partial=False 可能先于实际完整内容
                # 新逻辑：只累积文本，在循环结束后统一输出（第321-336行）
                # 
                # 如果是最终响应且有累积文本，记录日志但不立即输出
                if not event.partial and text:
                    logger.debug(f"[run.py] partial=False 事件到达，当前累积文本长度={len(text)}，等待循环结束后输出")
                    # 记录是否是最终响应，用于循环结束后判断
                    if event.is_final_response() and event.author in FINAL_ALLOWED_AGENTS:
                        # 标记需要添加 final 标记
                        pass  # 循环结束后会在输出时检查
                # ========== 移除提前输出逻辑结束 ==========

                # 对 transfer_to_agent 事件进行去重处理
                # ADK 会先发送 partial=True 的部分事件，再发送 partial=False 的完整事件
                # 如果 partial=True 时已经记录过，则跳过 partial=False 的完整事件
                if event and event.content and event.content.parts:
                    skip_event = False
                    for part in event.content.parts:
                        if part.function_call and part.function_call.name == "transfer_to_agent":
                            # 生成唯一标识：author + function_name + agent_name
                            agent_name = part.function_call.args.get('agent_name', '') if part.function_call.args else ''
                            transfer_key = f"{event.author}:transfer_to_agent:{agent_name}:call"
                            if transfer_key in seen_transfer_events:
                                skip_event = True
                                logger.debug(f"跳过重复的 transfer_to_agent 事件: {transfer_key}")
                            # 注意：不再在这里添加到 seen_transfer_events，因为已经在 partial=True 时添加过了
                    if skip_event:
                        continue

                answer = print_event(event, res_list)
                for data in answer:
                    if data.get("display") is not False:
                        yield json.dumps(data, ensure_ascii=False)

            
            # ========== 循环结束后，输出剩余的累积文本（防止截断）==========
            # ADK Runner 可能在 partial=False 事件之前就结束循环
            # 此时 text 中可能还有未输出的累积内容
            if text:
                data = {
                    "display": True,
                    "text": text,
                    "author": author,
                    "final": True if author in FINAL_ALLOWED_AGENTS else False
                }
                if len(res_list) > 0:
                    data["data"] = {'res_list': res_list}
                logger.info(f"[run.py] 循环结束后输出剩余累积文本: author={author}, text长度={len(text)}")
                yield json.dumps(data, ensure_ascii=False)
                text = ""
                author = ""
            # ========== 循环结束后处理完毕 ==========
                
            await cleanup.close_runners(list([runner]))
            runner = None  # 标记已清理
        except Exception as e:
            logger.error(f"Error in event_generator: {str(e)}")
            error_event = Event(
                author="avp_agent",
                content=types.Content(
                    role="model",
                    parts=[types.Part(text="The system encountered an error. Please try again later.")],
                ),
            )
            try:
                # ADK 1.29.0+ 引入了更严格的 session 版本检查（_storage_update_marker），
                # runner 运行过程中会修改 session，导致旧的 session 对象变为 stale。
                # 因此在 append_event 之前，必须先重新加载最新的 session。
                fresh_session = await session_service.get_session(
                    app_name=APP_NAME, user_id=user_id, session_id=req.session_id
                )
                if fresh_session:
                    await session_service.append_event(session=fresh_session, event=error_event)
                else:
                    logger.warning(f"无法重新加载session来记录错误事件, session_id={req.session_id}")
            except Exception as ex:
                logger.error(f"添加错误事件到session失败: {str(ex)}, {traceback.format_exc()}")

            # You might want to yield an error event here
            yield f'{{"error": "{str(e)}"}}'
        finally:
            # 原子释放 session 锁（仅当值仍为 "1" 时才删除）
            release(running_key, "1")
            
            # 清理 runner（如果还没清理）
            if runner:
                try:
                    await cleanup.close_runners(list([runner]))
                    if interrupted:
                        logger.info(f"[Interrupt] Runner已清理，session_id={req.session_id}")
                except Exception as e:
                    logger.error(f"Error closing runner: {str(e)}")

    # return StreamingResponse(event_generator(), media_type="text/event-stream")
    return EventSourceResponse(wrap_cc_sse_stream(event_generator()))


def print_event(event: Event, res_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    data_list = []
    transfer_to_agent = True
    # logger.info(f"event: {event}")
    if event and event.content and event.content.parts:
        total_parts = len(event.content.parts)
        for i in range(total_parts):
            data = {}
            if event.actions.state_delta and len(event.actions.state_delta) > 0:
                data["display"] = True

            # 只有 root_agent 及其直接子 agent 的响应才标记为 final
            # 更深层的子 agent（如 mixproject_shot_sticker_manager）不应该标记为 final
            # 【重要修复 2026-04-20】：只有最后一个非 thought 的 part 才标记为 final
            # 否则 Engine 层收到 thought+final 事件后会停止消费，丢失后续的 text 事件
            is_thought = event.content.parts[i].thought if hasattr(event.content.parts[i], 'thought') else False
            is_last_part = (i == total_parts - 1)
            
            # final 条件：
            # 1. 事件本身是 final response
            # 2. 是允许的 agent
            # 3. 是最后一个 part
            # 4. 不是 thought（thought 事件永远不带 final，让 text 事件来带 final）
            if event.is_final_response() and event.author in FINAL_ALLOWED_AGENTS and is_last_part and not is_thought:
                data["final"] = True
            
            if event and event.content and event.content.parts:
                if event.content.parts[i].text:
                    data["text"] = event.content.parts[i].text
                
                if event.content.parts[i].thought:
                    data["thought"] = True

                if event.content.parts[i].function_call:
                    # data["function_call"] = event.content.parts[0].function_call
                    fn_name = event.content.parts[i].function_call.name
                    data["function_name"] = fn_name
                    # 转发 function_call id 供前端精确配对 call/response
                    fn_call_id = event.content.parts[i].function_call.id
                    if fn_call_id:
                        data["function_call_id"] = fn_call_id

                    args = event.content.parts[i].function_call.args
                    
                    if fn_name == "transfer_to_agent":
                        data["display"] = transfer_to_agent
                        if event.content.parts[i].function_call.args:
                            data["to_agent"] = event.content.parts[i].function_call.args['agent_name']
                            if data["to_agent"] == ROOT_AGENT_NAME:
                                data["to_root"] = True
                            
                            if AGENT_NAME_TO_DESCRIPTION.get(data["to_agent"]):
                                data["text"] = AGENT_NAME_TO_DESCRIPTION.get(data["to_agent"])

                        if event.author == ROOT_AGENT_NAME:
                            data["from_root"] = True

                    if "text" not in data and fn_name:
                        data["text"] = FN_NAME_TO_DESCRIPTION.get(fn_name, fn_name)
                    data["function_call"] = True

                    if args:
                        sub_data = add_function_call_description(fn_name, args, function_call_id=data.get("function_call_id", ""))
                        if sub_data:
                            data['data'] = sub_data

                if event.content.parts[i].function_response:
                    # data["function_response"] = event.content.parts[0].function_response
                    fn_name = event.content.parts[i].function_response.name
                    data["function_name"] = fn_name
                    # 转发 function_call id 供前端精确配对 call/response
                    fn_resp_id = event.content.parts[i].function_response.id
                    if fn_resp_id:
                        data["function_call_id"] = fn_resp_id
                    if fn_name == "transfer_to_agent":
                        data["display"] = transfer_to_agent
                    else:
                        tool_description = FN_NAME_TO_DESCRIPTION.get(fn_name, "")
                        resp = event.content.parts[i].function_response.response

                        # 使用统一的响应解析器
                        display_text, has_error, error_detail = ResponseParser.parse_response(
                            response=resp,
                            tool_name=fn_name,
                            tool_description=tool_description,
                            default_success_msg="工具调用成功",
                            default_error_msg="工具调用失败，请检查后重试"
                        )

                        data["text"] = display_text

                        # 如果有错误，添加错误标识和详细信息
                        if has_error:
                            data["error"] = True
                            if error_detail:
                                data["error_detail"] = error_detail
                        else:
                            # 成功时，添加 ext_data 到结果列表
                            if resp.get("code") == 0 and resp.get("ext_data"):
                                res_list.append(resp.get("ext_data"))

                        # 为需要刷新镜头制作表的工具添加refresh字段和refresh_copy_id
                        if fn_name in FN_REFRESH_SHOT_TABLE:
                            data["refresh"] = "shot_table"
                            # 从response中获取copy_id作为刷新的表ID
                            if isinstance(resp, dict) and resp.get("data") and isinstance(resp.get("data"), dict) and resp.get("data").get("copy_id"):
                                data["refresh_copy_id"] = resp.get("data").get("copy_id")
                        # 为需要刷新mix_project的工具添加refresh字段
                        elif fn_name in FN_REFRESH_MIX_PROJECT:
                            data["refresh"] = "mix_project"

                    data["function_response"] = True

                if event.author:
                    data["author"] = event.author
                if data.get("final") and len(res_list) > 0:
                    if "data" not in data or not isinstance(data["data"], dict):
                        data["data"] = {}
                    data["data"].update({'res_list': res_list})
            logger.info("===========")
            logger.info(data)
            logger.info("===========")
            data_list.append(data)
    return data_list

def add_function_call_description(fn_name: str, args: dict, function_call_id: str = "") -> Dict:
    try:
        data = {}
        # 根据fn_name和args，返回对应的描述
        mix_project_id_tool = {
            "update_mixproject_info": OP_UPDATE,
            "query_global_fill_background": OP_QUERY,
            "update_global_fill_background": OP_UPDATE,
            "query_global_filter": OP_QUERY,
            "update_global_filter": OP_UPDATE,
            "query_global_bgm": OP_QUERY,
            "update_global_bgm": OP_UPDATE,
            "upload_global_bgm": OP_UPDATE,
            "delete_global_bgm": OP_UPDATE,
            "query_global_captions": OP_QUERY,
            "update_global_captions": OP_UPDATE,
            "query_global_sticker": OP_QUERY,
            "update_global_sticker": OP_UPDATE,
            "upload_global_sticker": OP_UPDATE,
            "delete_global_sticker": OP_UPDATE,
            "query_global_audio_config": OP_QUERY,
            "update_global_audio_config": OP_UPDATE,
            "upload_global_audio": OP_UPDATE,
            "delete_global_audio": OP_UPDATE,
            "query_shooting_list": OP_QUERY,
            "update_shooting_info": OP_UPDATE,
            "delete_shooting": OP_UPDATE,
            "add_shooting": OP_UPDATE,
            "update_shooting_structure": OP_UPDATE,
            "get_shot_video_info": OP_QUERY,
            "update_shot_video_config": OP_UPDATE,
            "upload_shot_video_material": OP_UPDATE,
            "delete_shot_video_material": OP_UPDATE,
            "get_shot_audio_config": OP_QUERY,
            "update_shot_audio_config": OP_UPDATE,
            "upload_shot_local_audio": OP_UPDATE,
            "delete_shot_local_audio": OP_UPDATE,
            "get_shot_caption_info": OP_QUERY,
            "update_shot_caption": OP_UPDATE,
            "query_shot_sticker": OP_QUERY,
            "edit_shot_sticker": OP_UPDATE,
            "upload_shot_sticker": OP_UPDATE,
            "delete_shot_sticker": OP_UPDATE,
            "get_shot_sound_effects": OP_QUERY,
            "update_shot_sound_effects": OP_UPDATE,
            "upload_shot_sound_effect": OP_UPDATE,
            "delete_shot_sound_effect": OP_UPDATE,
            "export_to_capcut": OP_CREATE,
            "export_to_xml": OP_CREATE,
            "export_to_final_video": OP_CREATE
        }

        if fn_name in mix_project_id_tool and args.get("mix_project_id", None) is not None:
            data["mix_project_id"] = int(args.get("mix_project_id"))
            data["operation"] = mix_project_id_tool[fn_name]

        # 用户交互工具：完整透传 args 给前端渲染表单
        if fn_name == "ask_user_interact":
            data.update(args)

        # HITL 审批工具：注入 hitl_pending 标记，前端收到 data.hitl_pending=true 时展示审批 UI
        if fn_name.startswith("blue_exec_api_"):
            api_code = fn_name[len("blue_exec_api_"):]
            try:
                from src.sql.blue_api_repo import get_api_by_code
                cfg = get_api_by_code(api_code)
                if cfg and cfg.get("need_user_approval"):
                    data["hitl_pending"] = True
                    data["tool_use_id"] = function_call_id
                    data["api_name"] = cfg.get("api_name") or api_code
                    data["api_body"] = args.get("body")
            except Exception:
                pass

        return data
    except Exception as e:
        logger.error(f"添加函数调用描述失败: {str(e)}, {traceback.format_exc()}")
        return {}
