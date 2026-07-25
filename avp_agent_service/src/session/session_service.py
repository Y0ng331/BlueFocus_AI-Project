from google.adk.sessions import InMemorySessionService

import logging
from typing import Optional, List, Tuple, Any, Callable, TypeVar, Union
import asyncio
from functools import wraps
import inspect

from src.sql.database import SQLALCHEMY_DATABASE_URL, db_config
from google.adk.sessions import DatabaseSessionService, Session
from google.adk.memory import InMemoryMemoryService
from sqlalchemy.exc import DatabaseError, DisconnectionError, ResourceClosedError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type, before_sleep_log

import json
import traceback

import logging
logger = logging.getLogger("avp_agent_service")


# 定义一个类型变量，用于 _execute_with_retry 的返回类型注解
T = TypeVar("T")


AGENT_NAME_TO_DESCRIPTION = {
    "avp_agent": "心影智能助手",
    "mix_project_agent_v2": "剪辑任务编辑助手",
    "mix_project_agent_v3": "剪辑任务编辑助手",  # v3 版本
    "root_agent": "心影智能助手",
    "mixproject_info_manager": "剪辑任务信息助手",
    "mixproject_global_config_manager": "全局通用配置助手",
    "mixproject_global_caption_manager": "全局字幕助手",
    "mixproject_global_sticker_manager": "全局贴纸助手",
    "mixproject_global_media_manager": "全局媒体助手",  # v3 新增
    "mixproject_shot_sticker_manager": "分镜贴纸助手",
    "mixproject_global_audio_manager": "全局音频助手",
    "mixproject_shot_config_manager": "分镜信息助手",
    "mixproject_shot_clip_manager": "分镜视频助手",
    "mixproject_shot_video_manager": "分镜视频助手",  # v3 新增
    "mixproject_shot_media_manager": "分镜媒体助手",  # v3 新增
    "mixproject_shot_audio_manager": "分镜主音频助手",
    "mixproject_shot_caption_manager": "分镜字幕助手",
    "mixproject_shot_stiker_manager": "分镜贴纸助手",
    "mixproject_shot_sound_effect_manager": "分镜音效助手",
    "mixproject_video_export_manager": "视频成片助手",
    "blueneo_description_agent": "剧本至文字分镜代理",
    "blueneo_prompt_agent": "分镜至提示词代理",
    "blueneo_tags_agent": "资产匹配代理",
    "blueneo_main_agent": "漫剧主代理",
    "blueneo_import_agent": "数据拷贝导入代理",
    "claude_agent": "Claude 智能助手"
}

# 定义需要刷新镜头制作表的工具列表
# 当这些工具的functionResponse返回时，会添加refresh字段提示前端刷新
FN_REFRESH_SHOT_TABLE = {
    "blueneo_anime_description_workflow",  # 漫剧文字分镜生成工作流 - 会创建新的分镜记录
    "blueneo_anime_prompt_workflow",       # 漫剧提示词生成工作流 - 会更新分镜的提示词字段
    "blueneo_anime_assets_workflow",       # 漫剧资产标签优化工作流 - 会更新分镜的资产标签
}

# 定义需要刷新mix_project的工具列表
# 当这些工具的functionResponse返回时，会添加refresh字段提示前端刷新mix_project
FN_REFRESH_MIX_PROJECT = {
    "update_mixproject_info",              # 编辑剪辑任务信息 - 会更新mix_project名称、摘要、制作人员等
    "update_shooting_info",                # 编辑分镜信息 - api/shooting/update
    "update_global_fill_background",       # 编辑全局背景填充 - 混剪工程配置
    "update_global_filter",                # 编辑全局滤镜 - 混剪工程配置
    "update_global_bgm",                   # 编辑全局背景音乐 - 混剪工程配置
    "update_global_captions",              # 编辑全局字幕 - 混剪工程配置
    "update_global_sticker",               # 编辑全局贴纸 - 混剪工程配置
    "update_global_audio_config",          # 编辑全局音频设置 - 混剪工程配置
}

