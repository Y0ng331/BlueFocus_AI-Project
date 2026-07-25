# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - LLM调用客户端"""

import json
import os
import requests

API_KEY = os.environ.get("LLM_API_KEY", "")
BASE_URL = os.environ.get("LLM_BASE_URL", "https://bmc-llm-relay.bluemediagroup.cn/v1")
MODEL = os.environ.get("LLM_MODEL", "gemini-2.5-pro")


def call_llm(system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
    """调用LLM API，返回生成的文本。"""
    if not API_KEY:
        raise RuntimeError("未配置 LLM_API_KEY 环境变量，请在 .env 文件中设置")
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = requests.post(
        f"{BASE_URL}/chat/completions",
        headers=headers,
        json=payload,
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


# ============================================================
# 各章节的LLM生成Prompt
# ============================================================

SYSTEM_PROMPT = """你是BlueVision素材策略组的资深竞品分析师，擅长从投放数据中提炼商业洞察。
要求：
1. 所有分析必须基于提供的数据，不可捏造数据
2. 使用专业但易读的中文，关键指标用加粗标注
3. 分析要有深度，不能只是数据罗列，需要提炼策略洞察
4. 提及具体数字时要准确引用数据
5. 【极其重要】语言必须精简凝练，杜绝冗长啰嗦：
   - 每个观点只说一次，不要反复换说法重复同一个意思
   - 禁止使用"以小博大"、"压舱石"、"尖刀"、"收割"、"护城河"等过度修辞，用朴素直接的表述
   - 不要写"深度洞察分析"、"综上"、"总结"等套话段落，直接给结论
   - 一个维度的分析控制在3-5句话以内，整段不超过100字
   - 不要对每个数据点都展开大段分析，只点出关键差异和核心结论"""


def generate_ch1_briefing(stats_json: str) -> str:
    """生成第一章：重点信息简报的文本。"""
    prompt = f"""基于以下竞品数据统计结果，生成"重点信息简报"，包含三部分：

1. **数据趋势洞察**：按品牌逐条描述本周在投素材规模、新上素材量，点评投放节奏特点。每个品牌1-2句话，只说关键数据和核心特点。

2. **竞品素材策略重点**：
   - 内容策略：按品牌用一句话概括核心方向打法（如"以FoodX大单品高频铺量 + KOCX单人/ASMR内容补充"）
   - 价格策略：各品牌核心利益组合，每个品牌1-2句话

3. **对Keeta中东的建议**：给出2-3条具体可执行的素材制作建议，每条建议不超过2句话，直接说做什么、为什么。仅聚焦素材制作层面（不涉及渠道投放建议），建议逻辑：竞品有什么新的品类/场景上新，就建议Keeta中东补充制作对应的新标签素材

【重要】整体简报控制在400字以内。不要写开场白和总结语，直接输出内容。

数据统计：
{stats_json}

请直接输出分析文本，不要输出JSON或Markdown标题。每个部分用换行分隔。"""
    return call_llm(SYSTEM_PROMPT, prompt)


def generate_ch3_benefits_summary(stats_json: str) -> str:
    """生成第三章3.1：营销利益点总结的文本。"""
    prompt = f"""基于以下各品牌新上素材的利益点分布数据，生成"营销利益点总结"。

要求：
- 按品牌分别总结本周核心利益点，每个品牌2-3句话
- 说明利益点在素材中的占比
- 点出与竞品的关键策略差异
- 风格参考："99food 本周以'60%off/ R$40 立减 / 免运费'为核心利益点，占比80%，持续强化'大额折扣'拉新。"
- 全文不超过300字，语言精炼，不要展开过多解读

数据统计：
{stats_json}

请直接输出分析文本，不要输出标题。"""
    return call_llm(SYSTEM_PROMPT, prompt)


def generate_ch3_direction_analysis(stats_json: str) -> str:
    """生成第三章3.2：核心方向共性分析的叙事段落。"""
    prompt = f"""基于以下Top新素材按核心方向的统计数据，按方向（FoodX、KOCX、ScenarioX、GameplayX等）生成共性分析段落。

要求：
- 每个方向单独一段，标题用"**FoodX方向**"格式
- 按品牌用1-2句话概括该方向的核心策略，引用关键数据（数量、曝光数）
- 只点出品牌间最关键的策略差异，不要逐一展开详述每个数据点
- 每个方向的分析控制在100-150字以内
- 不要写"策略差异洞察"等总结段落

数据统计：
{stats_json}

请直接输出分析文本。"""
    return call_llm(SYSTEM_PROMPT, prompt)


def generate_ch4_trend_insight(direction: str, dim: str, stats_json: str) -> str:
    """生成第四章：趋势素材洞察。"""
    prompt = f"""基于以下趋势素材（投放天数7-30天）在"{direction}"核心方向下"{dim}"维度的统计数据，生成简洁的趋势洞察。

要求：
- 先列出top3标签（附中文含义），格式："top3标签分别为：burger（汉堡）、pizza（披萨）、mix（混合品类）"
- 再用2-3句话总结核心策略格局，说明主力、辅助和补充各是什么
- 风格参考："核心策略是：以burger汉堡类作为主力（占比近半），pizza披萨形成互补，辅以mix等多品类点缀，呈现'汉堡主导+披萨支撑+长尾丰富'的格局。"
- 【重要】整段洞察不超过80字（不含top3标签行），不要逐一分析每个标签，只给总体格局判断

数据统计：
{stats_json}

请直接输出洞察文本，以"top3标签分别为："开头。"""
    return call_llm(SYSTEM_PROMPT, prompt)


def generate_ch5_creative_analysis(material_json: str) -> str:
    """生成第五章：单个Top素材的创意拆解。"""
    prompt = f"""基于以下Top素材的详细信息，进行创意拆解与借鉴指导。

要求：
- 先给出一个策略标题（加粗，如"食物特写策略"、"斋月KOC模式"）
- 分析内容：用2-3句话概括素材的核心创意手法和逻辑，不要复述标签
- 借鉴指导：用1-2句话给出Keeta中东可借鉴的具体建议
- 【重要】整段拆解控制在150字以内，不要写分点编号的长篇分析

素材信息：
{material_json}

请直接输出创意拆解文本。"""
    return call_llm(SYSTEM_PROMPT, prompt)
