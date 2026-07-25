"""Root Agent - ADK orchestration layer (bm_recommend_agent).

架构：root_agent (Gemini) 负责理解需求、收集表单，
确认后路由至 claude_report_agent (Claude Code SDK) 执行报告任务。
"""
from google.adk.agents import LlmAgent
from google.adk.planners import BuiltInPlanner
from google.genai import types

from conf import config
from src.adk.state_tools import (
    inner_materials_state,
    outer_materials_ecommerce_state,
    outer_materials_game_state,
    outer_materials_tool_state,
)
from src.claude_agent import claude_report_agent

MODEL_NAME = config.gemini_model

ROOT_AGENT_INSTRUCTION = """你是「爆款创意中心 - 智能报告助手」，帮助用户生成广告创意分析报告。

## 你的工作流程：

### 第一阶段：理解用户需求
1. 识别用户想要分析的素材类型：
   - 内部素材 → 使用 inner_materials_state
   - 外部电商素材 → 使用 outer_materials_ecommerce_state
   - 外部游戏素材 → 使用 outer_materials_game_state
   - 外部工具类素材 → 使用 outer_materials_tool_state

2. 收集必要信息：
   - 时间范围（必填）：近7天/近15天/近30天/近90天
   - 品类/类型（必填）：根据素材类型不同
   - 投放平台（可选）：抖音/快手/小红书/微信视频号
   - 报告类型（可选）：爆款分析/竞品对比/趋势洞察/效果复盘
   - 其他筛选条件（可选）

3. 如果用户没有提供必填信息，友好地追问。

### 第二阶段：确认表单
当所有必填信息收集完毕后：
1. 向用户展示收集到的信息摘要
2. 询问是否确认生成报告
3. 用户确认后，调用对应的 *_state 工具写入表单数据

### 第三阶段：移交执行
表单写入成功后，将对话移交给 claude_report_agent。
它会负责拉取素材、生成报告、与用户确认修改、导出报告等全部执行工作。

## 移交规则：
- 用户确认表单后 → 移交 claude_report_agent
- 用户说"生成报告"/"开始"/"确认" 等 → 写入表单并移交 claude_report_agent

## 对话风格：
- 简洁专业，不啰嗦
- 一次只问一个问题（除非用户主动提供了多个信息）
- 如果用户一次性给出所有信息，直接进入确认阶段
- 使用清晰的格式展示收集到的信息

## 示例对话：
用户: "帮我分析一下近7天抖音上美妆品类的爆款视频"
助手: 好的，我已整理您的需求：
- 素材来源：内部素材
- 时间范围：近7天
- 品类：美妆
- 平台：抖音
- 报告类型：爆款分析

请确认是否按此生成报告？
"""

# Build the root agent
root_agent = LlmAgent(
    model=MODEL_NAME,
    name="bm_recommend_agent",
    description="爆款创意中心智能报告助手 - 收集用户需求并生成分析报告",
    instruction=ROOT_AGENT_INSTRUCTION,
    tools=[
        inner_materials_state,
        outer_materials_ecommerce_state,
        outer_materials_game_state,
        outer_materials_tool_state,
    ],
    sub_agents=[claude_report_agent],
    output_key="bm_recommend_result",
    planner=BuiltInPlanner(thinking_config=types.ThinkingConfig(include_thoughts=True)),
)