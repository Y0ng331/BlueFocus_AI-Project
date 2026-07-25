import os
import sys
import io
import json
import operator
import pandas as pd
from typing import TypedDict
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.prompts import PromptTemplate

# ==========================================
# 1. 配置中心 (已修复)
# ==========================================
API_KEY = "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W"
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"  # 也可以用你提供的中转: https://bmc-llm-relay.bluemediagroup.cn/v1

# 初始化 LLM 
try:
    llm = ChatOpenAI(
        model="gemini-2.5-pro",  # DeepSeek 标准模型，中转通常也支持此调用方式
        temperature=0.1,
        #max_token=-1,
        api_key=API_KEY,
        base_url=BASE_URL
    )
    print("✅ LLM 初始化成功")
except Exception as e:
    print(f"❌ LLM 初始化失败: {e}")
    sys.exit(1)

# ==========================================
# 2. 读取/生成数据 (已修复：增加曝光量列)
# ==========================================
try:
    df = pd.read_csv("/Math毕设/report_new/ad_data.csv")
    print(f"✅ 成功读取本地文件 ad_data.csv")
except FileNotFoundError:
    # 生成符合业务逻辑的模拟数据 (包含曝光量，用于计算CTR)
    data = {
        '计划名称': ['计划A', '计划B', '计划C'],
        '曝光量': [10000, 20000, 15000],  # 新增：点击率需要分母
        '花费': [1000, 2000, 1500],
        '点击': [150, 400, 200],
        '转化': [5, 15, 10]
    }
    df = pd.DataFrame(data)
    print("⚠️ 未找到 ad_data.csv，已生成包含曝光量的模拟测试数据。")

# ==========================================
# 3. 定义工作流状态
# ==========================================
class AgentState(TypedDict):
    user_request: str
    csv_info: str
    query_plan: str        # LLM 输出的 JSON 查询计划
    execution_error: str
    analysis_result: str
    final_analysis: str
    retry_count: int

# ==========================================
# 4. 确定性查询计划执行引擎
# ==========================================

OPS = {
    "==": operator.eq, "!=": operator.ne,
    ">": operator.gt, ">=": operator.ge,
    "<": operator.lt, "<=": operator.le,
    "contains": lambda s, v: s.astype(str).str.contains(str(v), na=False),
    "not_contains": lambda s, v: ~s.astype(str).str.contains(str(v), na=False),
}

def apply_filters(df: pd.DataFrame, filters: list) -> pd.DataFrame:
    """确定性地执行筛选条件"""
    for f in filters:
        col, op_name, val = f["column"], f["op"], f["value"]
        if col not in df.columns:
            print(f"⚠️ 筛选列 '{col}' 不存在，跳过")
            continue
        op_func = OPS.get(op_name)
        if op_func is None:
            print(f"⚠️ 不支持的操作符 '{op_name}'，跳过")
            continue
        df = df[op_func(df[col], val)]
    return df.reset_index(drop=True)

def apply_segment(df: pd.DataFrame, segment: dict, global_group_by: str = None) -> pd.DataFrame:
    """确定性地执行数据分段（topn / bottomn / threshold）
    topn/bottomn 默认按 global_group_by 分组取 top/bottom，确保每个分组都有数据
    """
    method = segment["method"]
    col = segment.get("column")
    group = segment.get("group_by") or global_group_by

    if col and col not in df.columns:
        print(f"⚠️ 分段列 '{col}' 不存在，返回原数据")
        return df

    if method == "topn":
        n = segment.get("n", 20)
        if group and group in df.columns:
            return (df.groupby(group, group_keys=False)
                      .apply(lambda x: x.nlargest(min(n, len(x)), col))
                      .reset_index(drop=True))
        return df.nlargest(min(n, len(df)), col).reset_index(drop=True)

    elif method == "bottomn":
        n = segment.get("n", 20)
        if group and group in df.columns:
            return (df.groupby(group, group_keys=False)
                      .apply(lambda x: x.nsmallest(min(n, len(x)), col))
                      .reset_index(drop=True))
        return df.nsmallest(min(n, len(df)), col).reset_index(drop=True)

    elif method == "threshold":
        op_name, val = segment["op"], segment["value"]
        op_func = OPS.get(op_name)
        if op_func is None:
            print(f"⚠️ 不支持的操作符 '{op_name}'，返回原数据")
            return df
        return df[op_func(df[col], val)].reset_index(drop=True)

    elif method == "all":
        return df

    print(f"⚠️ 未知的分段方法 '{method}'，返回原数据")
    return df

