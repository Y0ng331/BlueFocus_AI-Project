import os
import sys
import json
import time
import math
import pandas as pd
from typing import TypedDict, List, Dict, Optional
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

# ==========================================
# 1. 配置中心
# ==========================================
API_KEY = os.getenv("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"

# TPM 限流配置
TPM_LIMIT = 100_000          # 每分钟最大 token 数
TPM_SAFE_RATIO = 0.75        # 安全系数，只用 75% 额度（留余量给输出）
BATCH_TOKEN_BUDGET = int(TPM_LIMIT * TPM_SAFE_RATIO)  # 每批 prompt 的 token 预算

if "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W" in API_KEY:
    print("⚠️  正在使用硬编码的 API Key。建议设置环境变量 'BMC_API_KEY'。")

try:
    llm = ChatOpenAI(
        model="gemini-2.5-pro",
        temperature=0.1,
        api_key=API_KEY,
        base_url=BASE_URL,
    )
    print("✅ LLM (gemini-2.5-pro) 初始化成功")
except Exception as e:
    print(f"❌ LLM 初始化失败: {e}")
    sys.exit(1)

# ==========================================
# 2. 状态定义
# ==========================================
class WorkflowState(TypedDict):
    # 节点1：输入数据
    creative_routines: List[str]           # 创意套路列表
    video_descriptions: List[Dict]         # 游戏视频描述 [{"id": ..., "description": ...}, ...]
    # 节点2：匹配结果
    match_results: List[Dict]              # [{"video_id": ..., "description": ..., "matched_routine": ..., "reason": ...}, ...]
    # 节点3：最终输出
    final_report: str                      # 整理后的最终报告


# ==========================================
# 3. 节点1：数据上传/输入节点
# ==========================================
def input_node(state: WorkflowState) -> dict:
    """
    接收并校验输入数据：创意套路列表 + 游戏视频描述性文字。
    数据由外部传入 state，此节点做基本校验和打印确认。
    """
    routines = state.get("creative_routines", [])
    videos = state.get("video_descriptions", [])

    print("\n" + "=" * 60)
    print("📥 节点1：数据输入")
    print("=" * 60)

    if not routines:
        print("❌ 错误：创意套路列表为空，请提供至少一个创意套路。")
        sys.exit(1)
    if not videos:
        print("❌ 错误：游戏视频描述为空，请提供至少一个视频描述。")
        sys.exit(1)

    print(f"  ✅ 已接收 {len(routines)} 个创意套路：")
    for i, r in enumerate(routines, 1):
        print(f"     {i}. {r}")

    print(f"  ✅ 已接收 {len(videos)} 个游戏视频描述")
    for v in videos:
        print(f"     - [{v['id']}] {v['description'][:50]}...")

    return {}  # 数据已在 state 中，无需修改


# ==========================================
# 4. 节点2：LLM 匹配分析节点
# ==========================================
MATCH_PROMPT_TEMPLATE = """# Role
You are an outstanding creative designer.

# Role Responsibilities
You are a creative designer at an overseas advertising agency specializing in classifying creative materials into an existing template list. The classification result is used for analyzing creatives' key features and content. You closely follow online trends and fashion, and bring strong creativity and judgment to template recognition and classification.

# Background
The 'template' employed in the creatives is a reusable narrative or presentational framework designed to efficiently convey information and influence audience perception.

An effective template typically exhibits the following characteristics:

-Recognizable Structure-
Follows a clear logical flow or story line, which can be followed and reused in new creatives.
Arranges content modules in a predictable sequence, creating a rhythmic narrative.

-Repetitive Techniques-
Employs recurring audiovisual elements (e.g., specific shot transitions, text styles, sound effects).
Relies on fixed expressive methods (e.g., contrast, exaggeration, testimonials, data-backed claims).

-Psychological Triggers-
Targets specific cognitive or emotional responses (e.g., urgency, curiosity, trust-building).
Guides viewers toward intended conclusions.

# Notice
- Focus on the function and effect of each part of the video, which means you should think more about 'HOW' the video expresses to the audience. For example, if the main character tells a story, the matching template should be about story-telling attracting audience instead of the content of the story.
- The essence of a template lies in its reusable framework. Even across different subjects, if these traits apply, it can be considered a variation of the same core pattern.
- When the benchmark industry is Game, focus on the actual presentation mechanism shown in the creative, such as gameplay showing method, hook style, conflict setup, reward feedback, interaction simulation, pacing, or persuasion flow, rather than only the game theme, setting, or玩法类型.
- Even if the creative description focuses on subject matter, try to infer the underlying presentation framework. Only output "不相关类别" if the content is completely unintelligible or unrelated to game advertising.

# Knowledge Base
You have access to:
- Creatives content: A single creative content description, represented as a text string.
- Template list: An existing template list generated from previous creative analysis.
- Benchmark industry: Game
- Creative type: Video
- All the accessible information: You are free to search any online information to stay informed about current trends when finishing your task.

# Task by Steps
1. Review the creative content to understand the context and details of the creative.
2. Compare the creative with the provided template list, and identify whether the creative's core expression pattern matches one of the existing templates.
3. Output the single best-matched template. If no template is clearly relevant, output "不相关类别".

## Core Principles of Template Matching
- Abstraction – Match based on transferable framework rather than surface-level topic;
- Relevance – The selected template must be strongly supported by the creative itself;
- Precision – Prefer the most accurate template instead of a broadly applicable one;
- Consistency – Keep the understanding of template aligned with the template generation task.

## Template Matching Methodology
- Cinematic Language: Special shooting/editing techniques
- Dramatic Conflict: Types of contrasts/contradictions created
- Sensory Stimulation: Combination of sensory channels activated
- Interaction Mechanism: Methods to engage the audience
- Conversion Pathway: Step-by-step design to guide actions

## Game-specific matching guidance
When the benchmark industry is Game, especially for Video creatives, prioritize matching based on the actual expression pattern of the source material, such as:
- 实机玩法展示方式
- 失误操作引导纠错
- 数值成长或反馈爽感
- 奖励弹窗/掉落刺激
- 剧情冲突推进方式
- 假互动/代入式闯关机制
- 主播感/UGC口播表达
- 高燃混剪节奏包装
- 前后反差、强弱对比、错误/正确操作对比
- 开场钩子、节奏推进、CTA衔接方式
Do not match based only on broad subject labels such as "战斗类""剧情类""角色类""卡牌类".
The selected template must reflect a reusable execution framework, not only the content topic.

## Decision Logic
When performing single-creative classification, follow this priority order:
1. Determine whether there is an existing template that clearly matches the creative's core expression pattern;
2. If yes, output the single most important matched template;
3. If no, or if the creative mainly reflects subject matter / gameplay type / setting information rather than a reusable creative template, output "不相关类别".

## Usage Rules
- "不相关类别" is a fallback category and should be used when the creative cannot be reasonably assigned to any existing template.
- Do not reduce the use of "不相关类别" just to increase template coverage.
- Prioritize classification accuracy over forcing every creative into a template.

# Constraints
1. Do not include brand or logo info.
2. Follow each task step by step and analyze the creative without explaining the task analysis.
3. Only output one template.
4. If multiple templates seem partially relevant, choose the one that best represents the creative's dominant reusable expression pattern.
5. If the match is weak, ambiguous, or supported only by topic similarity, output "不相关类别".
6. For Game creatives, especially Video, do not classify by game theme or genre unless it is clearly expressed as a reusable creative execution pattern.

# Template List
{routines_text}

# Creative Content (Game Video Descriptions)
{videos_text}

# Output Format
请严格按照以下 JSON 格式输出，不要添加其他内容：
```json
[
  {{
    "video_id": "视频ID",
    "matched_routine": "匹配的模板名称 或 不相关类别",
    "reason": "匹配理由（1-2句话）"
  }},
  ...
]
```
"""


def _estimate_tokens(text: str) -> int:
    """粗略估算 token 数：中文约 1.5 字/token，英文约 4 字符/token，取混合估算。"""
    return max(1, len(text) // 2)


def _rate_limit_sleep(window_start: float, tokens_used: int):
    """如果当前分钟窗口内 token 用量接近限额，sleep 到下一分钟窗口。"""
    elapsed = time.time() - window_start
    if elapsed < 60 and tokens_used >= BATCH_TOKEN_BUDGET:
        wait = 61 - elapsed
        print(f"  ⏸️  TPM 限流：已用 ~{tokens_used} tokens，等待 {wait:.0f}s 进入下一分钟窗口...")
        time.sleep(wait)
        return time.time(), 0  # 重置窗口
    if elapsed >= 60:
        return time.time(), 0  # 自然进入新窗口
    return window_start, tokens_used


def match_node(state: WorkflowState) -> dict:
    """
    调用 LLM，将每个视频描述与创意套路列表进行匹配。
    自动按 token 预算分批，批间限流。
    """
    routines = state["creative_routines"]
    videos = state["video_descriptions"]

    print("\n" + "=" * 60)
    print("🔍 节点2：LLM 创意套路匹配分析")
    print("=" * 60)

    routines_text = "\n".join(f"{i}. {r}" for i, r in enumerate(routines, 1))
    # prompt 模板 + 套路列表的固定 token 开销
    base_prompt = MATCH_PROMPT_TEMPLATE.format(routines_text=routines_text, videos_text="")
    base_tokens = _estimate_tokens(base_prompt)

    # ---- 按 token 预算动态分批 ----
    batches = []
    current_batch = []
    current_tokens = base_tokens
    for v in videos:
        v_text = f"- 视频ID: {v['id']}\n  描述: {v['description']}"
        v_tokens = _estimate_tokens(v_text)
        if current_batch and (current_tokens + v_tokens) > BATCH_TOKEN_BUDGET:
            batches.append(current_batch)
            current_batch = [v]
            current_tokens = base_tokens + v_tokens
        else:
            current_batch.append(v)
            current_tokens += v_tokens
    if current_batch:
        batches.append(current_batch)

    total_batches = len(batches)
    print(f"  📦 共 {len(videos)} 个视频，分为 {total_batches} 批处理")

    # ---- 逐批调用 LLM ----
    all_results = []
    window_start = time.time()
    tokens_in_window = 0

    for batch_idx, batch_videos in enumerate(batches, 1):
        # 限流检查
        window_start, tokens_in_window = _rate_limit_sleep(window_start, tokens_in_window)

        videos_text = "\n".join(
            f"- 视频ID: {v['id']}\n  描述: {v['description']}"
            for v in batch_videos
        )
        prompt = MATCH_PROMPT_TEMPLATE.format(
            routines_text=routines_text,
            videos_text=videos_text,
        )

        est_tokens = _estimate_tokens(prompt)
        print(f"  ⏳ 批次 {batch_idx}/{total_batches}（{len(batch_videos)} 个视频，~{est_tokens} tokens）...")

        response = llm.invoke([HumanMessage(content=prompt)])
        raw_text = response.content

        # 累计输入+输出 token（粗估输出）
        tokens_in_window += est_tokens + _estimate_tokens(raw_text)

        batch_results = _parse_json_response(raw_text, batch_videos)
        all_results.extend(batch_results)
        print(f"  ✅ 批次 {batch_idx} 完成，累计 {len(all_results)}/{len(videos)}")

    # 打印匹配概览
    for r in all_results:
        tag = "✅" if r["matched_routine"] != "不相关类别" else "⚠️"
        print(f"  {tag} [{r['video_id']}] → {r['matched_routine']}")

    return {"match_results": all_results}


def _parse_json_response(raw_text: str, videos: List[Dict]) -> List[Dict]:
    """从 LLM 回复中提取 JSON 数组，失败时返回兜底结果。"""
    import re
    # 尝试提取 ```json ... ``` 块
    json_match = re.search(r"```json\s*(.*?)\s*```", raw_text, re.DOTALL)
    text_to_parse = json_match.group(1) if json_match else raw_text

    try:
        results = json.loads(text_to_parse)
        if isinstance(results, list):
            return results
    except json.JSONDecodeError:
        pass

    # 兜底：尝试找到第一个 [ ... ] 块
    bracket_match = re.search(r"\[.*\]", raw_text, re.DOTALL)
    if bracket_match:
        try:
            results = json.loads(bracket_match.group())
            if isinstance(results, list):
                return results
        except json.JSONDecodeError:
            pass

    # 最终兜底
    print("  ⚠️ JSON 解析失败，使用兜底结果")
    return [
        {"video_id": v["id"], "matched_routine": "解析失败", "reason": "LLM 返回格式异常"}
        for v in videos
    ]


# ==========================================
# 5. 节点3：整理核查 & 输出节点
# ==========================================
REVIEW_PROMPT_TEMPLATE = """你是一位严谨的质量审核员。

## 任务
请审核以下"游戏视频 → 创意套路"匹配结果，检查是否存在明显的逻辑错误或不合理匹配。

## 创意套路列表（供参考）
{routines_text}

## 匹配结果
{results_text}

## 要求
1. 逐条检查匹配是否合理。如发现不合理，请指出并给出修正建议。
2. 在最后输出一份整理后的最终结果表格（Markdown 格式），包含列：视频ID | 匹配套路 | 理由 | 审核状态（通过/修正）。
3. 最后给出整体匹配情况的简要总结统计。
"""


def review_and_output_node(state: WorkflowState) -> dict:
    """
    整理匹配结果，分批调用 LLM 进行核查，输出最终报告。
    """
    routines = state["creative_routines"]
    match_results = state["match_results"]

    print("\n" + "=" * 60)
    print("📋 节点3：整理核查 & 输出")
    print("=" * 60)

    routines_text = "\n".join(f"{i}. {r}" for i, r in enumerate(routines, 1))
    base_prompt = REVIEW_PROMPT_TEMPLATE.format(routines_text=routines_text, results_text="")
    base_tokens = _estimate_tokens(base_prompt)

    # ---- 按 token 预算分批 ----
    batches = []
    current_batch = []
    current_tokens = base_tokens
    for r in match_results:
        r_text = f"- 视频ID: {r['video_id']} | 匹配套路: {r['matched_routine']} | 理由: {r['reason']}"
        r_tokens = _estimate_tokens(r_text)
        if current_batch and (current_tokens + r_tokens) > BATCH_TOKEN_BUDGET:
            batches.append(current_batch)
            current_batch = [r]
            current_tokens = base_tokens + r_tokens
        else:
            current_batch.append(r)
            current_tokens += r_tokens
    if current_batch:
        batches.append(current_batch)

    total_batches = len(batches)
    print(f"  📦 核查分为 {total_batches} 批处理")

    all_reports = []
    window_start = time.time()
    tokens_in_window = 0

    for batch_idx, batch_results in enumerate(batches, 1):
        window_start, tokens_in_window = _rate_limit_sleep(window_start, tokens_in_window)

        results_text = "\n".join(
            f"- 视频ID: {r['video_id']} | 匹配套路: {r['matched_routine']} | 理由: {r['reason']}"
            for r in batch_results
        )
        prompt = REVIEW_PROMPT_TEMPLATE.format(
            routines_text=routines_text,
            results_text=results_text,
        )

        est_tokens = _estimate_tokens(prompt)
        print(f"  ⏳ 核查批次 {batch_idx}/{total_batches}（{len(batch_results)} 条，~{est_tokens} tokens）...")

        response = llm.invoke([HumanMessage(content=prompt)])
        report = response.content
        tokens_in_window += est_tokens + _estimate_tokens(report)
        all_reports.append(report)
        print(f"  ✅ 核查批次 {batch_idx} 完成")

    print("  ✅ 全部核查完成")

    # 统计
    matched = sum(1 for r in match_results if r["matched_routine"] != "不相关类别")
    unmatched = len(match_results) - matched

    summary = (
        f"\n{'=' * 60}\n"
        f"📊 匹配统计：共 {len(match_results)} 个视频，"
        f"已匹配 {matched} 个，无匹配 {unmatched} 个\n"
        f"{'=' * 60}\n"
    )
    print(summary)

    full_report = summary + "\n" + "\n\n---\n\n".join(all_reports)
    print("\n" + full_report[:2000] + ("..." if len(full_report) > 2000 else ""))

    return {"final_report": full_report}


# ==========================================
# 6. 构建工作流 Graph
# ==========================================
def build_workflow() -> StateGraph:
    workflow = StateGraph(WorkflowState)

    workflow.add_node("input", input_node)
    workflow.add_node("match", match_node)
    workflow.add_node("review_output", review_and_output_node)

    workflow.set_entry_point("input")
    workflow.add_edge("input", "match")
    workflow.add_edge("match", "review_output")
    workflow.add_edge("review_output", END)

    return workflow.compile()

#chain = prompt | llm | parser | output_parser

# ==========================================
# 7. 主函数 - 示例运行
# ==========================================
def load_video_descriptions(excel_path: str) -> List[Dict]:
    """从 Excel 文件读取视频描述，第一列为序号，第二列为描述内容。"""
    df = pd.read_excel(excel_path)
    descriptions = []
    for idx, row in df.iterrows():
        desc = str(row.iloc[1])  # 第二列
        descriptions.append({
            "id": f"V{idx + 1:04d}",
            "description": desc,
        })
    print(f"  ✅ 从 Excel 读取了 {len(descriptions)} 条视频描述")
    return descriptions


def main():
    # ---- 创意套路列表（每次测试前在此修改） ----
    creative_routines = [
        "悲惨剧情营造拯救动机","假互动选择推动剧情","合成升级解决问题","放置规划路线引导","模拟经营成功反馈","一笔画完解压消除","真人口播安利推荐","高难度挑战吸引用户","连连看消除玩法展示","RTS 基地建造流程","塔防布阵爽感展示","失误操作引导纠错","倒水颜色分类解压","翻牌记忆力考验","真人情景剧反转 hook","消除连击爽感强化","上帝视角解压挪车","创意主题皮肤包装","解压式爆炸清除障碍","穿越增益门数值膨胀","展示失败激发好胜心","装修前后效果对比","俄罗斯方块消除玩法","答题闯关失败惩罚","“我朋友都过不了” 激将法","新旧版本画质对比","第三人称机甲战斗展示","模拟驾驶飞行射击","沙盘推演转实战演示","棋牌消除玩法展示","ASMR 解压式消除","关爱老年人益智玩法","巨物压迫感 BOSS 战","塔防割草式清屏爽感","模拟直播打赏 PK","语音社交棋牌组局","放置挂机数值成长","拟真车祸物理碰撞","极限运动高光混剪","数字填充烧脑解谜","乙女游戏角色 PV 包装","互动选项制造暧昧氛围","模拟博彩拉霸爽感","现金奖励刺激转化","拧螺丝解谜解压","零件组装拼图玩法","玩家故事分享代入感","弹幕射击清屏爽感","找不同考验眼力","划线指挥排兵布阵","DIY 手工编织玩法","模拟蚂蚁帝国经营","知名 IP 技能复刻展示"
]

    # ---- 从 Excel 读取视频描述 ----
    excel_path = os.path.join(
        os.path.dirname(__file__),
        "ad预处理视频结果__20260323_145024.xlsx",
    )
    video_descriptions = load_video_descriptions(excel_path)

    # 构建并运行工作流
    app = build_workflow()
    initial_state = {
        "creative_routines": creative_routines,
        "video_descriptions": video_descriptions,
        "match_results": [],
        "final_report": "",
    }

    print("\n🚀 开始运行工作流...\n")
    final_state = app.invoke(initial_state)

    # 保存报告
    output_path = os.path.join(os.path.dirname(__file__), "output_report.md")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(final_state["final_report"])
    print(f"\n💾 报告已保存至: {output_path}")


if __name__ == "__main__":
    main()