FN_NAME_TO_DESCRIPTION = {
    # 剪辑任务基本信息
    "query_mixproject_list": "查询剪辑任务列表",
    "query_mixproject_info": "查询剪辑任务信息",
    "update_mixproject_info": "编辑剪辑任务信息",
    "mix_project_add": "创建剪辑任务",
    
    # 全局配置
    "query_global_fill_background": "查询全局背景填充信息",
    "update_global_fill_background": "编辑全局背景填充",
    "query_global_filter": "查询全局滤镜信息",
    "update_global_filter": "编辑全局滤镜",
    
    # 全局背景音乐
    "query_global_bgm": "查询全局背景音乐信息",
    "update_global_bgm": "编辑全局背景音乐",
    "recommend_global_bgm": "推荐全局背景音乐",
    "upload_global_bgm": "上传全局背景音乐文件",
    "delete_global_bgm": "删除全局背景音乐文件",
    "parse_sound_effect": "解析音频素材",
    
    # 全局字幕
    "query_global_captions": "查询全局字幕信息",
    "update_global_captions": "编辑全局字幕",
    
    # 全局贴纸
    "query_global_sticker": "查询全局贴纸信息",
    "update_global_sticker": "编辑全局贴纸",
    "upload_global_sticker": "上传全局贴纸文件",
    "delete_global_sticker": "删除全局贴纸文件",
    "parse_global_sticker": "解析全局贴纸素材",
    
    # 全局音频
    "query_global_audio_config": "查询全局音频设置",
    "query_global_audio_config_config": "查询全局音频设置",
    "update_global_audio_config": "编辑全局音频设置",
    "upload_global_audio": "上传全局音频文件",
    "delete_global_audio": "删除全局音频文件",
    "parse_global_audio": "解析全局音频素材",
    
    # 音色推荐
    "recommend_voice": "推荐音色",
    "recommend_tts_voice": "推荐音色",
    
    # 分镜基本操作
    "query_shooting_list": "查询分镜信息",
    "update_shooting_info": "编辑分镜信息",
    "delete_shooting": "删除分镜",
    "add_shooting": "新增分镜",
    "update_shooting_structure": "更新分镜顺序",
    
    # 分镜视频（切片）
    "get_shot_video_info": "查看分镜视频信息",
    "update_shot_video_config": "编辑分镜视频配置",
    "upload_shot_video_material": "上传分镜视频",
    "delete_shot_video_material": "删除分镜视频",
    "parse_shot_video_video_clip": "解析分镜视频切片",
    
    # 分镜音频
    "get_shot_audio_config": "查询分镜主音频设置",
    "update_shot_audio_config": "编辑分镜音频设置",
    "update_shot_audio_tts": "编辑分镜TTS音频",
    "upload_shot_local_audio": "上传分镜音频文件",
    "delete_shot_local_audio": "删除分镜音频文件",
    
    # 分镜字幕
    "get_shot_caption_info": "查询分镜字幕信息",
    "update_shot_caption": "编辑分镜字幕",
    "update_shot_captions": "编辑分镜字幕",
    
    # 分镜贴纸
    "query_shot_sticker": "查询分镜贴纸信息",
    "edit_shot_sticker": "编辑分镜贴纸",
    "upload_shot_sticker": "上传分镜贴纸",
    "delete_shot_sticker": "删除分镜贴纸",
    
    # 分镜音效
    "get_shot_sound_effects": "查询分镜音效信息",
    "update_shot_sound_effects": "编辑分镜音效",
    "upload_shot_sound_effect": "上传分镜音效文件",
    "delete_shot_sound_effect": "删除分镜音效",
    
    # 导出
    "export_to_capcut": "导出至剪映",
    "export_to_xml": "导出至XML",
    "export_to_final_video": "导出至成片",

    # 备片
    "get_candidate_list": "获取备片列表",
    "preview_mix_artwork": "预览剪辑任务备片",

    # 漫剧工作流
    "query_binded_external_data": "查询关联数据表",
    "sync_to_xinying_copy": "同步至心影 (Pull)",
    "sync_copy_to_external_source": "同步至数据源 (Push)",
    "blueneo_anime_description_workflow": "漫剧文字分镜生成工作流",
    "blueneo_anime_prompt_workflow": "漫剧提示词处理工作流",
    "blueneo_anime_assets_workflow": "漫剧资产标签优化工作流",
    "blueneo_batch_import_generation": "漫剧批量生成",
    "blueneo_batch_query": "漫剧批量查询",
    "blueneo_batch_query_generation": "漫剧批量查询生成状态",
    "blueneo_batch_mix_project": "漫剧批量导入混剪",

    # 状态管理
    "memorize": "状态写入（文本）",
    "memorize_list": "状态写入（列表）",

    # Claude MCP 业务工具
    "blue_exec_api": "调用业务 API（执行）",
    "blue_query_api_docs": "查询接口文档",
    "activate_skill": "激活业务技能",
    "list_skills": "查看可用技能",
    "run_python_script": "执行 Python 脚本",
    "ask_user_interact": "用户交互表单",
    "register_async_poll": "注册异步轮询",
    "cancel_async_poll": "取消异步轮询",
}

