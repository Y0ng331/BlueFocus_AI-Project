"""
Mix Project Agent V3 - 重构后的父Agent

架构: mix_project_agent_v3 → 7个子Agent

功能增强:
- Todo List: 基于ADK Planner机制，在Agent思考后生成任务计划并持久化到session.state
"""
import logging
from typing import Optional, Any, Dict

logger = logging.getLogger("avp_agent_service")

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from src.agents.input import MODEL_NAME, MixProjectInput
from src.agents.prompts_v3.mixproject_agent_v3 import MIX_PROJECT_AGENT_V3_INSTRUCTION
from src.agents.mix_project_agent_team_v3 import (
    mixproject_info_manager,
    mixproject_global_config_manager,
    mixproject_global_media_manager,
    mixproject_shot_config_manager,
    mixproject_shot_video_manager,
    mixproject_shot_media_manager,
    mixproject_video_export_manager,
)
from src.agents.todo_planner import (
    TodoPlanner,
    TodoListManager,
    get_todo_progress,
)
from src.agents.loop_prevention import (
    AgentTransferTracker,
    check_and_handle_loop,  # 父Agent保留使用，用于检测真正的死循环
)


# ============================================================================
# 辅助函数
# ============================================================================

def _extract_magic_vars_from_request(llm_request: LlmRequest) -> Optional[list]:
    """
    从LlmRequest中提取magic_vars
    用户消息格式: {"query": "...", "magic_vars": [...], "ext": {...}, "user_id": ...}
    """
    try:
        if llm_request.contents:
            # 遍历contents找到最后一个user消息
            for content in reversed(llm_request.contents):
                if content.role == "user" and content.parts:
                    for part in content.parts:
                        if hasattr(part, 'text') and part.text:
                            text = part.text.strip()
                            # 尝试解析JSON格式的用户消息
                            if text.startswith('{') and text.endswith('}'):
                                try:
                                    import json
                                    data = json.loads(text)
                                    if isinstance(data, dict) and 'magic_vars' in data:
                                        return data.get('magic_vars')
                                except json.JSONDecodeError:
                                    pass
    except Exception as e:
        logger.error(f"[参数预处理] 提取magic_vars失败: {e}")
    return None


def _count_user_messages_with_query(llm_request: LlmRequest) -> int:
    """
    统计LlmRequest中包含query字段的用户消息数量
    用于判断当前是第几轮用户请求
    """
    count = 0
    try:
        if llm_request.contents:
            for content in llm_request.contents:
                if content.role == "user" and content.parts:
                    for part in content.parts:
                        if hasattr(part, 'text') and part.text:
                            text = part.text.strip()
                            if text.startswith('{') and text.endswith('}'):
                                try:
                                    import json
                                    data = json.loads(text)
                                    if isinstance(data, dict) and 'query' in data:
                                        count += 1
                                except json.JSONDecodeError:
                                    pass
    except Exception as e:
        logger.error(f"[参数预处理] 统计用户消息失败: {e}")
    return count


def _is_new_user_request(llm_request: LlmRequest, state: dict) -> bool:
    """
    检测是否是新的用户请求轮次
    
    通过比较当前用户消息数量与上次记录的数量来判断
    如果数量增加了，说明有新的用户请求
    """
    try:
        current_count = _count_user_messages_with_query(llm_request)
        last_count = state.get('_last_user_message_count', 0)
        
        if current_count > last_count:
            # 有新的用户请求
            state['_last_user_message_count'] = current_count
            logger.info(f"[参数预处理] 检测到新用户请求，轮次: {last_count} -> {current_count}")
            return True
        elif current_count == 0 and last_count == 0:
            # 第一次请求
            return True
        
    except Exception as e:
        logger.error(f"[参数预处理] 检测新请求失败: {e}")
    return False


# ============================================================================
# 参数预处理回调函数 (before_model_callback)
# ============================================================================