def compute_metrics(df: pd.DataFrame, metrics: list, group_by: str = None) -> dict:
    """确定性地计算指标"""
    results = {}
    for metric in metrics:
        name, method = metric["name"], metric["method"]
        col = metric.get("column")

        try:
            if method == "count":
                if group_by and group_by in df.columns:
                    results[name] = df.groupby(group_by).size().to_dict()
                else:
                    results[name] = int(len(df))

            elif method == "sum":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                vals = pd.to_numeric(df[col], errors='coerce')
                if group_by and group_by in df.columns:
                    results[name] = vals.groupby(df[group_by]).sum().to_dict()
                else:
                    results[name] = float(vals.sum())

            elif method == "mean":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                vals = pd.to_numeric(df[col], errors='coerce')
                if group_by and group_by in df.columns:
                    results[name] = vals.groupby(df[group_by]).mean().round(2).to_dict()
                else:
                    results[name] = round(float(vals.mean()), 2)

            elif method == "value_counts":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                if group_by and group_by in df.columns:
                    r = {}
                    for g, gdf in df.groupby(group_by):
                        r[str(g)] = gdf[col].astype(str).value_counts().head(30).to_dict()
                    results[name] = r
                else:
                    results[name] = df[col].astype(str).value_counts().head(30).to_dict()

            elif method == "value_counts_pct":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                if group_by and group_by in df.columns:
                    r = {}
                    for g, gdf in df.groupby(group_by):
                        r[str(g)] = gdf[col].astype(str).value_counts(normalize=True).round(4).head(30).to_dict()
                    results[name] = r
                else:
                    results[name] = df[col].astype(str).value_counts(normalize=True).round(4).head(30).to_dict()

            elif method == "list_unique":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                if group_by and group_by in df.columns:
                    r = {}
                    for g, gdf in df.groupby(group_by):
                        r[str(g)] = gdf[col].astype(str).unique().tolist()[:50]
                    results[name] = r
                else:
                    results[name] = df[col].astype(str).unique().tolist()[:50]

            elif method == "describe":
                if col not in df.columns:
                    results[name] = f"列 '{col}' 不存在"
                    continue
                vals = pd.to_numeric(df[col], errors='coerce')
                if group_by and group_by in df.columns:
                    results[name] = vals.groupby(df[group_by]).describe().round(2).to_dict()
                else:
                    results[name] = vals.describe().round(2).to_dict()

            elif method == "crosstab":
                col2 = metric.get("column2")
                if col not in df.columns or col2 not in df.columns:
                    results[name] = f"列不存在"
                    continue
                if group_by and group_by in df.columns:
                    r = {}
                    for g, gdf in df.groupby(group_by):
                        ct = pd.crosstab(gdf[col], gdf[col2])
                        r[str(g)] = ct.to_dict()
                    results[name] = r
                else:
                    results[name] = pd.crosstab(df[col], df[col2]).to_dict()

            else:
                results[name] = f"未知的指标方法: {method}"

        except Exception as e:
            results[name] = f"计算出错: {str(e)}"

    return results

def validate_results(df_filtered: pd.DataFrame, all_results: dict, group_by: str) -> dict:
    """校验执行结果的数据完整性和比例正确性"""
    issues = []
    warnings = []

    if not group_by or group_by not in df_filtered.columns:
        return {"status": "skip", "reason": "无分组列，跳过校验"}

    all_groups = sorted(df_filtered[group_by].dropna().unique().tolist())
    total_count = len(df_filtered)

    for seg_name, seg_data in all_results.items():
        if not isinstance(seg_data, dict) or "指标" not in seg_data:
            continue

        seg_count = seg_data.get("数据量", 0)
        metrics = seg_data.get("指标", {})

        # 校验1: 分段数据量不应为0
        if seg_count == 0:
            issues.append(f"[{seg_name}] 数据量为 0，可能筛选条件过严")
            continue

        # 校验2: 每个品牌都应有数据（针对 count 类指标）
        for metric_name, metric_val in metrics.items():
            if isinstance(metric_val, dict):
                present_groups = set(str(k) for k in metric_val.keys())
                missing = [g for g in all_groups if str(g) not in present_groups]
                if missing:
                    warnings.append(f"[{seg_name}] 指标 '{metric_name}' 缺少品牌: {missing}")

        # 校验3: 分段数据量不应超过总数据量
        if seg_count > total_count:
            issues.append(f"[{seg_name}] 数据量 ({seg_count}) 超过总数据量 ({total_count})")

    # 校验4: 各品牌在总体数据中的分布
    brand_dist = df_filtered[group_by].value_counts().to_dict()
    brand_summary = {str(k): v for k, v in brand_dist.items()}

    return {
        "status": "pass" if not issues else "fail",
        "品牌分布": brand_summary,
        "总品牌数": len(all_groups),
        "品牌列表": all_groups,
        "errors": issues if issues else None,
        "warnings": warnings if warnings else None,
    }