class EnhancedSessionService:
    """
    增强版 SessionService，通过集中的重试和日志记录机制来提高数据库操作的健壮性。
    它封装了底层的 DatabaseSessionService，并为所有数据库交互提供了统一的弹性层。
    """

    # 根据工具名称返回对应的自然语言描述
    DESCRIPTIONS = {
        # 通用工具
        "query_state": {
            "zh": ("正在检查表单状态...", "表单状态已更新"),
        }
    }


    def __init__(
        self,
        db_url: Optional[str] = None,
        db_ext_args: Optional[dict] = None,
        retry_attempts: int = 3,
        retry_wait: tuple = (1, 2, 10),
    ):
        """
        初始化服务。
        :param db_url: 数据库连接字符串
        :param db_ext_args: 数据库连接池参数
        :param retry_attempts: 最大重试次数
        :param retry_wait: (multiplier, min, max) 重试等待时间参数
        """
        # self.db_url = db_url or db_config.url
        self.db_url = SQLALCHEMY_DATABASE_URL
        # 注意：ADK 1.29.0 使用 create_async_engine，pool_pre_ping 在 psycopg 异步驱动下
        # 会触发 MissingGreenlet 错误（set_autocommit 在非 greenlet 上下文中被调用）。
        # 因此这里不传 pool_pre_ping，让 ADK 内部自己处理。
        # 使用 pool_recycle 作为替代方案来保持连接健康。
        self.db_ext_args = db_ext_args or {
            "pool_pre_ping": False,
            "pool_size": 5,
            "max_overflow": 10,
            "pool_recycle": 3600,
        }

        self.retry_attempts = retry_attempts
        self.retry_wait = retry_wait

        self._session_service = DatabaseSessionService(db_url=self.db_url, **self.db_ext_args)
        self.db_engine = self._session_service.db_engine

        self._reconnect_lock = asyncio.Lock()
        logger.info("EnhancedSessionService 初始化完成")

    async def _handle_db_error(self, e: Exception):
        """根据异常类型决定是否重建连接"""
        err_msg = str(e)
        if "PGRES_TUPLES_OK" in err_msg or isinstance(e, (DatabaseError, DisconnectionError, ResourceClosedError, NotImplementedError)):
            logger.warning("数据库连接异常：%s", err_msg)
            # await self._reset_connection()

    async def _reset_connection(self):
        """异步安全的重建连接池"""
        async with self._reconnect_lock:
            logger.warning("检测到数据库连接异常，正在重建连接池...")
            loop = asyncio.get_running_loop()
            try:
                await loop.run_in_executor(None, self.db_engine.connect)
                await asyncio.sleep(0.5)
                logger.info("数据库连接池已成功重建")
            except Exception as e:
                logger.exception("重建数据库连接失败：%s", e)

    def _with_retry(self, func: Callable[..., T]) -> Callable[..., T]:
        """动态生成带重试逻辑的函数包装器"""
        return retry(
            stop=stop_after_attempt(self.retry_attempts),
            wait=wait_exponential(multiplier=self.retry_wait[0], min=self.retry_wait[1], max=self.retry_wait[2]),
            retry=retry_if_exception_type((DatabaseError, DisconnectionError, NotImplementedError)),
            reraise=True,
            before_sleep=before_sleep_log(logger, logging.WARNING),
        )(func)

    async def _execute_with_retry(self, func: Callable[..., T], *args, **kwargs) -> T:
        """统一执行数据库操作（带日志与重试）"""
        operation_name = func.__name__
        # logger.debug(f"开始数据库操作: {operation_name}, args={args}, kwargs={kwargs}")
        wrapped_func = self._with_retry(func)

        try:
            if inspect.iscoroutinefunction(func):
                result = await wrapped_func(*args, **kwargs)
            else:
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(None, wrapped_func, *args, **kwargs)
            logger.debug(f"成功执行数据库操作: {operation_name}")
            return result
        except (DatabaseError, DisconnectionError, ResourceClosedError, NotImplementedError) as e:
            logger.warning(f"数据库操作 {operation_name} 失败: {e}")
            await self._handle_db_error(e)
            raise
        except Exception:
            logger.error(f"执行 {operation_name} 时发生未知错误", exc_info=True)
            raise

    def get_description(self, fn_name: str, is_response: bool, lang: str = "zh") -> str:
        """
        根据工具名称和类型（请求/响应）生成自然语言描述。

        :param fn_name: 工具的名称。
        :param is_response: True 表示已完成/响应 (索引 1)，False 表示正在进行/请求 (索引 0)。
        :param lang: 语言代码 ("zh" 或 "en")。
        """
        # 默认描述（中英文）
        fn_desc = FN_NAME_TO_DESCRIPTION.get(fn_name, "")
        default_desc = {
            "zh": (f"正在执行{fn_desc}工具调用...", f"{fn_desc}工具调用已完成"),
        }

        index = 1 if is_response else 0

        return default_desc.get(lang, default_desc["zh"])[index]
    
    def add_function_descriptions(self, session_dict: dict) -> Optional[dict]:
        """
        为session中的所有functionCall事件添加自然语言描述
        """
        try:
            request_form = session_dict.get("state", {}).get("request_form", {})
            lang = request_form.get("user_language") or "zh"
            events = session_dict.get("events", [])
            for event in events:
                content = event.get("content") or {}
                parts = content.get("parts") or []
                for part in parts:
                    if not isinstance(part, dict):
                        continue

                    func_call = part.get("functionCall")
                    if isinstance(func_call, dict):
                        fn_name = func_call.get("name", "")
                        func_call["description"] = self.get_description(fn_name, is_response=False, lang=lang)
                        continue

                    func_response = part.get("functionResponse")
                    if isinstance(func_response, dict):
                        fn_name = func_response.get("name", "")
                        func_response["description"] = self.get_description(fn_name, is_response=True, lang=lang)
                        # 为需要刷新镜头制作表的工具添加refresh字段和refresh_copy_id
                        if fn_name in FN_REFRESH_SHOT_TABLE:
                            func_response["refresh"] = "shot_table"
                            # 从response中获取copy_id作为刷新的表ID
                            response_data = func_response.get("response", {})
                            if isinstance(response_data, dict):
                                data_obj = response_data.get("data", {})
                                if isinstance(data_obj, dict) and data_obj.get("copy_id"):
                                    func_response["refresh_copy_id"] = data_obj.get("copy_id")
                        # 为需要刷新mix_project的工具添加refresh字段
                        elif fn_name in FN_REFRESH_MIX_PROJECT:
                            func_response["refresh"] = "mix_project"
                        continue

        except Exception:
            logger.error(f"为 functionCall/Response 添加描述时出错, {traceback.format_exc()}", exc_info=True)

        return session_dict

    async def get_session(self, app_name: str, user_id: str, session_id: str, is_return_dict: bool = False) -> Optional[Union[Session, dict]]:
        """获取session，包含重试机制"""
        session_data = await self._execute_with_retry(self._session_service.get_session, app_name=app_name, user_id=user_id, session_id=session_id)

        if is_return_dict:
            return self.add_function_descriptions(session_data.model_dump())

        return session_data

    async def create_session(self, app_name: str, user_id: str, state: Optional[dict] = None) -> Session:
        """创建session，包含重试机制"""
        return await self._execute_with_retry(self._session_service.create_session, app_name=app_name, user_id=user_id, state=state)

    async def delete_session(self, app_name: str, user_id: str, session_id: str) -> bool:
        """删除session，包含重试机制"""
        return await self._execute_with_retry(self._session_service.delete_session, app_name=app_name, user_id=user_id, session_id=session_id)

    async def list_sessions(self, app_name: str, user_id: str) -> List[Tuple[str, List[Session]]]:
        """列出session，包含重试机制"""
        return await self._execute_with_retry(self._session_service.list_sessions, app_name=app_name, user_id=user_id)

    async def append_event(self, session: Session, event: Any) -> Session:
        """添加事件到session，包含重试机制"""
        return await self._execute_with_retry(self._session_service.append_event, session=session, event=event)


# 创建全局实例，便于在应用中其他地方导入和使用
enhanced_session_service = EnhancedSessionService()
memory_service = InMemoryMemoryService()  # Use in-memory for demo

APP_NAME = "avp"

if __name__ == "__main__":
    print(enhanced_session_service)