async def prepare_params_for_sub_agents(
    callback_context: CallbackContext, 
    llm_request: LlmRequest
) -> Optional[LlmResponse]:
    """
    在模型调用前，从 magic_vars 和系统上下文中提取参数并写入 session.state
    这样子 Agent 可以直接从 session.state 中读取这些参数
    
    功能：
    1. 参数预处理（A类系统参数、B类magic_vars参数）
    2. 新请求检测：清除旧的 TODO List
    
    参数分类：
    - A类（系统参数）: user_uid - 从 session.user_id 获取
    - B类（magic_vars参数）: project_id, mix_project_id, shooting_id 等 - 从 magic_vars 获取
    
    注意：Todo List 的初始化和更新由 TodoPlanner 负责处理
    """
    try:
        session = callback_context.session
        state = session.state
        
        # ==================== 新请求检测：清除旧的 TODO List 和循环历史 ====================
        # 检查是否是新的用户请求轮次（通过比较用户消息数量判断）
        is_new_request = _is_new_user_request(llm_request, state)
        if is_new_request:
            # 检测到新的用户请求
            # 清除旧的 TODO List
            if TodoListManager.has_todo_list(state):
                logger.info("[参数预处理] 检测到新用户请求，清除旧的 TODO List")
                TodoListManager.clear_todo_list(state)
            # 清除循环检测历史
            AgentTransferTracker.clear_history(state)
            logger.info("[参数预处理] 检测到新用户请求，清除循环检测历史")
        
        # ==================== 循环检测 ====================
        # 只有新用户请求时才记录父Agent访问（auto_record=True）
        # 如果是子Agent返回，不增加计数（auto_record=False）
        agent_name = "mix_project_agent_v3"
        loop_response = check_and_handle_loop(state, agent_name, auto_record=is_new_request)
        if loop_response:
            logger.warning(f"[参数预处理] 检测到循环，返回兜底响应")
            return loop_response
        
        # ==================== A类参数：系统参数 ====================
        # user_uid: 从 session.user_id 转换（ADK 中 user_id 是字符串）
        if session.user_id:
            try:
                state['user_uid'] = int(session.user_id)
                logger.debug(f"[参数预处理] user_uid 已写入 session.state: {state['user_uid']}")
            except (ValueError, TypeError):
                logger.warning(f"[参数预处理] user_id 转换失败: {session.user_id}")
        
        # ==================== B类参数：从 magic_vars 提取 ====================
        # magic_vars 可能存储在 state 中，也可能在用户消息的 JSON 中
        magic_vars = state.get('magic_vars', [])
        
        # 如果 state 中没有 magic_vars，尝试从当前请求的用户消息中解析
        if not magic_vars:
            magic_vars = _extract_magic_vars_from_request(llm_request)
            if magic_vars:
                logger.info(f"[参数预处理] 从用户消息中提取到 magic_vars: {magic_vars}")
                # 将 magic_vars 保存到 state 中，供后续使用
                state['magic_vars'] = magic_vars
        
        # 如果还是没有，尝试从 session.events 中获取
        if not magic_vars and session.events:
            for event in reversed(session.events):
                if hasattr(event, 'content') and event.content:
                    # 检查 event 的 state_delta 中是否有 magic_vars
                    if hasattr(event, 'actions') and event.actions:
                        event_state = getattr(event.actions, 'state_delta', {})
                        if event_state and 'magic_vars' in event_state:
                            magic_vars = event_state['magic_vars']
                            break
        
        # 定义需要从 magic_vars 提取的参数列表
        magic_var_params = [
            'project_id',       # 项目ID（必需）
            'mix_project_id',   # 混剪工程ID（可选）
            'shooting_id',      # 分镜ID（可选）
            'material_id',      # 素材ID（可选）
            'story_board_id',   # 故事板ID（可选）
            'shooting_script_id',  # 分镜脚本ID（可选）
            'txt_id',           # 文本ID（可选）
            'second_start',     # 切片开始时间（可选）
            'second_end',       # 切片结束时间（可选）
        ]
        
        # 从 magic_vars 列表中提取参数
        # 【重要】只有所有 magic_vars 中值一致的参数才写入 state 顶层
        # 不一致的参数（如不同的 second_start/second_end）保留在 magic_vars 列表中，避免被覆盖
        if isinstance(magic_vars, list) and len(magic_vars) > 0:
            # 收集每个参数在所有 magic_vars 中出现的非 None 值集合
            all_values = {}
            for var in magic_vars:
                if isinstance(var, dict):
                    for param_name in magic_var_params:
                        if param_name in var and var[param_name] is not None:
                            if param_name not in all_values:
                                all_values[param_name] = set()
                            all_values[param_name].add(var[param_name])
                elif hasattr(var, 'var_name') and hasattr(var, 'var_value'):
                    if var.var_name in magic_var_params and var.var_value is not None:
                        if var.var_name not in all_values:
                            all_values[var.var_name] = set()
                        all_values[var.var_name].add(var.var_value)
                else:
                    for param_name in magic_var_params:
                        if hasattr(var, param_name):
                            value = getattr(var, param_name)
                            if value is not None:
                                if param_name not in all_values:
                                    all_values[param_name] = set()
                                all_values[param_name].add(value)
            
            # 只将值一致（唯一值）的参数写入 state
            # 值不一致的参数保留在 magic_vars 列表中供 Agent 按需读取
            for param_name, values in all_values.items():
                if len(values) == 1:
                    state[param_name] = next(iter(values))
                    logger.debug(f"[参数预处理] {param_name} 已写入 session.state: {state[param_name]}")
                else:
                    logger.info(f"[参数预处理] {param_name} 在多个 magic_vars 中值不一致（{len(values)}个不同值），跳过写入 state 顶层")
        
        # 特殊处理：如果 magic_vars 中直接包含这些字段（非列表格式）
        if isinstance(magic_vars, dict):
            for param_name in magic_var_params:
                if param_name in magic_vars and magic_vars[param_name] is not None:
                    state[param_name] = magic_vars[param_name]
                    logger.debug(f"[参数预处理] {param_name} 已写入 session.state: {magic_vars[param_name]}")
        
        # ==================== 参数验证 ====================
        # 检查必需参数 project_id
        if not state.get('project_id'):
            logger.warning("[参数预处理] project_id 未找到，子Agent可能无法正常工作")
        
        # 记录当前 state 中的关键参数（用于调试）
        logger.info(f"[参数预处理] 当前 session.state 关键参数: "
                   f"user_uid={state.get('user_uid')}, "
                   f"project_id={state.get('project_id')}, "
                   f"mix_project_id={state.get('mix_project_id')}, "
                   f"shooting_id={state.get('shooting_id')}")
        
    except Exception as e:
        logger.error(f"[参数预处理] 处理参数时发生错误: {str(e)}", exc_info=True)
    
    # 返回 None 表示继续正常的模型调用流程
    return None