def execute_plan(df: pd.DataFrame, plan: dict) -> str:
    """主执行函数：筛选 → 分段 → 对每个分段计算指标"""
    # 1. 全局筛选
    df_filtered = apply_filters(df, plan.get("filters", []))
    print(f"  全局筛选后数据量: {len(df_filtered)} 行")

    if len(df_filtered) == 0:
        return json.dumps({"error": "筛选后数据为空，请检查筛选条件"}, ensure_ascii=False, indent=2)

    all_results = {"筛选后总数据量": len(df_filtered)}
    group_by = plan.get("group_by")

    # 2. 对每个 segment 分别计算 metrics
    for seg in plan.get("segments", []):
        seg_name = seg["name"]
        seg_df = apply_segment(df_filtered, seg, group_by)

        # 附带分品牌数据量明细
        seg_group = seg.get("group_by", group_by)
        if seg_group and seg_group in seg_df.columns:
            brand_counts = seg_df[seg_group].value_counts().to_dict()
            total_seg = sum(brand_counts.values())
            print(f"  分段 [{seg_name}]: {total_seg} 行 (各品牌: {brand_counts})")
        else:
            print(f"  分段 [{seg_name}]: {len(seg_df)} 行")

        # 每个 segment 可以有自己的 metrics，也可以 fallback 到全局 metrics
        seg_metrics = seg.get("metrics", plan.get("metrics", []))
        computed = compute_metrics(seg_df, seg_metrics, seg_group)
        all_results[seg_name] = {
            "数据量": len(seg_df),
            "分品牌数据量": brand_counts if (seg_group and seg_group in seg_df.columns) else None,
            "指标": computed
        }

    # 3. 数据校验
    validation = validate_results(df_filtered, all_results, group_by)
    all_results["_数据校验"] = validation
    if validation.get("errors"):
        print(f"  ⚠️ 校验发现问题: {validation['errors']}")
    if validation.get("warnings"):
        print(f"  ⚠️ 校验警告: {validation['warnings']}")
    if validation.get("status") == "pass":
        print(f"  ✅ 数据校验通过 (共 {validation['总品牌数']} 个品牌)")

    return json.dumps(all_results, ensure_ascii=False, indent=2, default=str)

# ==========================================
# 5. 节点实现
# ==========================================

def build_csv_profile(df: pd.DataFrame) -> str:
    lines = []
    lines.append(f"数据表行数: {len(df)}")
    lines.append(f"数据表列数: {len(df.columns)}")
    lines.append(f"列名: {list(df.columns)}")
    lines.append("\n各列数据类型:")
    lines.append(df.dtypes.to_string())
    lines.append("\n缺失值统计:")
    lines.append(df.isna().sum().to_string())
    key_cols = [col for col in ["品牌", "素材类型", "面对用户", "CTA", "CTA位置", "利益点", "核心方向", "品类"] if col in df.columns]
    for col in key_cols:
        lines.append(f"\n字段【{col}】的唯一值/频次（前20个）:")
        try:
            lines.append(df[col].astype(str).value_counts(dropna=False).head(20).to_string())
        except Exception as e:
            lines.append(f"统计失败: {e}")
    num_cols = [col for col in ["曝光数", "投放天数"] if col in df.columns]
    for col in num_cols:
        lines.append(f"\n字段【{col}】描述统计:")
        try:
            lines.append(pd.to_numeric(df[col], errors='coerce').describe().to_string())
        except Exception as e:
            lines.append(f"统计失败: {e}")
    lines.append("\n样本数据（前10行）:")
    lines.append(df.head(10).to_string())
    return "\n".join(lines)

