"""
Mix Project Agent Team V3 - 重构后的7个子Agent团队
基于 sub_agent_refactor_plan.md 文档，将原有12个子Agent合并为7个

架构变更:
- mixproject_info_manager          # 保持不变 (3工具)
- mixproject_global_config_manager # 保持不变 (8工具)
- mixproject_global_media_manager  # 新合并 (10工具) = sticker + audio + caption
- mixproject_shot_config_manager   # 保持不变 (4工具)
- mixproject_shot_video_manager    # 重命名 (3工具) = shot_clip
- mixproject_shot_media_manager    # 新合并 (12工具) = audio + sticker + sound_effect + caption
- mixproject_video_export_manager  # 保持不变 (4工具)
"""
import logging
from typing import Optional

logger = logging.getLogger("avp_agent_service")
logger.info("Mix Project Agent Team V3 module loaded...")

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.planners import BuiltInPlanner
from google.genai import types
from src.agents.input import MODEL_NAME, MixProjectInput
from src.agents.loop_prevention import AgentTransferTracker, generate_fallback_response
from src.agents.intent_safety import validate_tool_call_safety, check_sub_agent_output
# 注意：check_and_handle_loop 不再在子Agent中使用
# 循环检测统一由父Agent (mix_project_agent_v3) 负责


# ============================================================================
# 子Agent通用循环检测回调工厂
# ============================================================================

def create_sub_agent_before_callback(agent_name: str):
    """
    创建子Agent的before_model_callback函数
    
    重要改进（2026-04-14）：
    - 子Agent不再做独立的循环检测
    - 循环检测由父Agent (mix_project_agent_v3) 统一负责
    - 这样避免了子Agent在新请求时误触发防循环
    
    Args:
        agent_name: Agent名称
        
    Returns:
        async callback function
    """
    async def sub_agent_before_callback(
        callback_context: CallbackContext,
        llm_request: LlmRequest
    ) -> Optional[LlmResponse]:
        """
        子Agent模型调用前回调
        
        注意：子Agent不做循环检测，只记录被调用
        循环检测由父Agent统一处理，避免误触发
        """
        # 子Agent不做循环检测
        # 理由：
        # 1. 子Agent不知道是否是新的用户请求
        # 2. 防循环状态只在请求入口(run.py)被重置
        # 3. 如果子Agent独立检测，可能在正常工作流中误触发
        logger.debug(f"[{agent_name}] before_callback called")
        return None
    
    return sub_agent_before_callback


def create_sub_agent_after_callback(agent_name: str):
    """
    创建子Agent的after_model_callback函数
    
    功能：
    1. 记录Agent转发
    2. 【重要】拦截危险操作（如删除），验证是否与用户意图匹配
    
    Args:
        agent_name: Agent名称
        
    Returns:
        async callback function
    """
    async def sub_agent_after_callback(
        callback_context: CallbackContext,
        llm_response: LlmResponse
    ) -> Optional[LlmResponse]:
        """子Agent模型响应后回调"""
        try:
            state = callback_context.state
            is_returning_to_parent = False  # 标记是否在返回父Agent
            has_valid_output = False  # 标记是否有有效输出（文本或工具调用）
            
            if llm_response.content and llm_response.content.parts:
                for part in llm_response.content.parts:
                    # 检查是否有文本输出
                    if hasattr(part, 'text') and part.text and part.text.strip():
                        has_valid_output = True
                    
                    if hasattr(part, 'function_call') and part.function_call:
                        func_call = part.function_call
                        tool_name = func_call.name
                        args = func_call.args or {}
                        
                        # 非transfer_to_agent的工具调用视为有效输出
                        if tool_name != 'transfer_to_agent':
                            has_valid_output = True
                        
                        # ==================== 危险操作安全检查 ====================
                        # 在工具调用前验证是否与用户意图匹配
                        # 如果用户说"打开咖啡"但 LLM 要执行删除 → 拦截！
                        safety_response = validate_tool_call_safety(tool_name, args, state)
                        if safety_response:
                            logger.warning(f"[{agent_name}] 🚨 危险操作被拦截: {tool_name}")
                            return safety_response
                        
                        # ==================== Agent转发记录 ====================
                        if tool_name == 'transfer_to_agent':
                            target_agent = args.get('agent_name', '')
                            if target_agent:
                                # 只记录转发到其他子Agent的情况
                                # 返回父Agent（mix_project_agent_v3）是正常行为，不记录
                                if target_agent != "mix_project_agent_v3":
                                    AgentTransferTracker.record_transfer(
                                        state,
                                        from_agent=agent_name,
                                        to_agent=target_agent,
                                        reason="sub_agent transfer to sibling"
                                    )
                                    logger.info(f"[{agent_name}] 记录转发到: {target_agent}")
                                else:
                                    is_returning_to_parent = True
                                    logger.info(f"[{agent_name}] 返回父Agent")
            
            # ==================== 无输出返回检测（2026-04-17新增）====================
            # 如果子Agent返回父Agent但没有有效输出，记录并检测循环
            if is_returning_to_parent and not has_valid_output:
                logger.warning(f"[{agent_name}] ⚠️ 检测到无输出返回父Agent！")
                
                # 记录无输出返回
                AgentTransferTracker.record_no_output_return(state, agent_name)
                
                # 检测是否形成无输出循环
                no_output_loop_info = AgentTransferTracker.check_no_output_loop(state, agent_name)
                if no_output_loop_info:
                    logger.error(f"[{agent_name}] 🚨 检测到无输出循环！强制返回兜底响应")
                    # 【重要更新 2026-04-17】传入 session_id，触发中断防止重复输出
                    session_id = callback_context.session.id if callback_context.session else None
                    return generate_fallback_response(no_output_loop_info, session_id)
            
            # ==================== 子Agent输出检查 ====================
            # 检查子Agent是否在调用工具后输出了结果
            # 如果没有输出就要返回父Agent，强制要求输出
            # 这是为了解决"调用工具成功但不输出结果就返回"导致的循环问题
            output_check_response = check_sub_agent_output(llm_response, state, agent_name)
            if output_check_response:
                logger.warning(f"[{agent_name}] ⚠️ 子Agent准备返回但没有输出结果，强制要求输出")
                return output_check_response
                                
        except Exception as e:
            logger.error(f"[{agent_name}] after_callback错误: {e}", exc_info=True)
        
        return None
    
    return sub_agent_after_callback

