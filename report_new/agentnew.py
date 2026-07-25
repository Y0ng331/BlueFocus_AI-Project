import os
import sys
import io
import json
import re
import pandas as pd
from collections import defaultdict
from typing import TypedDict, List, Dict
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.prompts import PromptTemplate

# ==========================================
# 1. 配置中心 (已优化)
# 核心功能：初始化LLM模型，配置API密钥和请求地址
# ==========================================
API_KEY = os.getenv("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"

# 安全提示：提醒用户使用环境变量存储API密钥
if "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W" in API_KEY:
    print("⚠️  正在使用硬编码的 API Key。为了安全，建议您设置名为 'BMC_API_KEY' 的环境变量。")

try:
    # 优化：复杂任务（规划/总结）使用能力更强的模型
    llm = ChatOpenAI(
        model="gemini-2.5-pro",
        temperature=0.1,
        api_key=API_KEY,
        base_url=BASE_URL
    )
    print("✅ LLM (gemini-2.5-pro) 初始化成功")
except Exception as e:
    print(f"❌ LLM 初始化失败: {e}")
    sys.exit(1)

# ==========================================
# 2. 读取/生成数据 (保持不变)
# 核心功能：读取本地CSV数据，若文件不存在则生成模拟数据
# ==========================================
def load_or_generate_data(file_path: str) -> pd.DataFrame:
    try:
        df = pd.read_csv(file_path)
        print(f"✅ 成功读取本地文件 {file_path}")
        return df
    except FileNotFoundError:
        print(f"⚠️ 未找到 {file_path}，将生成模拟数据。")
        # 模拟广告素材数据，覆盖用户需求中的所有分析维度
        data = {
            '品牌': ['品牌A', '品牌A', '品牌B', '品牌B', '品牌C', '品牌A', '品牌B', '品牌C', '品牌A', '品牌B'],
            '面向人群': ['白领', '学生', '骑手', '白领', '学生', '白领', '白领', '学生', '学生', '骑手'],
            '素材类型': ['视频', '图片', '视频', '视频', '图片', '视频', '图片', '视频', '图片', '视频'],
            '核心方向': ['功能展示', '情感共鸣', '功能展示', '价格优惠', '情感共鸣', '价格优惠', '功能展示', '情感共鸣', '新品上市', '功能展示'],
            'CTA': ['立即购买', '了解更多', '立即购买', '立即购买', '了解更多', '立即购买', '了解更多', '立即购买', '了解更多', '立即购买'],
            'CTA位置': ['右下角', '中心', '右下角', '左上角', '中心', '右下角', '中心', '右下角', '中心', '左上角'],
            '利益点': ['买一赠一', '新品上市', '限时折扣', '全场五折', '学生专享', '第二件半价', '新品上市', '学生专享', '买一赠一', '限时折扣'],
            '品类': ['汉堡', '薯条', '炸鸡', '汉堡', '饮料', '汉堡', '薯条', '饮料', '薯条', '炸鸡'],
            '投放天数': [10, 5, 30, 22, 3, 15, 8, 2, 25, 40],
            '曝光数': [50000, 20000, 100000, 60000, 15000, 80000, 30000, 10000, 95000, 120000],
            '点击': [2500, 1200, 4000, 3000, 800, 4500, 1800, 600, 5000, 5500],
            '花费': [500, 200, 1000, 600, 150, 800, 300, 100, 950, 1200],
            '转化': [50, 20, 80, 60, 15, 90, 35, 10, 100, 110]
        }
        return pd.DataFrame(data)

def build_csv_profile(df: pd.DataFrame) -> str:
    """生成数据表画像，用于LLM了解数据结构"""
    lines = []
    lines.append(f"数据表行数: {len(df)}")
    lines.append(f"数据表列数: {len(df.columns)}")
    lines.append(f"列名: {list(df.columns)}")
    lines.append("\n各列数据类型:")
    lines.append(df.dtypes.to_string())
    lines.append("\n缺失值统计:")
    lines.append(df.isna().sum().to_string())
    lines.append("\n样本数据（前5行）:")
    lines.append(df.head(5).to_string())
    return "\n".join(lines)

def extract_json_from_string(s: str) -> List[Dict]:
    """从LLM响应中提取JSON列表，处理不同格式的输出"""
    match = re.search(r"```json\s*([\s\S]+?)\s*```", s, re.DOTALL)
    if match:
        json_str = match.group(1)
    else:
        start, end = s.find('['), s.rfind(']')
        json_str = s[start:end+1] if start != -1 and end != -1 else s
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        print(f"❌ 解析分析计划失败: {json_str}")
        return []

# ==========================================
# 3. 定义工作流状态 (保持不变)
# 核心功能：定义工作流中需要传递和维护的所有状态变量
# ==========================================
class AgentState(TypedDict):
    user_request: str          # 用户原始分析需求
    csv_info: str              # 数据表画像
    dataframe: pd.DataFrame    # 核心分析数据框
    analysis_plan: List[Dict]  # 生成的分析计划（任务列表）
    current_task_index: int    # 当前执行的任务索引
    generated_code: str        # 生成的Python分析代码
    execution_error: str       # 代码执行错误信息
    analysis_result: str       # 代码执行后的分析结果
    partial_reports: List[Dict]# 各任务的分报告
    final_report: str          # 最终整合的分析报告
    retry_count: int           # 代码生成重试次数

# ==========================================
# 4. 节点实现 (已修复错误+优化)
# 核心功能：实现工作流各节点逻辑，完成分析计划生成、代码生成与执行、报告撰写
# ==========================================
def planning_node(state: AgentState):
    """【优化】节点 1：生成分析计划，并为每个任务关联原始查询维度。"""
    print("\n>>> [节点1] 规划分析步骤...")
    # 修复核心错误：将示例输出中的单花括号转义为双花括号，避免被识别为变量
    prompt = PromptTemplate.from_template(
        """# 角色
你是一个顶级数据分析策略师。
# 任务
根据【用户原始需求】和【数据表画像】，制定一个详细的分析计划。
# 输出格式要求 (至关重要)
- 你的步骤需要覆盖用户的所有分析需求。
- 输出一个 JSON 列表。
- 每个对象代表一个独立的分析任务，必须包含三个键：
  1. "task_id": 简短的任务ID (e.g., "filter_data")。
  2. "description": 清晰、可操作的分析指令。
  3. "source_query_section": **【关键】** 这个任务是为了回答【用户原始需求】中的哪一个具体部分。请直接复制对应的原始查询文本作为此值。
# 示例输出
```json
[
  {{
    "task_id": "filter_data",
    "description": "首先，筛选出'面向人群'列不等于'骑手'的数据，并将结果储存到一个新的 DataFrame `df` 中用于后续所有分析。",
    "source_query_section": "首先请针对“面向人群”，找到所有面向人群不是“骑手”的素材，这些素材将作为主要的分析对象。"
  }},
  {{
    "task_id": "brand_summary_stats",
    "description": "按'品牌'分组，计算每个品牌的素材总量、'曝光数'总和、'投放天数'平均值和'曝光数'均值。",
    "source_query_section": "- 以数据表格的形式给出每个品牌的素材总量、每个品牌的素材impression总和(即曝光数总和)、投放天数平均数、素材impression均值(即曝光数均值)。"
  }}
]
输入信息
用户原始需求:
{user_request}

数据表画像:
{csv_info}

请立即开始制定计划，只输出包裹在 json 中的 JSON 列表。
"""
    )
    chain = prompt | llm
    response = chain.invoke({"user_request": state["user_request"], "csv_info": state["csv_info"]})
    plan = extract_json_from_string(response.content)

    if not plan:
        print("❌ 生成的分析计划为空或解析失败。")
        return {"analysis_plan": [], "execution_error": "Failed to generate a valid JSON analysis plan."}

    print("✅ 成功生成分析计划:")
    for i, task in enumerate(plan):
        print(f"  - 步骤 {i+1} ({task.get('task_id', 'N/A')} -> 关联查询: {task.get('source_query_section', 'N/A')[:30]}...): {task.get('description', 'N/A')}")
    return {"analysis_plan": plan}

def code_generation_node(state: AgentState):
    """节点 2: 生成代码 (无变化，优化注释)"""
    task_index = state["current_task_index"]
    current_task = state["analysis_plan"][task_index]
    task_description = current_task['description']
    print(f"\n>>> [节点2 - 步骤 {task_index + 1}/{len(state['analysis_plan'])}] 正在为任务 '{current_task['task_id']}' 生成代码...")
    
    # 拼接历史分析记录，让LLM了解已完成任务
    history = ""
    if state['partial_reports']:
        history += "你已经完成了以下分析:\n" + "\n".join([f"- {r['task']}" for r in state['partial_reports']]) + "\n现在，请继续下一步。\n"
    
    # 代码生成提示词，明确约束条件
    system_prompt = """你是专业的 Python 数据工程师。请根据数据表结构和当前分配的【具体分析任务】，生成纯 Python Pandas 代码。
约束:
1. 数据框变量名必须是 df。
2. 最终的分析结果必须用 print() 函数输出。
3. 只输出代码，不要包含任何 Markdown 标记 (如 ```python) 或解释性文字。
4. 我们保证 df 变量包含了上一步的正确结果。
5. 请尽可能筛选所有数据分析中可能涉及到的数据，只能多不能少。"""
    
    # 错误提示（若有），用于重试时修复代码
    error_hint = f"\n注意：你之前尝试生成的代码出错了：{state['execution_error']}\n请修复错误后重新生成。" if state.get("execution_error") else ""
    full_user_input = f"{history}\n数据表结构:\n{state['csv_info']}\n\n具体分析任务:\n{task_description}\n{error_hint}"
    
    messages = [("system", system_prompt), ("human", full_user_input)]
    response = llm.invoke(messages)
    code = response.content.strip()
    
    # 清理LLM输出中可能多余的标记（如python开头、```结尾）
    if code.startswith("python"):
        code = code[6:].strip()  # 修复原切片错误，匹配"python"长度（6个字符）
    if code.endswith("```"):
        code = code[:-3].strip()
    
    print(f"生成的代码:\n---\n{code.strip()}\n---")
    return {"generated_code": code.strip(), "execution_error": ""}

def code_execution_node(state: AgentState):
    """节点 3: 执行代码 (无变化，优化注释)"""
    task_index = state["current_task_index"]
    print(f">>> [节点3 - 步骤 {task_index + 1}] 正在执行代码...")
    
    # 重定向标准输出，捕获代码执行结果
    output_buffer = io.StringIO()
    old_stdout = sys.stdout
    sys.stdout = output_buffer
    current_df = state['dataframe'].copy()
    
    try:
        exec_globals = {"pd": pd, "df": current_df}
        exec(state["generated_code"], exec_globals)
        modified_df = exec_globals['df']
        sys.stdout = old_stdout
        captured_output = output_buffer.getvalue()
        print("✅ 执行成功")
        if not captured_output.strip():
            print("⚠️ 执行成功但无 print 输出。")
        return {
            "analysis_result": captured_output.strip() or "代码执行成功，但没有产生任何打印输出。",
            "execution_error": "",
            "dataframe": modified_df
        }
    except Exception as e:
        sys.stdout = old_stdout
        print(f"❌ 执行出错: {str(e)}")
        return {
            "execution_error": str(e),
            "analysis_result": "",
            "dataframe": state['dataframe']
        }

def partial_report_node(state: AgentState):
    """【优化】节点 4: 撰写分报告，并附带上原始查询维度。"""
    task_index = state["current_task_index"]
    current_task = state["analysis_plan"][task_index]
    print(f">>> [节点4 - 步骤 {task_index + 1}] 正在撰写分报告...")

    # 若代码执行出错，分报告提示错误信息；否则生成分析摘要
    if state["execution_error"]:
        report_content = f"在执行任务 '{current_task['description']}' 时遇到错误，无法生成分析。错误信息：{state['execution_error']}"
    else:
        prompt = PromptTemplate.from_template("""# 角色
你是一位精炼的数据分析师。

任务
根据【当前分析任务】和【代码执行结果】，撰写一段简洁、清晰的中文分析摘要。

输入信息
当前分析任务:
{task_description}

代码执行结果:
<TEXT>
{analysis_result}
</TEXT>

请撰写你的分析摘要。""")
        response = (prompt | llm).invoke({
            "task_description": current_task['description'],
            "analysis_result": state["analysis_result"]
        })
        report_content = response.content

    print(f"✅ 分报告完成。")

    # 保存分报告，关联任务描述和原始查询维度，便于后续整合
    new_partial_report = {
        "task": current_task['description'],
        "report": report_content,
        "source_query_section": current_task.get('source_query_section', '未分类')
    }
    updated_reports = state.get("partial_reports", []) + [new_partial_report]
    return {"partial_reports": updated_reports}

def final_report_node(state: AgentState):
    """【优化】节点 5: 按用户查询维度分组后，生成最终报告。"""
    print("\n>>> [节点5] 所有步骤完成，正在生成最终报告...")

    # 按用户原始查询维度分组分报告，确保最终报告结构与用户需求一致
    grouped_reports = defaultdict(list)
    for report_data in state['partial_reports']:
        section = report_data.get('source_query_section', '其他分析')
        grouped_reports[section].append(report_data['report'])

    # 构建结构化报告片段，供LLM整合为完整报告
    report_sections = []
    for section, reports in grouped_reports.items():
        report_sections.append(f"### 核心议题: {section}\n")
        if reports:
            # 合并同一议题下的所有分报告
            combined_report = "\n\n".join(reports)
            report_sections.append(combined_report)
        else:
            report_sections.append("此部分无可用分析结果。")
        report_sections.append("\n" + "-"*40 + "\n")

    all_sections = "\n".join(report_sections)

    # 提示LLM整合报告，严格遵循用户需求结构
    prompt = PromptTemplate.from_template("""# 角色
你是一位资深的首席分析师兼报告撰写专家。

任务
你的任务是将已经按【核心议题】分类好的【分析结果片段】整合成一份结构完整、逻辑流畅、语言专业的最终分析报告。
报告的整体结构和标题必须严格遵循【用户原始需求】的框架。

核心要求
1. 结构对齐: 严格按照【用户原始需求】的章节（如 一、二、三...）来组织最终报告。
2. 整合与提炼: 对于每个【核心议题】，综合其下的所有【分析结果片段】，提炼出关键洞察和结论，而不是简单罗列。
3. 专业呈现: 使用专业的分析术语，添加必要的引言、总结和过渡句，使报告读起来连贯、专业、易于理解。
4. 处理不完整信息: 如果某个议题下的分析结果指示了错误或信息缺失，请在报告中恰当地指出，而不是凭空捏造。

输入信息
用户原始需求 (报告的最终结构应以此为蓝本):
{user_request}

按议题分类的分析结果片段:
{report_sections}

请开始撰写你的最终报告。报告应为中文，结构清晰，可直接交付。""")

    chain = prompt | llm
    final_report = chain.invoke({
        "user_request": state["user_request"],
        "report_sections": all_sections
    })

    return {"final_report": final_report.content}

# ==========================================
# 5. 工作流图构建 (已修复逻辑+优化注释)
# 核心功能：构建分析工作流，定义节点间的流转逻辑、重试机制
# ==========================================
def code_execution_router(state: AgentState):
    """路由函数：根据代码执行结果，决定重试、失败或继续"""
    retry_count = state.get("retry_count", 0)
    if state.get("execution_error"):
        if retry_count< 1:  # 最多重试1次
            print(f"   (将进行第 {retry_count + 1} 次重试)")
            return "retry"
        print("   (已达最大重试次数，标记为失败)")
        return "fail"
    return "success"

def update_retry_counter(state: AgentState):
    """更新重试计数器，用于控制重试次数"""
    return {"retry_count": state.get("retry_count", 0) + 1}

def task_loop_router(state: AgentState):
    """路由函数：判断是否继续执行下一个任务，或结束任务循环"""
    if not state.get("analysis_plan"):
        print("❌ 分析计划为空，工作流终止。")
        return "end_loop"
    next_task_index = state.get("current_task_index", -1) + 1
    if next_task_index >= len(state["analysis_plan"]):
        return "end_loop"
    return "continue_loop"

def get_next_task(state: AgentState):
    """获取下一个要执行的任务，重置当前任务相关状态"""
    next_index = state.get("current_task_index", -1) + 1
    return {
        "current_task_index": next_index,
        "retry_count": 0,
        "execution_error": "",
        "generated_code": "",
        "analysis_result": ""
    }

# 初始化工作流，添加所有节点
workflow = StateGraph(AgentState)
workflow.add_node("planning", planning_node)
workflow.add_node("get_next_task_node", get_next_task)
workflow.add_node("code_generation", code_generation_node)
workflow.add_node("update_retry_node", update_retry_counter)
workflow.add_node("code_execution", code_execution_node)
workflow.add_node("partial_report", partial_report_node)
workflow.add_node("final_report", final_report_node)

# 定义节点间的流转关系（工作流逻辑）
workflow.set_entry_point("planning")  # 入口节点：生成分析计划
workflow.add_conditional_edges(
    "planning", 
    task_loop_router, 
    {"continue_loop": "get_next_task_node", "end_loop": "final_report"}
)
workflow.add_edge("get_next_task_node", "code_generation")  # 获取下一个任务后，生成代码
workflow.add_edge("code_generation", "code_execution")      # 代码生成后，执行代码
workflow.add_conditional_edges(
    "code_execution", 
    code_execution_router, 
    {"retry": "update_retry_node", "fail": "partial_report", "success": "partial_report"}
)
workflow.add_edge("update_retry_node", "code_generation")  # 重试时，回到代码生成节点
workflow.add_conditional_edges(
    "partial_report", 
    task_loop_router, 
    {"continue_loop": "get_next_task_node", "end_loop": "final_report"}
)
workflow.add_edge("final_report", END)  # 生成最终报告后，结束工作流

# 编译工作流
app = workflow.compile()

# ==========================================
# 6. 启动入口
# 核心功能：初始化数据、设置用户需求，启动工作流并输出最终报告
# ==========================================
if __name__ == "__main__":  # 修复原变量错误（name改为__name__，main改为__main__）
    DATA_FILE_PATH = "/Math毕设/report_new/ad_data.csv"
    # 用户原始分析需求（严格按照用户要求，不做修改）
    user_query = """分析方向：
首先请针对“面向人群”，找到所有面向人群不是“骑手”的素材，这些素材将作为主要的分析对象。

一、请对不同品牌的素材分别按照以下维度进行分析，每个品牌都需要分别包含以下维度分析：

以数据表格的形式给出每个品牌的素材总量、每个品牌的素材impression总和(即曝光数总和)、投放天数平均数、素材impression均值(即曝光数均值)。
二、营销利益点总结

分析每个品牌投放天数top20的素材的利益点信息特征；
分析每个品牌投放天数小于等于7天的素材的利益点信息特征；
三、投放天数占据top20的素材维度分析

分析每个品牌素材类型（视频:图片）占比
分析每个品牌核心方向占比
分析每个品牌CTA文案及位置特征
四、投放天数小于等于7天的素材维度分析

分析每个品牌素材类型（视频:图片）占比

分析每个品牌核心方向占比

分析每个品牌CTA文案及位置特征
"""

    # 加载/生成数据，生成数据表画像
    initial_df = load_or_generate_data(DATA_FILE_PATH)
    csv_desc = build_csv_profile(initial_df)

    # 工作流初始输入参数
    inputs = {
        "user_request": user_query,
        "csv_info": csv_desc,
        "dataframe": initial_df,
        "current_task_index": -1,
        "partial_reports": [],
    }

    try:
        final_state = None
        # 启动工作流，流式输出执行过程
        for event in app.stream(inputs, {"recursion_limit": 150}):
            for key, value in event.items():
                print(f"\n--- Event: Node '{key}' finished ---")
                final_state = event[list(event.keys())[-1]]

        # 输出最终报告
        if final_state:
            print("\n" + "="*50)
            print("📊 最终广告数据分析报告")
            print("="*50)
            print(final_state.get("final_report", "工作流提前结束，未能生成最终报告。"))
        else:
            print("\n❌ 工作流未能产生最终状态。")

    except Exception as e:
        import traceback
        print(f"\n❌ 工作流运行最终报错: {e}")
        traceback.print_exc()
