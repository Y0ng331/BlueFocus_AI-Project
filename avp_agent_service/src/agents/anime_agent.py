import json
from token import OP # Needed for pretty printing dicts
import requests
import asyncio 
import os
import logging
import logging.config
from typing import Optional

# 配置日志系统
logger = logging.getLogger("avp_agent_service")
logger.info("Anime Agent module loaded...")
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, Field
from google.adk.planners import BuiltInPlanner
from google.adk.tools import AgentTool

from src.tools.anime_tool import sync_to_xinying_copy, sync_copy_to_external_source, blueneo_anime_description_workflow, query_binded_external_data
from src.tools.anime_tool import blueneo_anime_prompt_workflow, blueneo_anime_assets_workflow, blueneo_batch_import_generation, blueneo_batch_query_generation, blueneo_batch_mix_project
from src.tools.memory import memorize, memorize_list
from src.agents.input import MODEL_NAME, AnimeInput

# 从 prompts_anime 目录导入所有 agent 的 instruction
from src.agents.prompts_anime.blueneo_main_agent import BLUENEO_MAIN_AGENT_INSTRUCTION
from src.agents.prompts_anime.blueneo_description_agent import BLUENEO_DESCRIPTION_AGENT_INSTRUCTION
from src.agents.prompts_anime.blueneo_prompt_agent import BLUENEO_PROMPT_AGENT_INSTRUCTION
from src.agents.prompts_anime.blueneo_tags_agent import BLUENEO_TAGS_AGENT_INSTRUCTION
from src.agents.prompts_anime.blueneo_import_agent import BLUENEO_IMPORT_AGENT_INSTRUCTION

blueneo_description_agent = LlmAgent(
    name="blueneo_description_agent",
    model=MODEL_NAME,
    description=(
        "漫剧文字分镜生成专家。负责将镜头制作表同步至系统，"
        "调用大模型将剧本拆分为分镜脚本，并将结果回写至外部数据表。"
    ),
    instruction=BLUENEO_DESCRIPTION_AGENT_INSTRUCTION,
    tools=[
        sync_to_xinying_copy,
        blueneo_anime_description_workflow,
        sync_copy_to_external_source,
        memorize
    ],
    input_schema=AnimeInput,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="blueneo_description_agent_key"
)

blueneo_prompt_agent = LlmAgent(
    name="blueneo_prompt_agent",
    model=MODEL_NAME,
    description=(
        "漫剧提示词生成与优化专家。负责根据镜头制作表中的分镜描述，"
        "结合（可选的）提示词优化表规则，生成标准的视频提示词。"
    ),
    instruction=BLUENEO_PROMPT_AGENT_INSTRUCTION,
    tools=[
        sync_to_xinying_copy,
        blueneo_anime_prompt_workflow,
        sync_copy_to_external_source
    ],
    input_schema=AnimeInput,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="blueneo_prompt_agent_key"
)

blueneo_tags_agent = LlmAgent(
    name="blueneo_tags_agent",
    model=MODEL_NAME,
    description=(
        "漫剧资产标签优化专家。负责识别分镜中的视觉元素，"
        "并将其与角色、道具、环境资产库进行自动匹配，补全模型信息与标签。"
    ),
    instruction=BLUENEO_TAGS_AGENT_INSTRUCTION,
    tools=[
        sync_to_xinying_copy,
        blueneo_anime_assets_workflow,
        sync_copy_to_external_source,
    ],
    input_schema=AnimeInput,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="blueneo_tags_agent_key"
)

blueneo_import_agent = LlmAgent(
    name="blueneo_import_agent",
    model=MODEL_NAME,
    description=(
        "漫剧导入与后期专家。负责将漫剧数据同步至心影，"
        "派生AIGC生成任务，查询任务进度，并将完成的资产导入剪辑工程。"
    ),
    instruction=BLUENEO_IMPORT_AGENT_INSTRUCTION,
    tools=[
        sync_to_xinying_copy,
        blueneo_batch_import_generation,
        blueneo_batch_query_generation,
        blueneo_batch_mix_project,
        memorize,
    ],
    input_schema=AnimeInput,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="blueneo_import_agent_key"
)

blueneo_main_agent = LlmAgent(
    name="blueneo_main_agent",
    model=MODEL_NAME,
    description=(
        "漫剧创作流程的主控中枢（Main Orchestrator）。"
        "主要负责查询外部数据绑定状态，解析用户意图，并将任务路由至"
        "文字分镜(description)、提示词(prompt)、资产(tags)或导入导出(import)子智能体。"
    ),
    instruction=BLUENEO_MAIN_AGENT_INSTRUCTION,
    tools=[
        query_binded_external_data,
        memorize,
        memorize_list
    ],
    sub_agents=[
        blueneo_description_agent,
        blueneo_prompt_agent,
        blueneo_tags_agent,
        blueneo_import_agent
    ],
    input_schema=AnimeInput,
    disallow_transfer_to_parent=True,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="blueneo_main_agent_key"
)