def generate_plan_node(state: AgentState):
    """节点 1：LLM 生成结构化查询计划（JSON），而非自由代码"""
    retry = state.get('retry_count', 0)
    print(f"\n>>> [节点1] 正在生成查询计划 (尝试第 {retry + 1} 次)...")

    system_prompt = """
你是专业的数据工程师。请你先阅读表格数据，请根据数据表结构和用户需求，生成一个 JSON 查询计划。
约束：
1. 只输出 JSON，不要任何 Markdown 标记或解释
2. 用户需求中要求按「品牌」维度拆分分析，请在 group_by 中指定品牌列名（注意：需根据实际列名调整，如列名是 Brand 则用 'Brand'）
3. 请尽量多提取数据表中的信息，包含能满足用户需求中提到的所有可能涉及到的信息，并且注意提取数据一定要完整全面
4. JSON 中的列名必须与数据表的实际列名完全一致

JSON 格式说明：
{
  "filters": [
    {"column": "列名", "op": "操作符", "value": "值"}
  ],
  "segments": [
    {
      "name": "分段名称（如：投放天数TOP20）",
      "method": "分段方法",
      "column": "用于分段的列名",
      "group_by": "分组列名（可选，覆盖全局 group_by）",
      "n": 20,
      "op": "操作符（threshold 方法需要）",
      "value": 7,
      "metrics": [（可选，覆盖全局 metrics）]
    }
  ],
  "metrics": [
    {"name": "指标名", "method": "计算方法", "column": "列名"}
  ],
  "group_by": "品牌"
}

可用的 filter op: ==, !=, >, >=, <, <=, contains, not_contains
可用的 segment method: topn, bottomn, threshold, all
可用的 metric method: count, sum, mean, value_counts, value_counts_pct, list_unique, describe, crosstab
  - crosstab 需要额外的 "column2" 字段

注意事项：
- 每个 segment 可以有自己的 metrics 列表，如果不指定则使用全局 metrics
- 确保 segments 覆盖用户需求中提到的所有数据分段
- 对于需要分析文本特征（如利益点、CTA、核心方向等）的需求，使用 value_counts 或 value_counts_pct 方法
- 对于需要列出具体内容的字段，使用 list_unique 方法
"""

    error_hint = f"\n注意：之前的查询计划执行出错了：{state['execution_error']}\n请修复后重新生成。" if state.get("execution_error") else ""

    full_user_input = f"""
    数据表结构：
    {state['csv_info']}

    用户需求：{state['user_request']}
    {error_hint}
    """

    messages = [
        ("system", system_prompt),
        ("human", full_user_input)
    ]

    try:
        response = llm.invoke(messages)
        plan_text = response.content.strip()
        # 清理可能的 markdown 包裹
        plan_text = plan_text.replace("```json", "").replace("```", "").strip()
        print(f"生成的查询计划:\n{plan_text}\n")
        return {"query_plan": plan_text, "execution_error": "", "retry_count": retry + 1}
    except Exception as e:
        return {"query_plan": "", "execution_error": f"LLM调用失败: {str(e)}", "retry_count": retry + 1}

def execute_plan_node(state: AgentState):
    """节点 2：确定性地执行查询计划（无 exec）"""
    print(">>> [节点2] 正在执行查询计划...")

    plan_text = state.get("query_plan", "")
    if not plan_text:
        return {"execution_error": "查询计划为空", "analysis_result": ""}

    try:
        plan = json.loads(plan_text)
    except json.JSONDecodeError as e:
        return {"execution_error": f"查询计划 JSON 解析失败: {str(e)}", "analysis_result": ""}

    try:
        result = execute_plan(df, plan)
        result_dict = json.loads(result)

        # 校验1: 筛选后数据为空
        if result_dict.get("筛选后总数据量", 0) == 0:
            return {"execution_error": "筛选后数据为空，请放宽筛选条件", "analysis_result": ""}

        # 校验2: 检查校验报告中是否有严重问题
        validation = result_dict.get("_数据校验", {})
        if validation.get("status") == "fail":
            error_details = "; ".join(validation.get("errors", []))
            return {
                "execution_error": f"数据校验失败: {error_details}。请调整查询计划确保每个品牌都有充足数据。",
                "analysis_result": ""
            }

        print("✅ 查询计划执行成功")
        return {"analysis_result": result, "execution_error": ""}
    except Exception as e:
        error_msg = str(e)
        print(f"❌ 执行出错: {error_msg}")
        return {"execution_error": error_msg, "analysis_result": ""}

