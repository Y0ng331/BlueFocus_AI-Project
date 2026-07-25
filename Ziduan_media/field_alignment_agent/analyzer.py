"""
Claude API 分析模块
调用 Claude 对官方 API 文档内容进行字段提取、对齐分析和联动逻辑标注。
支持通过 DuckDuckGo 搜索补充官方文档信息。
"""

import json
from typing import Any

from anthropic import Anthropic


def web_search(query: str, max_results: int = 5) -> str:
    """使用 DuckDuckGo 搜索，返回结果摘要文本"""
    try:
        from ddgs import DDGS
        results = DDGS().text(query, max_results=max_results)
    except ImportError:
        try:
            from duckduckgo_search import DDGS
            results = DDGS().text(query, max_results=max_results)
        except Exception:
            return ""
    except Exception:
        return ""

    if not results:
        return ""

    # 只保留官方域名的结果，过滤第三方信息
    OFFICIAL_DOMAINS = [
        "business-api.tiktok.com",
        "developers.tiktok.com",
        "ads.tiktok.com",
        "developers.google.com",
        "support.google.com",
        "developers.facebook.com",
        "developers.snap.com",
    ]

    parts = []
    for r in results:
        url = r.get('href', '')
        is_official = any(domain in url for domain in OFFICIAL_DOMAINS)
        if is_official:
            parts.append(f"### {r.get('title', '')}\nURL: {url}\n{r.get('body', '')}")

    # 如果官方结果太少，放宽到所有结果但标注来源
    if len(parts) < 2:
        for r in results:
            url = r.get('href', '')
            is_official = any(domain in url for domain in OFFICIAL_DOMAINS)
            if not is_official:
                parts.append(f"### [第三方参考] {r.get('title', '')}\nURL: {url}\n{r.get('body', '')}")

    return "\n\n".join(parts)

# 输出的 JSON Schema，保证 Claude 按固定格式返回
FIELD_SCHEMA = {
    "type": "object",
    "properties": {
        "platform": {"type": "string"},
        "level": {"type": "string", "enum": ["campaign", "adgroup", "ad"]},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field_name_cn": {"type": "string", "description": "中文字段名"},
                    "api_field": {"type": "string", "description": "官方API字段名"},
                    "type": {"type": "string", "description": "字段类型如 string, float, string[]"},
                    "required": {
                        "type": "string",
                        "enum": ["必填", "条件必填", "选填"],
                    },
                    "required_condition": {
                        "type": "string",
                        "description": "条件必填时的触发条件，选填字段留空",
                    },
                    "enum_values": {"type": "string", "description": "枚举值，用 / 分隔"},
                    "description": {"type": "string", "description": "字段说明"},
                    "is_business_required": {
                        "type": "boolean",
                        "description": "是否在业务字段列表中",
                    },
                },
                "required": [
                    "field_name_cn", "api_field", "type", "required",
                    "enum_values", "description", "is_business_required",
                ],
            },
        },
        "linkage_rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "condition": {"type": "string", "description": "触发条件"},
                    "effect": {"type": "string", "description": "联动效果/规则"},
                    "affected_fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "受影响的字段列表",
                    },
                },
                "required": ["condition", "effect", "affected_fields"],
            },
        },
        "missing_fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "api_field": {"type": "string"},
                    "reason": {"type": "string", "description": "为什么需要关注"},
                },
            },
            "description": "官方必填但业务列表中缺失的字段",
        },
    },
    "required": ["platform", "level", "fields", "linkage_rules", "missing_fields"],
}


SYSTEM_PROMPT = """你是广告投放平台字段对齐专家。你的任务是根据官方 API 文档信息，提取字段信息，并与业务需求字段进行对齐。

你需要：
1. 根据你对该平台官方 API 的完整知识，提取该层级（Campaign/Ad Group/Ad）创建接口的所有字段
2. 标注每个字段是 必填 / 条件必填 / 选填
3. 对于条件必填字段，明确写出触发条件
4. 识别并标注字段间的联动逻辑（如某字段的值决定另一字段是否必填或可选值范围）
5. 标注业务字段列表中存在但官方非必填的字段（说明业务为什么选择使用）
6. 标注官方必填但业务字段列表中缺失的字段（提醒潜在风险）

重要：确保字段信息准确、完整，基于该平台最新的官方 API 规范。
输出必须严格按照指定的 JSON 格式。所有说明使用中文。
最终回复时，请直接输出 JSON 结果，不要包含 markdown 代码块标记。"""