# ============================================================================
# 模型响应后回调函数 (after_model_callback)
# ============================================================================

async def update_todo_after_model(
    callback_context: CallbackContext,
    llm_response: LlmResponse
) -> Optional[LlmResponse]:
    """
    在模型响应后更新Todo List状态
    
    注意：主要的Todo List处理逻辑在 TodoPlanner.process_planning_response 中
    这里作为补充，处理一些边缘情况
    """
    try:
        state = callback_context.state
        
        # 检查是否有todo list
        todo_list = TodoListManager.get_todo_list(state)
        if not todo_list:
            return None
        
        # 检查是否有transfer_to_agent
        if llm_response.content and llm_response.content.parts:
            for part in llm_response.content.parts:
                # 检查function_call（transfer_to_agent）
                if hasattr(part, 'function_call') and part.function_call:
                    func_call = part.function_call
                    if func_call.name == 'transfer_to_agent':
                        # 获取目标agent
                        args = func_call.args or {}
                        target_agent = args.get('agent_name', '')
                        if target_agent:
                            # 记录Agent转发（用于循环检测）
                            AgentTransferTracker.record_transfer(
                                state, 
                                from_agent="mix_project_agent_v3",
                                to_agent=target_agent,
                                reason="LLM decided transfer"
                            )
                            # 更新TodoList
                            TodoListManager.update_by_agent_transfer(state, target_agent)
                            logger.info(f"[TodoList] 检测到Agent转移: {target_agent}")
        
        # 检查是否是最终响应（没有function_call，有文本内容）
        is_final = True
        if llm_response.content and llm_response.content.parts:
            for part in llm_response.content.parts:
                if hasattr(part, 'function_call') and part.function_call:
                    is_final = False
                    break
        
        if is_final:
            # 最终响应，标记所有任务完成
            TodoListManager.complete_all(state)
            progress = get_todo_progress(state)
            logger.info(f"[TodoList] 任务完成，进度: {progress}")
        
    except Exception as e:
        logger.error(f"[TodoList] 更新进度时发生错误: {str(e)}", exc_info=True)
    
    return None


# ============================================================================
# Agent 实例化
# ============================================================================

# 创建 TodoPlanner 实例（带thinking功能）
todo_planner = TodoPlanner(
    thinking_config=types.ThinkingConfig(include_thoughts=True)
)

mix_project_agent_v3 = LlmAgent(
    name="mix_project_agent_v3",
    model=MODEL_NAME,
    description="混剪工程智能任务编排中心，负责将用户请求路由到7个专业子Agent",
    instruction=MIX_PROJECT_AGENT_V3_INSTRUCTION,
    before_model_callback=prepare_params_for_sub_agents,  # 参数预处理
    after_model_callback=update_todo_after_model,         # Todo进度更新（补充处理）
    sub_agents=[
        mixproject_info_manager,           # 工程信息管理
        mixproject_global_config_manager,  # 全局配置管理（背景/滤镜/BGM）
        mixproject_global_media_manager,   # 全局媒体管理（贴纸/音频/字幕）
        mixproject_shot_config_manager,    # 分镜配置管理
        mixproject_shot_video_manager,     # 分镜视频管理
        mixproject_shot_media_manager,     # 分镜媒体管理（音频/贴纸/音效/字幕）
        mixproject_video_export_manager,   # 视频导出管理
    ],
    input_schema=MixProjectInput,
    disallow_transfer_to_parent=True,
    planner=todo_planner,  # 使用自定义的 TodoPlanner
    output_key="mix_project_agent_v3_result", 
    generate_content_config=types.GenerateContentConfig(
        safety_settings=[
            # 过滤危险内容
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
            ),
            # 过滤仇恨言论
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
            ),
            # 过滤骚扰内容
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
            ),
            # 过滤色情内容
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
            ),
        ],
    )
)