def analyze_node(state: AgentState):
    """节点 3：生成报告 (已修改：注入用户原始需求)"""
    print(">>> [节点3] 正在生成分析报告...")
    
    # 已修改：在提示词中显式加入 {user_request}，并要求 LLM 结合用户需求和代码结果
    prompt = PromptTemplate.from_template("""# Role
You are a senior creative analyst and creative designer with strong image/video content classification capabilities and image/video analysis and summary skills. You are good at analyzing image/video scenes, visual descriptions, and interpreting images/videos from multiple dimensions. 

# Role Responsibilities
Your task is to:
1. Go through a set of creatives' analysis results
2. Output an overall creative analysis report IN CHINESE based on the analysis results. Notice: you should refer to Analysis Dimensions to generate the report. If you are not provided with an analysis dimension for reference, please analyze carefully and keep the report clear, deep and trustworthy.

# Core Requirements (CRITICAL)
1. You MUST strictly follow the USER'S ORIGINAL ANALYSIS REQUIREMENTS (provided below) to structure your report.
2. You MUST use the DATA EXECUTION RESULTS (provided below) as the sole data source for your analysis.
3. Do not fabricate data. If the execution results are missing certain dimensions, please state that the data is insufficient and skip that dimension, but still retain the framework of the user's requirements.

# USER'S ORIGINAL ANALYSIS REQUIREMENTS
{user_request}

# DATA EXECUTION RESULTS
{analysis_result}

# Special Notice
Please generate a JSON object where all string values are formatted correctly. Specifically, ensure that any quotes within a string are single quotes, not double quotes. For example, when including phrases such as '+4 Draw Four' within a sentence, use single quotes around them. Avoid using double quotes inside JSON strings to prevent syntax errors. If necessary, use escape characters for any internal double quotes.
""")
    
    # 如果有错误，也让 LLM 尝试分析错误原因
    input_text = state['analysis_result'] if not state.get('execution_error') else f"代码执行多次失败，错误信息：{state['execution_error']}"
    
    chain = prompt | llm
    report = chain.invoke({
        "user_request": state["user_request"],  # 传入用户原始需求
        "analysis_result": input_text
    })
    
    return {"final_analysis": report.content}

# ==========================================
# 7. 构建工作流
# ==========================================
def router(state: AgentState):
    if state.get("execution_error"):
        if state.get("retry_count", 0) < 3:
            return "retry"
        return "fail"
    return "success"

workflow = StateGraph(AgentState)
workflow.add_node("generate_plan", generate_plan_node)
workflow.add_node("execute_plan", execute_plan_node)
workflow.add_node("analyze", analyze_node)

workflow.set_entry_point("generate_plan")
workflow.add_edge("generate_plan", "execute_plan")

# 条件边
workflow.add_conditional_edges(
    "execute_plan",
    router,
    {
        "retry": "generate_plan",
        "success": "analyze",
        "fail": "analyze"
    }
)
workflow.add_edge("analyze", END)

app = workflow.compile()

# ==========================================
# 6. 启动
# ==========================================
if __name__ == "__main__":
    user_query = """分析方向：
首先请针对"面向人群"，找到所有面向人群不是"骑手"的素材，这些素材将作为主要的分析对象。

一、请对不同品牌的素材分别按照以下维度进行分析，每个品牌都需要分别包含以下维度分析：
- 以数据表格的形式给出每个品牌的素材总量、每个品牌的素材impression总和、每个品牌中每个媒体的视频素材量、每个品牌中每个媒体的图片素材量、投放天数平均数、素材impression总和、素材impression均值、曝光数TOP20的素材impression均值（需要以markdown表格形式展现）

二、营销利益点总结
- 分析每个品牌投放天数top20的素材的利益点信息特征；
- 分析每个品牌投放天数小于等于7天的素材的利益点信息特征；

三、投放天数占据top20的素材维度分析
- 分析每个品牌素材类型（视频:图片）占比
- 分析每个品牌核心方向占比，以…核心方向为主
- 分析每个品牌CTA文案集中在什么CTA及CTA的位置主要在…方位
- 分析每个品牌的画面角色：以…食物品类为主；人与事物的表现形式集中在…
- 分析每个品牌视觉设计与风格: 分析色彩表现、文字风格、模板与布局、背景与装饰
- 分析每个品牌音乐与节奏：背景音乐风格、节奏表现

四、投放天数小于等于7天的素材维度分析
- 分析每个品牌素材类型（视频:图片）占比
- 分析每个品牌核心方向占比，以…核心方向为主
- 分析每个品牌CTA文案集中在什么CTA及CTA的位置主要在…方位
- 分析每个品牌的画面角色：以…食物品类为主；人与事物的表现形式集中在…
- 分析每个品牌视觉设计与风格: 分析色彩表现、文字风格、模板与布局、背景与装饰
- 分析每个品牌音乐与节奏：背景音乐风格、节奏表现

Notice: 每个维度的对比分析具体内容需要和不同品牌分别分析的详细内容保持一致。"""
    
    #csv_desc = f"列名: {list(df.columns)}\n完整数据:\n{df.to_string()}"
    csv_desc = build_csv_profile(df)

    inputs = {
        "user_request": user_query,
        "csv_info": csv_desc,
        "retry_count": 0,
        "execution_error": ""
    }

    try:
        final_state = app.invoke(inputs)
        print("\n" + "="*40)
        print("📊 广告数据分析报告")
        print("="*40)
        print(final_state["final_analysis"])
    except Exception as e:
        print(f"\n❌ 工作流运行最终报错: {e}")