# ==================== Prompt 导入 ====================
from src.agents.prompts_v3.mixproject_info_manager import MIX_PROJECT_INFO_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_global_config_manager import MIX_PROJECT_GLOBAL_CONFIG_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_global_media_manager import MIX_PROJECT_GLOBAL_MEDIA_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_shot_config_manager import MIX_PROJECT_SHOT_CONFIG_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_shot_video_manager import MIX_PROJECT_SHOT_VIDEO_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_shot_media_manager import MIX_PROJECT_SHOT_MEDIA_MANAGER_V3_INSTRUCTION
from src.agents.prompts_v3.mixproject_video_export_manager import MIX_PROJECT_VIDEO_EXPORT_MANAGER_V3_INSTRUCTION

# ==================== 工具导入 ====================
# 工程信息管理工具
from src.tools.mix_project_tool import query_mixproject_list, query_mixproject_info, update_mixproject_info

# 全局配置管理工具 (背景/滤镜/BGM)
from src.tools.mix_project_tool import query_global_fill_background, update_global_fill_background
from src.tools.mix_project_tool import query_global_filter, update_global_filter
from src.tools.mix_project_tool import query_global_bgm, upload_global_bgm, update_global_bgm, delete_global_bgm

# 全局媒体管理工具 (贴纸/音频/字幕) - 合并后
from src.tools.mix_project_tool import query_global_sticker, upload_global_sticker, update_global_sticker, delete_global_sticker
from src.tools.mix_project_tool import query_global_audio_config, update_global_audio_config, parse_global_audio, delete_global_audio
from src.tools.mix_project_tool import update_global_captions, query_global_captions

# 分镜配置管理工具
from src.tools.shooting_tool import query_shooting_list, delete_shooting, add_shooting, update_shooting_structure

# 分镜视频管理工具 (重命名自shot_clip)
from src.tools.shooting_tool import get_shot_video_info, update_shot_video_config, delete_shot_video_material
from src.tools.shooting_tool import upload_shot_video_material, parse_shot_video_video_clip

# 分镜媒体管理工具 (音频/贴纸/音效/字幕) - 合并后
from src.tools.shooting_tool import get_shot_audio_config, update_shot_audio_config
from src.tools.shooting_tool import query_shot_sticker, upload_shot_sticker, edit_shot_sticker, delete_shot_sticker
from src.tools.shooting_tool import get_shot_sound_effects, update_shot_sound_effects, delete_shot_sound_effect, upload_shot_sound_effect
from src.tools.shooting_tool import get_shot_caption_info, update_shot_captions

# 视频导出管理工具
from src.tools.mix_artwork_tool import export_to_final_video, export_to_capcut, preview_mix_artwork, get_candidate_list


