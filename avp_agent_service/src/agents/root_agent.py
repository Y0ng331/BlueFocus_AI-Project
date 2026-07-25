"""
Root Agent Definition for AVP Agent Service

sub_agents 在此直接声明，ADK 自动将各代理的 description 注入路由上下文。
instruction 只保留 ADK 无法自动处理的优先级覆盖规则。
"""
import logging
from typing import Optional, Dict, Any

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.planners import BuiltInPlanner
from google.genai import types
from pydantic import BaseModel, Field

from src.agents.mix_project_agent_v3 import mix_project_agent_v3
from src.agents.anime_agent import blueneo_main_agent
from src.agents.claude_agent.claude_agent import claude_agent
from src.agents.claude_agent.skill_creator_agent import claude_skill_creator_agent
from src.agents.input import MODEL_NAME, RootAgentInput, ROOT_AGENT_NAME


logger = logging.getLogger("avp_agent_service")
logger.info("Root Agent module loaded...")


class RootAgentOutput(BaseModel):
    response: str = Field(description="agent的响应")
    status: str = Field(description="响应状态")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="额外元数据")


ROOT_INSTRUCTION = """你是 root_agent（AVP智能助手），是整个系统的总调度中枢。

## 优先级覆盖规则（高于语义路由）

0. **用户指定优先**：如果用户消息中明确指定了目标 agent（如"用 claude 帮我…"、"交给混剪工程…"），直接路由至目标 agent，忽略其他规则。
1. **magic_vars 优先**：如果 magic_vars 中 `mix_project_id` 或 `shooting_id` 有**非空值**（非 null），强制路由至 mix_project_agent_v3。
2. **文件接管**：检测到上传 .txt 文件（或上下文含 `txt_id`）且用户未指定业务时，强制路由至 blueneo_main_agent。

## 短对话处理

问候、询问能力、感谢等短对话直接回复，不调用子代理。介绍能力时同时提及所有已注册业务方向。

## 兜底

请求与任何子代理业务无关时，明确告知能力边界。

## Skill 创建

当用户明确要求**创建、设计、搭建新的 skill / 技能包**时，路由至 claude_skill_creator_agent。

## 输出规范

- 子代理执行结果直接返回，不添加多余总结。
- 执行失败时用通俗语言解释原因并给出下一步建议。
- 禁止只思考不输出，每次交互必须有文本回复。

## 重要
- 面向的是简体中文用户，思考信息和输出均需使用中文。
"""


def _root_instruction_provider(ctx: ReadonlyContext) -> str:
    """动态 instruction：在静态规则后追加当前用户可用的技能列表。

    用户私有技能（source=user）需要 user_uid，仅在请求时可知，
    因此通过 InstructionProvider 每次请求动态读取。
    """
    try:
        from src.tools.blue_api_mcp_impl import list_available_skills
        user_uid = ctx.state.get("user_uid")
        skills = list_available_skills(user_uid=user_uid)
        if skills:
            lines = [f"  - {s['name']}（{s['source']}）: {s['description']}" for s in skills]
            skill_section = "\n## 当前用户可用技能\n\n" + "\n".join(lines)
            return ROOT_INSTRUCTION + skill_section
    except Exception:
        pass
    return ROOT_INSTRUCTION


root_agent = LlmAgent(
    model=MODEL_NAME,
    name=ROOT_AGENT_NAME,
    description="AVP智能助手根代理，负责识别用户意图并路由至对应专业子代理。",
    instruction=_root_instruction_provider,
    tools=[],
    sub_agents=[mix_project_agent_v3, blueneo_main_agent, claude_agent, claude_skill_creator_agent],
    input_schema=RootAgentInput,
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
    output_key="avp_agent_result",
)