def build_user_prompt(
    platform: str,
    level: str,
    api_doc_content: str,
    business_fields: list[str],
    api_urls: list[str] = None,
) -> str:
    """构建发送给 Claude 的用户 prompt"""

    # 如果有实际抓取到的文档内容，使用它
    doc_section = ""
    if api_doc_content and len(api_doc_content.strip()) > 200:
        doc_section = f"""## 官方 API 文档内容（已抓取）
```
{api_doc_content}
```"""
    elif api_urls:
        # 没有抓取到内容，提供 URL 作为参考
        urls_text = "\n".join(f"- {url}" for url in api_urls)
        doc_section = f"""## 官方 API 文档参考链接
{urls_text}

请根据你对该平台官方 API 的知识，提取该层级创建接口的完整字段信息。
上述链接为官方文档地址，请基于你训练数据中对该 API 的了解进行分析。"""
    else:
        doc_section = """## 说明
请根据你对该平台官方 API 的知识，提取该层级创建接口的完整字段信息。"""

    return f"""## 任务
对 {platform} 平台的 {level} 层级进行字段对齐分析。

{doc_section}

## 业务需要使用的字段列表
{json.dumps(business_fields, ensure_ascii=False)}

## 要求
1. 提取该层级创建接口的所有字段（尽可能完整）
2. 对每个字段标注: 中文名、API字段名、类型、必填性、枚举值、说明
3. 标注 is_business_required（是否在业务字段列表中）
4. 提取所有联动规则（字段间的条件依赖关系）
5. 列出官方必填但业务列表中缺失的字段

请直接返回 JSON，不要包含 markdown 代码块标记。"""


class FieldAlignmentAnalyzer:
    """字段对齐分析器，封装 Claude API 调用"""

    def __init__(self, api_key: str, model: str = "claude-opus-4-6-v1", base_url: str = "https://bmc-llm-relay.bluemediagroup.cn"):
        self.client = Anthropic(api_key=api_key, base_url=base_url)
        self.model = model

    def analyze(
        self,
        platform: str,
        level: str,
        api_doc_content: str,
        business_fields: list[str],
        api_urls: list[str] = None,
    ) -> dict[str, Any]:
        """
        调用 Claude 分析字段对齐。
        如果没有文档内容，会自动通过搜索引擎获取相关信息。
        """
        # 如果没有文档内容，通过搜索引擎获取
        if not api_doc_content or len(api_doc_content.strip()) < 200:
            print(f"    → 搜索 {platform} {level} API 文档...")
            if "tiktok" in platform.lower():
                search_queries = [
                    f"TikTok Business API create {level} required fields parameters v1.3",
                    f"TikTok Ads API {level} advertiser_id optimization_goal billing_event",
                    f"TikTok Marketing API {level} create endpoint all parameters",
                ]
            else:
                search_queries = [
                    f"{platform} API create {level} fields parameters",
                    f"{platform} Ads API {level} required fields",
                ]

            search_results = []
            for q in search_queries:
                print(f"    → 搜索: {q}")
                result = web_search(q, max_results=8)
                if result:
                    search_results.append(result)

            if search_results:
                api_doc_content = "\n\n---\n\n".join(search_results)
                print(f"    → 搜索完成，获取到 {len(api_doc_content)} 字符参考信息")

        user_prompt = build_user_prompt(platform, level, api_doc_content, business_fields, api_urls)

        messages = [{"role": "user", "content": user_prompt}]

        response = self.client.messages.create(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=messages,
        )

        # 提取文本内容
        text = ""
        for block in response.content:
            if hasattr(block, "text"):
                text += block.text

        text = text.strip()

        # 清理可能的 markdown 代码块标记
        if text.startswith("```"):
            text = text.split("\n", 1)[1]
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        text = text.strip()

        result = json.loads(text)
        return result

    def analyze_with_retry(
        self,
        platform: str,
        level: str,
        api_doc_content: str,
        business_fields: list[str],
        api_urls: list[str] = None,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        """带重试的分析，处理 JSON 解析失败的情况"""
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                return self.analyze(platform, level, api_doc_content, business_fields, api_urls)
            except json.JSONDecodeError as e:
                last_error = e
                if attempt < max_retries:
                    print(f"  JSON 解析失败，重试中 ({attempt + 1}/{max_retries})...")
                continue
            except Exception as e:
                raise e

        raise ValueError(f"分析失败，Claude 返回的内容无法解析为 JSON: {last_error}")