# ==================== 1. mixproject_info_manager (保持不变, 3工具) ====================
mixproject_info_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_info_manager",
    description="负责管理视频混剪工程的基本信息，包括查询工程列表、查询工程详情、更新工程名称/分辨率/画幅比例等配置。",
    instruction= MIX_PROJECT_INFO_MANAGER_V3_INSTRUCTION,
    tools=[
        query_mixproject_list,
        query_mixproject_info,
        update_mixproject_info,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_info_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_info_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_info_manager_result",
)


# ==================== 2. mixproject_global_config_manager (保持不变, 8工具) ====================
mixproject_global_config_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_global_config_manager",
    description="负责管理视频工程的全局配置，包括背景填充、滤镜效果和背景音乐(BGM)的查询和修改。",
    instruction=MIX_PROJECT_GLOBAL_CONFIG_MANAGER_V3_INSTRUCTION,
    tools=[
        query_global_fill_background,
        update_global_fill_background,
        query_global_filter,
        update_global_filter,
        query_global_bgm,
        upload_global_bgm,
        update_global_bgm,
        delete_global_bgm,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_global_config_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_global_config_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_global_config_manager_result",
)


# ==================== 3. mixproject_global_media_manager (新合并, 10工具) ====================
mixproject_global_media_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_global_media_manager",
    description="负责管理视频工程的全局媒体资源，包括全局贴纸、全局主音频（TTS/本地音频）、全局字幕的查询、添加、修改和删除操作。",
    instruction=MIX_PROJECT_GLOBAL_MEDIA_MANAGER_V3_INSTRUCTION,
    tools=[
        # 贴纸
        query_global_sticker, upload_global_sticker, update_global_sticker, delete_global_sticker,
        # 音频
        query_global_audio_config, update_global_audio_config, parse_global_audio, delete_global_audio,
        # 字幕
        query_global_captions, update_global_captions,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_global_media_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_global_media_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_global_media_manager_result",
)


# ==================== 4. mixproject_shot_config_manager (保持不变, 4工具) ====================
mixproject_shot_config_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_shot_config_manager",
    description="负责管理分镜的基本信息和结构，包括查询分镜列表、添加分镜、删除分镜、调整分镜顺序。",
    instruction=MIX_PROJECT_SHOT_CONFIG_MANAGER_V3_INSTRUCTION,
    tools=[
        query_shooting_list, add_shooting, delete_shooting, update_shooting_structure
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_shot_config_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_shot_config_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_shot_config_manager_result",
)


# ==================== 5. mixproject_shot_video_manager (重命名, 5工具) ====================
mixproject_shot_video_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_shot_video_manager",
    description="负责管理分镜中的视频素材，包括查询视频信息、解析视频片段、上传视频素材、更新视频配置、删除视频素材。",
    instruction=MIX_PROJECT_SHOT_VIDEO_MANAGER_V3_INSTRUCTION,
    tools=[
        get_shot_video_info,
        parse_shot_video_video_clip,
        upload_shot_video_material,
        update_shot_video_config,
        delete_shot_video_material,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_shot_video_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_shot_video_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_shot_video_manager_result",
)


# ==================== 6. mixproject_shot_media_manager (新合并, 12工具) ====================
mixproject_shot_media_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_shot_media_manager",
    description="负责管理单个分镜的媒体资源，包括分镜音频（TTS/配音）、分镜贴纸、分镜音效、分镜字幕的查询、添加、修改和删除操作。",
    instruction=MIX_PROJECT_SHOT_MEDIA_MANAGER_V3_INSTRUCTION,
    tools=[
        # 音频
        get_shot_audio_config, update_shot_audio_config,
        # 贴纸
        query_shot_sticker, upload_shot_sticker, edit_shot_sticker, delete_shot_sticker,
        # 音效
        get_shot_sound_effects, update_shot_sound_effects, upload_shot_sound_effect, delete_shot_sound_effect,
        # 字幕
        get_shot_caption_info, update_shot_captions,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_shot_media_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_shot_media_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_shot_media_manager_result",
)


# ==================== 7. mixproject_video_export_manager (保持不变, 4工具) ====================
mixproject_video_export_manager = LlmAgent(
    model=MODEL_NAME,
    name="mixproject_video_export_manager",
    description="负责将视频工程导出为不同格式，包括导出剪映草稿、预览混剪作品、获取候选列表、导出最终视频。",
    instruction=MIX_PROJECT_VIDEO_EXPORT_MANAGER_V3_INSTRUCTION,
    tools=[
        export_to_capcut,
        preview_mix_artwork,
        get_candidate_list,
        export_to_final_video,
    ],
    input_schema=MixProjectInput,
    before_model_callback=create_sub_agent_before_callback("mixproject_video_export_manager"),
    after_model_callback=create_sub_agent_after_callback("mixproject_video_export_manager"),
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="mixproject_video_export_manager_result",
)
