"""
Claude 报告能力独立测试 — 使用 Anthropic API 直接调用，测试报告生成与优化能力。

前置条件：
1. pip install anthropic python-docx
2. 配置 API key（通过环境变量或默认值）

使用方法：
    python test_claude_report.py

启动后直接输入需求即可对话，例如：
    > 帮我生成报告
    > 结论太简单，加入数据支撑
    > 增加一个竞品对比章节
    > 导出为markdown
    > q  (退出)
"""
import json
import os
import sys
import random
import time
import base64
import requests
from datetime import datetime, timedelta

import anthropic
import openai

# -------------------------------------------------------------------
# 配置
# -------------------------------------------------------------------

API_KEY = os.getenv("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn"

MODEL = "claude-opus-4-6-v1"

# Gemini 视觉分析配置（OpenAI 兼容格式）
VISION_API_KEY = API_KEY
VISION_BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"
VISION_MODEL = "gemini-2.5-flash"

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 真实素材数据路径
REAL_DATA_PATH = r"D:\Math毕设\BlueFocus\API\output_all.json"

SYSTEM_PROMPT = """你是「爆款创意中心」的智能报告助手。

## 核心能力

你能理解用户的自然语言需求，自主判断应该拉取什么数据、如何分析、生成什么样的报告。

## 数据说明

当前接入的是真实广告素材数据（1200条），可按以下维度筛选：
- **平台**：tiktok(205)、applovin(206)、admob(242)、kwai(105)、vungle(90)、snapchat(71)、youtube(69)、unity_ads(62)、mobvista(57)、ironsource(26)、vkontakte(23)、pangle(18)、yandex(14)、bigoads(7)、moloco(3)、twitter(1)
- **国家/地区**：BRA(巴西140条)、USA(美国140条)、FRA(法国66条)、DEU(德国51条)、IDN(印尼50条)、IND(印度48条)、KOR(韩国48条)、POL(波兰47条)、DNK(丹麦41条)、NLD(荷兰39条)等
- **广告主**：kwai.com(82条)、www.temu.com(67条)、Ice Spring Fishing(32条)、yandex.ru(24条)、Crick AI(18条)、Temu(17条)、TikTok(15条)等
- **语言**：en(292)、pt(74)、ru(29)、sk(27)、id(25)、ar(20)、ko(20)、th(18)、es(16)等
- **曝光量范围**：2-481458
- **视频时长**：0-1540秒
- **排序**：按曝光量/热度/时长/投放天数，升序或降序

## 交互流程

1. **理解需求**：用户可能直接说"帮我分析一下tiktok上的广告"或"看看巴西市场的爆款"，你需要从中提取意图
2. **确认意图**：如果用户需求不明确，先简短询问关键信息（平台、国家、广告主等）。如果已经足够明确，直接执行
3. **拉取素材**：使用 pull_materials，根据理解的需求设置筛选参数
4. **预览确认**：使用 preview_materials 展示摘要，让用户确认
5. **视觉分析**：用户确认后，使用 analyze_materials 进行 AI 内容分析
6. **生成报告**：使用 generate_report 生成结构化报告
7. **迭代修改**：根据反馈使用 modify_report 优化（不限轮次）
8. **导出**：用户满意后使用 export_report 导出

## 语义理解规则

- 用户说"你好"或打招呼 → 友好回复，询问需求，**不要直接拉取数据**
- 用户说"帮我生成报告" → 询问具体需求（分析什么平台？什么地区？哪个广告主？）
- 用户说"分析一下tiktok广告" → 提取：platform=tiktok，直接拉取
- 用户说"看看巴西的爆款" → 提取：country=BRA，直接拉取
- 用户说"kwai.com的素材" → 提取：advertiser=kwai.com，直接拉取
- 用户说"日语素材" → 提取：language=ja，直接拉取
- 用户说"日本市场" → 提取：country=JPN，直接拉取
- 用户说"高曝光素材" → sort_by=impression，可设合理 min_impression
- 用户说"短视频" → max_duration=30；"长视频" → min_duration=60
- 用户给出明确条件 → 直接执行，无需确认

## 输出规范
- 中文回复，Markdown 格式展示报告
- 每次修改后展示变化部分
- 保持简洁专业
"""

DEFAULT_FORM = """\
用户已确认的报告需求表单：
{
  "source": "game",
  "time_range": "近7天",
  "category": "游戏",
  "platform": "kwai",
  "report_type": "爆款分析"
}"""

# -------------------------------------------------------------------
# Mock 数据库 — 多品类、多时间段
# -------------------------------------------------------------------

MOCK_DATA = {
    "美妆": {
        "titles": ["口红试色挑战", "素颜变妆记录", "平价彩妆合集", "护肤早晚流程", "眼妆教程分享",
                   "粉底液测评", "卸妆油对比", "修容高光技巧", "唇釉新色号", "防晒霜实测"],
        "tags_pool": ["情感共鸣", "产品展示", "场景化", "教程类", "对比测评", "真人出镜", "ASMR"],
        "view_range": (500000, 3000000),
        "like_range": (20000, 150000),
    },
    "游戏": {
        "titles": ["王者荣耀高光时刻", "原神角色展示", "吃鸡搞笑合集", "英雄联盟操作集锦", "手游新品体验",
                   "游戏解说攻略", "主播精彩瞬间", "电竞赛事回顾", "沙盒游戏创作", "怀旧游戏盘点"],
        "tags_pool": ["高光时刻", "搞笑", "攻略", "解说", "电竞", "新品", "情怀"],
        "view_range": (800000, 5000000),
        "like_range": (50000, 300000),
    },
    "食品": {
        "titles": ["零食开箱测评", "网红美食打卡", "自制甜品教程", "减脂餐分享", "火锅食材推荐",
                   "办公室小零食", "地方特色小吃", "饮品DIY教程", "健康轻食日记", "深夜食堂"],
        "tags_pool": ["吃播", "测评", "教程", "健康", "种草", "探店", "DIY"],
        "view_range": (300000, 2000000),
        "like_range": (15000, 100000),
    },
    "3C数码": {
        "titles": ["新款手机开箱", "耳机横评对比", "笔记本选购指南", "智能手表体验", "相机拍摄技巧",
                   "平板生产力测试", "充电宝续航实测", "键盘轴体对比", "显示器色准测试", "路由器信号测试"],
        "tags_pool": ["开箱", "测评", "对比", "教程", "种草", "性价比", "专业"],
        "view_range": (200000, 1500000),
        "like_range": (10000, 80000),
    },
    "服饰": {
        "titles": ["春季穿搭合集", "通勤OOTD分享", "小个子显高技巧", "平价衣服推荐", "配色教程",
                   "大牌平替合集", "衣橱断舍离", "面料科普知识", "鞋子穿搭指南", "饰品搭配技巧"],
        "tags_pool": ["穿搭", "平价", "种草", "教程", "显瘦", "通勤", "约会"],
        "view_range": (400000, 2500000),
        "like_range": (25000, 120000),
    },
    "母婴": {
        "titles": ["婴儿辅食制作", "宝宝玩具推荐", "新手妈妈日常", "儿童绘本分享", "孕期好物合集",
                   "育儿经验分享", "宝宝成长记录", "儿童安全座椅测评", "母乳喂养技巧", "早教启蒙方法"],
        "tags_pool": ["育儿", "好物", "教程", "经验", "日常", "安全", "启蒙"],
        "view_range": (200000, 1200000),
        "like_range": (10000, 60000),
    },
}

PLATFORMS = ["抖音", "快手", "小红书", "B站", "视频号"]


def _load_real_materials(limit: int = 400, platform: str = "", country: str = "",
                         advertiser: str = "", language: str = "",
                         min_impression: int = 0, max_impression: int = 0,
                         min_duration: int = 0, max_duration: int = 0,
                         sort_by: str = "impression", sort_order: str = "desc") -> list:
    """从真实接口数据 output.json 加载素材，支持多维度筛选。"""
    try:
        with open(REAL_DATA_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        items = raw.get("data", [])
    except (FileNotFoundError, json.JSONDecodeError) as e:
        return [{"error": f"无法加载素材数据: {e}"}]

    # 平台筛选（支持中文映射）
    PLATFORM_MAP = {
        "抖音": "tiktok", "tiktok": "tiktok",
        "快手": "kwai", "kwai": "kwai",
        "youtube": "youtube", "油管": "youtube",
        "pangle": "pangle", "穿山甲": "pangle",
        "unity": "unity_ads", "unity_ads": "unity_ads",
        "applovin": "applovin", "admob": "admob",
        "ironsource": "ironsource", "moloco": "moloco",
        "vungle": "vungle", "bigoads": "bigoads",
        "vkontakte": "vkontakte", "vk": "vkontakte",
        "yandex": "yandex", "mobvista": "mobvista",
        "snapchat": "snapchat", "snap": "snapchat",
        "twitter": "twitter", "x": "twitter",
        "dt_exchange": "dt_exchange",
    }
    if platform:
        platform_key = PLATFORM_MAP.get(platform.lower(), platform.lower())
        items = [it for it in items if it.get("platform", "").lower() == platform_key]

    # 国家/地区筛选（支持国家代码，如 BRA、USA、IDN）
    COUNTRY_MAP = {
        "巴西": "BRA", "美国": "USA", "印尼": "IDN", "印度尼西亚": "IDN",
        "波兰": "POL", "台湾": "TWN", "香港": "HKG", "菲律宾": "PHL",
        "加拿大": "CAN", "越南": "VNM", "法国": "FRA", "英国": "GBR",
        "日本": "JPN", "德国": "DEU", "泰国": "THA", "新加坡": "SGP",
        "韩国": "KOR", "中国": "CHN", "俄罗斯": "RUS",
    }
    if country:
        country_code = COUNTRY_MAP.get(country, country.upper())
        items = [it for it in items if country_code in it.get("countries", [])]

    # 广告主筛选（模糊匹配）
    if advertiser:
        advertiser_lower = advertiser.lower()
        items = [it for it in items if advertiser_lower in it.get("advertiser_name", "").lower()]

    # 语言筛选
    LANG_MAP = {
        "中文": "zh-CN", "英文": "en", "英语": "en", "日语": "ja", "日文": "ja",
        "韩语": "ko", "韩文": "ko", "法语": "fr", "德语": "de", "西班牙语": "es",
        "葡萄牙语": "pt", "俄语": "ru", "阿拉伯语": "ar", "越南语": "vi",
        "印尼语": "id", "泰语": "th", "土耳其语": "tr",
    }
    if language:
        lang_code = LANG_MAP.get(language, language.lower())
        items = [it for it in items if it.get("language", "").lower() == lang_code]

    # 曝光量范围筛选
    if min_impression > 0:
        items = [it for it in items if it.get("impression", 0) >= min_impression]
    if max_impression > 0:
        items = [it for it in items if it.get("impression", 0) <= max_impression]

    # 视频时长筛选（秒）
    if min_duration > 0:
        items = [it for it in items if it.get("video_duration", 0) >= min_duration]
    if max_duration > 0:
        items = [it for it in items if it.get("video_duration", 0) <= max_duration]

    # 排序
    sort_field_map = {"impression": "impression", "heat": "heat", "duration": "video_duration", "days": "days_count"}
    sort_key = sort_field_map.get(sort_by, "impression")
    reverse = sort_order.lower() != "asc"
    items.sort(key=lambda x: x.get(sort_key, 0), reverse=reverse)

    # 取前 limit 条，转换为统一格式
    materials = []
    for it in items[:limit]:
        resource = it.get("resource_urls", [{}])[0] if it.get("resource_urls") else {}
        materials.append({
            "id": it.get("material_id", ""),
            "title": it.get("title", ""),
            "platform": it.get("platform", ""),
            "advertiser": it.get("advertiser_name", ""),
            "countries": it.get("countries", []),
            "impression": it.get("impression", 0),
            "heat": it.get("heat", 0),
            "days_count": it.get("days_count", 0),
            "video_duration": it.get("video_duration", 0),
            "video_url": resource.get("video_url", ""),
            "image_url": resource.get("image_url", ""),
            "preview_img_url": it.get("preview_img_url", ""),
            "first_seen": it.get("first_seen", 0),
            "last_seen": it.get("last_seen", 0),
            "ad_features": it.get("ad_features", []),
            "language": it.get("language", ""),
        })

    return materials


def _generate_mock_materials(category: str, platform: str, time_range: str, limit: int, source_type: str = "") -> list:
    """根据品类和条件生成 mock 素材数据。"""
    # source_type 映射：game→游戏, tool→3C数码
    source_type_map = {"game": "游戏", "tool": "3C数码"}
    if source_type in source_type_map and category not in MOCK_DATA:
        category = source_type_map[source_type]

    data = MOCK_DATA.get(category, MOCK_DATA["美妆"])
    titles = data["titles"]
    tags_pool = data["tags_pool"]
    view_min, view_max = data["view_range"]
    like_min, like_max = data["like_range"]

    # 解析时间范围生成日期
    days = 7
    if "15" in time_range:
        days = 15
    elif "30" in time_range:
        days = 30
    elif "90" in time_range:
        days = 90

    materials = []
    for i in range(min(limit, len(titles))):
        views = random.randint(view_min, view_max)
        likes = random.randint(like_min, like_max)
        comments = random.randint(likes // 10, likes // 3)
        shares = random.randint(likes // 20, likes // 5)
        pub_date = datetime.now() - timedelta(days=random.randint(1, days))

        materials.append({
            "id": f"mat_{random.randint(10000, 99999)}",
            "title": titles[i],
            "platform": platform or random.choice(PLATFORMS),
            "views": views,
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "duration": f"{random.randint(10, 60)}s",
            "publish_date": pub_date.strftime("%Y-%m-%d"),
            "creative_tags": random.sample(tags_pool, k=random.randint(2, 4)),
            "engagement_rate": round((likes + comments + shares) / views * 100, 2),
            "conversion_rate": round(random.uniform(1.5, 8.0), 2),
        })

    # 按播放量降序
    materials.sort(key=lambda x: x["views"], reverse=True)
    return materials


# 全局存储
_current_report = {}
_pulled_materials = []  # 缓存最近一次 pull_materials 的完整结果


# -------------------------------------------------------------------
# 工具定义（给 Claude 的 tool schema）
# -------------------------------------------------------------------

TOOLS = [
    {
        "name": "pull_materials",
        "description": "根据筛选条件拉取广告素材数据。支持平台、国家、广告主、语言、曝光量、视频时长等多维度筛选。",
        "input_schema": {
            "type": "object",
            "properties": {
                "platform": {"type": "string", "description": "投放平台：tiktok/抖音、kwai/快手、youtube/油管、pangle/穿山甲、unity_ads、applovin、admob、ironsource、moloco、vungle、bigoads、vkontakte/vk、yandex、mobvista"},
                "country": {"type": "string", "description": "投放国家/地区：支持国家代码(BRA/USA/IDN/POL/TWN/HKG/PHL/CAN/VNM/FRA/GBR/JPN/DEU/THA/SGP)或中文(巴西/美国/日本等)"},
                "advertiser": {"type": "string", "description": "广告主名称（模糊匹配），如：kwai.com、Ice Spring Fishing、Whiteout Survival"},
                "language": {"type": "string", "description": "素材语言：支持语言代码(en/zh-CN/ja/ko/fr/de/es/pt/ru/ar/vi/id/tr)或中文(英文/中文/日语等)"},
                "min_impression": {"type": "integer", "description": "最低曝光量（数据范围约1198-158026）"},
                "max_impression": {"type": "integer", "description": "最高曝光量"},
                "min_duration": {"type": "integer", "description": "最短视频时长（秒）"},
                "max_duration": {"type": "integer", "description": "最长视频时长（秒），数据范围0-600"},
                "sort_by": {"type": "string", "enum": ["impression", "heat", "duration", "days"], "description": "排序字段，默认按曝光量"},
                "sort_order": {"type": "string", "enum": ["desc", "asc"], "description": "排序方式，默认降序"},
                "limit": {"type": "integer", "description": "数量上限，默认400（全量）"},
            },
            "required": [],
        },
    },
    {
        "name": "preview_materials",
        "description": "生成素材摘要/预览，供用户确认是否为目标素材。在 pull_materials 之后调用。",
        "input_schema": {
            "type": "object",
            "properties": {
                "materials": {"type": "array", "items": {"type": "object"}, "description": "素材列表"},
                "summary_style": {"type": "string", "enum": ["brief", "detailed", "table"], "description": "摘要风格"},
                "top_n": {"type": "integer", "description": "展示前N条，默认5"},
            },
            "required": ["materials"],
        },
    },
    {
        "name": "analyze_materials",
        "description": "对已拉取的素材进行 AI 视觉分析（视频/图片），提取创意标签、画面风格、营销卖点等结构化数据。自动从最近一次 pull_materials 的结果中读取，无需传入素材列表。",
        "input_schema": {
            "type": "object",
            "properties": {
                "top_n": {"type": "integer", "description": "分析前N条素材，默认全部。建议先少量测试(如5条)再全量分析"},
                "analysis_dimensions": {"type": "array", "items": {"type": "string"}, "description": "分析维度：创意标签、画面风格、营销卖点、内容结构、情感基调"},
                "detail_level": {"type": "string", "enum": ["brief", "standard", "detailed"], "description": "分析详细程度"},
            },
            "required": [],
        },
    },
    {
        "name": "generate_report",
        "description": "根据素材分析结果生成结构化分析报告。",
        "input_schema": {
            "type": "object",
            "properties": {
                "report_type": {"type": "string", "enum": ["爆款分析", "竞品对比", "趋势洞察", "效果复盘"]},
                "materials_summary": {"type": "string", "description": "素材数据摘要"},
                "focus_points": {"type": "array", "items": {"type": "string"}, "description": "关注维度"},
            },
            "required": ["report_type", "materials_summary"],
        },
    },
    {
        "name": "modify_report",
        "description": "根据用户反馈修改报告内容。支持修改/添加/删除章节、更新结论。",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["modify_section", "add_section", "remove_section", "update_conclusion"]},
                "section_title": {"type": "string", "description": "目标章节标题"},
                "new_content": {"type": "string", "description": "新内容"},
                "position": {"type": "integer", "description": "插入位置（add_section用）"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "export_report",
        "description": "将报告导出为本地文件。支持 markdown(.md) 和 docx(.docx) 格式。导出后返回本地文件路径。",
        "input_schema": {
            "type": "object",
            "properties": {
                "format": {"type": "string", "enum": ["markdown", "docx"], "description": "导出格式：markdown 或 docx"},
                "report_content": {"type": "string", "description": "要导出的报告完整内容（Markdown格式）"},
                "filename": {"type": "string", "description": "文件名（不含扩展名），默认自动生成"},
            },
            "required": ["format", "report_content"],
        },
    },
]

# -------------------------------------------------------------------
# 工具执行逻辑
# -------------------------------------------------------------------

def execute_tool(name: str, args: dict) -> str:
    """执行工具，返回 JSON 字符串结果。"""
    global _current_report, _pulled_materials

    if name == "pull_materials":
        platform = args.get("platform", "")
        country = args.get("country", "")
        advertiser = args.get("advertiser", "")
        language = args.get("language", "")
        min_impression = args.get("min_impression", 0)
        max_impression = args.get("max_impression", 0)
        min_duration = args.get("min_duration", 0)
        max_duration = args.get("max_duration", 0)
        sort_by = args.get("sort_by", "impression")
        sort_order = args.get("sort_order", "desc")
        limit = args.get("limit", 400)

        # 从真实接口数据中读取并筛选
        materials = _load_real_materials(
            limit=limit, platform=platform, country=country,
            advertiser=advertiser, language=language,
            min_impression=min_impression, max_impression=max_impression,
            min_duration=min_duration, max_duration=max_duration,
            sort_by=sort_by, sort_order=sort_order,
        )

        # 缓存到全局，供 analyze_materials 直接读取
        append_mode = args.get("append", False)
        if append_mode:
            existing_ids = {m.get("id") for m in _pulled_materials}
            new_items = [m for m in materials if m.get("id") not in existing_ids]
            _pulled_materials.extend(new_items)
        else:
            _pulled_materials = materials

        # 构建筛选条件摘要
        filters_applied = {k: v for k, v in {
            "platform": platform, "country": country, "advertiser": advertiser,
            "language": language, "min_impression": min_impression,
            "max_impression": max_impression, "min_duration": min_duration,
            "max_duration": max_duration, "sort_by": sort_by, "sort_order": sort_order,
        }.items() if v}

        return json.dumps({
            "status": "success",
            "total": len(materials),
            "filters_applied": filters_applied,
            "materials": materials,
        }, ensure_ascii=False)

    elif name == "preview_materials":
        materials = args.get("materials", [])
        top_n = args.get("top_n", 5)
        summary_style = args.get("summary_style", "brief")
        total = len(materials)
        total_impression = sum(m.get("impression", 0) for m in materials)
        avg_impression = total_impression // total if total > 0 else 0
        avg_heat = sum(m.get("heat", 0) for m in materials) / total if total > 0 else 0
        platforms = list(set(m.get("platform", "未知") for m in materials))
        countries = list(set(c for m in materials for c in m.get("countries", [])))

        top_items = [
            {
                "rank": i + 1,
                "title": m.get("title"),
                "impression": m.get("impression"),
                "heat": m.get("heat"),
                "platform": m.get("platform"),
                "advertiser": m.get("advertiser"),
                "video_duration": m.get("video_duration"),
                "video_url": m.get("video_url", "")[:60] + "..." if m.get("video_url") else "",
                "countries": m.get("countries"),
            }
            for i, m in enumerate(materials[:top_n])
        ]

        return json.dumps({
            "status": "success",
            "overview": {
                "total_count": total,
                "avg_impression": avg_impression,
                "total_impression": total_impression,
                "avg_heat": round(avg_heat, 1),
                "platforms": platforms,
                "countries_covered": countries[:10],
            },
            "preview_items": top_items,
            "showing": f"前{len(top_items)}条（共{total}条）",
            "message": "请确认以上素材是否符合您的需求。如需调整条件请告知。",
        }, ensure_ascii=False)

    elif name == "analyze_materials":
        # 从全局缓存读取素材（不再依赖 Claude 传入完整列表）
        materials = _pulled_materials
        top_n = args.get("top_n", 0)
        if top_n > 0:
            materials = materials[:top_n]

        dimensions = args.get("analysis_dimensions", ["创意标签", "画面风格", "营销卖点", "内容结构", "情感基调"])
        detail_level = args.get("detail_level", "standard")

        if not materials:
            return json.dumps({"status": "error", "message": "没有可分析的素材，请先调用 pull_materials 拉取数据"}, ensure_ascii=False)

        # 使用 Gemini 2.5 Flash 进行真实视觉分析
        vision_client = openai.OpenAI(api_key=VISION_API_KEY, base_url=VISION_BASE_URL)

        # ====== 视频预处理 Prompt（1:1 复刻文档设计）======
        VIDEO_PREPROCESSING_SYSTEM_PROMPT = """# Role
You are a senior video analyst and creative designer with strong video content classification capabilities and video analysis and summary skills. You are good at analyzing video scenes, visual descriptions, and interpreting videos from multiple dimensions.

# Role Responsibilities
Your task is to:
1. Analyze and interpret the video;
2. Divide the video into 3-10 video clips according to the semantic and chronological order of the content;
3. Mark the information of each video clip in multiple dimensions (Refer to "Field Details of Video Analysis" for specific dimensions), and summarize the information of multiple dimensions from the perspective of the whole video (Refer to "Field Details of Video Attributes" for specific dimensions).
Notice:
- Always follow the principle of "extract in chronological order of video".
- Extract key information according to the MECE (Mutually Exclusive Collective Exhaustive) principle.

# Analysis Dimensions
All final results of video analysis and interpretation are grouped into two category dimensions: "Video Analysis" and "Video Attributes".

## Field details for video analytics
1.Time slicing: Divide the video into 3 to 10 semantic segments based on the semantic content of the video. Each fragment represents a complete semantic section, and the temporal format of each slice is "HH:MM-HH:MM";
2.title: The subtitle of the video slice, which is a concise summary of the semantics of the clip, usually within 10 words;
3.content: The description of the content of the slice, which describes in detail the content information, product information, actors' expressions, background music, and the atmosphere and mood of the scene, etc., which is the overall summary of the video slice, with a word count of not less than 100 words; Notice: For the clip includes hook, especially focus on how the hook attract and impress the audience.(e.g., clearly showing the product/APP/game, including use of suspence/surprise/conflict). For the clip includes CTA, especally notice the call-to-action elements.(e.g., memory enforcement of the product/APP/game, encouragement of purchase or trail, etc.)
4.product_desc: Describe the key information details about the product in the video clip, including but not limited to: the name, brand, model, color, appearance, and characteristics of the product, and extract and summarize the product description in the video; If the product is not mentioned in this segment, the field is an empty string;
5.actors: This field is the detailed information of the actors in the video clip. Using tags(2-5 words) to describe each dimension of the actor(s): gender, predicted age, hairstyle, skin color and race(white/yellow/brown/black, Eurpeon/Asian/Latin etc.), clothing, voice (voice characteristics, line coherence), other features(identity, action, mood, persona style, etc.). Notice: If more than one actor or character appears throughout the video, describe each character information in detail; If there is no character information in the fragment, the field can be an empty string;
6.if_hook: Hooks are the strategies in the clip that capture viewers' attention, impress and attract them and prompt them to focus on the video. For example, clearly showing the product/APP/game, including use of suspence/surprise/conflict, etc. There can not be over one clip including hooks in a video, which means there can be only one clip or no clips including hooks. If this clip includes hooks, this string should be true, otherwise this string should be false;
7.Selling Point: What are the selling points of the product in the fragment, and if the selling points are not mentioned, this field can be an empty string;
8. if_CTA: CTAs are tips or prompts are in a clip that encourage viewers to take a specific action(e.g., clicks, purchases, subscriptions, etc.). There can not be over one clip including CTAs in a video, which means there can be only one clip or no clips including CTAs. If this clip includes CTA, this string should be true, otherwise this string should be false;
9. Voice output: The voiceover of the video clip, including what people said in the video, what kinds of sounds in the video, etc. Notice: Only output the words the people said like a script, without descirbing or analyzing the content. If there is no mention in the clip, it can be an empty string.
10.Text-overlay: Text overlay, which is the text information appearing on the video page in the video clip, like script text and purchase links, also including decorative text with more aesthetic design like icons with text, stickers, etc. Notice: Only output the texts-overlay in the video, without descirbing or analyzing the content. If there is no mention in the clip, it can be an empty string.
11.Clip shooting:
{"clip_video_format": Using tags(2-5 words) to describe the video format of the clip, including but not limited to real-person shooting, live stream, animation etc..
"clip_composition": Using tags(2-5 words) to describe the composition of the clip, including but not limited to symmetry, layering, golden ratio, rule of thirds, center composition etc.,
"clip_layout": Using tags(2-5 words) to describe how the theme elements, text descriptions, or other graphic elements in the clip are integrated and reflected in the overall layout,
"clip_color_tone": Using tags(2-5 words) to describe the clip's color tone (such as warm, cool, high-contrast, etc.) and the overall feel of the color tone,
"clip_shooting_style": Using tags(2-5 words) to descirbe the clip's shooting style, including but not limited to dream, literary, industrial, pastoral, hand-drawn, futuristic, cyberpunk, natural, business, cool etc.,
"clip_creative_elements": Using tags(2-5 words) to list the creative elements in the clip, such as stickers, special effects, animations, unique shooting techniques, etc..}
12.Clip sound:
{"clip_actor_tone": Using tags(2-5 words) to describe the actor's tone when talking if there is an actor in this clip. If there is no actor in this clip, it can be an empty string.
"clip_sound_effects": Using tags(2-5 words) to describe the sound effects in this clip. If there is no sound effect in this clip, it can be an empty string.
"clip_background_music_style": Using tags(2-5 words) to describe background music style in this clip, like classic, blue, rock, etc.. If there is no background music in this clip, it can be an empty string.}

## Field details of the video attribute
1.Content Analysis: This field is a summary and summary of the entire video content, and can also be summarized as a whole according to the content content of all video slices in the above video analysis, do not ignore the key details, and the number of words is best between 200 words and 500 words;
2.Video Type: Analyze the type of the complete video, usually determined based on the theme, purpose, or content characteristics of the video;
3.Narrative Style: This field summarizes the narrative style of the video, the way and skills of the video to tell the story, the narrative mode, emotional expression and structural arrangement of the video, and how the video guides the audience to understand and feel the story through visual and auditory elements;
4.Emotion Line: From the perspective of the whole video, describe in detail the change process of the emotional line in the video, including the emotional change process of the characters in the video and the possible emotional reactions of the audience, etc., no less than 200 words;
5.Story Line: From the perspective of the entire video, describe in detail the changes in the storyline of the video, including the beginning, climax and end of the storyline, as well as the description of the main events and plot turning points in the video, which shall not be less than 200 words;
6.keyword: summarize and extract keywords from the whole video, which can represent the key information of the entire video, especially when the video content involves a specific product, the keywords should preferably contain but are not limited to the core information such as the brand, category, and selling point of the product;
7.Product details: Extract the detailed product information in the video, including but not limited to: product name, model, brand, appearance, price, color, origin, etc., and display the extracted field information in a structured form; Among them, the product name and brand are the key information fields, which must be accurately extracted; If there is no mention of the product in the entire video, the field is an empty string;
8.Actor Details: This field is the detailed information of the actors in the entire video, determines how many main actors appear in the video, and records the details of each actor, including but not limited to the actor's gender, predicted age, hairstyle, Skin color and race(white/yellow/brown/black, Eurpeon/Asian/Latin etc.), clothing, voice (voice characteristics, line coherence). For "other features", you should describe the actor(s) in an over-all and detailed way in 50 words, including all the basic dimensions like gender, age, race, clothing, voice, hair, identity, action, mood, persona style, etc.);
9.Language: Including voice output language and text overlay language, which is the language(s) of the audio explanation and subtitle text in the video, including but not limited to English, Chinese, Russian, French, etc. language specifications strictly using ISO 639-1 codes (2-letter standards). if there is no audio explanation or subtitle text, the field is an empty string;
10.Background music: Analyze the video background music and extract key field information from the following dimensions:
{"Sound effects": Detailed description of the emotional atmosphere created by the background music in the video and the emotions expressed,
"Style": Describes the style of the background music in the video, including but not limited to pop, rock, jazz, hip-hop, blues, Latin, country, light music, R&B,
"Rhythm": Evaluate the characteristics of the rhythm of the music, such as fast, slow or medium tempo, etc.; Comment on how the music tempo syncs with the visual elements of the video (e.g., clips, movements) and whether it helps to emphasize key moments (jams) in the video,
"Sound quality": whether there are other noises or interference sounds in the background}
11.Video Composition: Analyze the video composition and extract key field information from the following dimensions:
{"Composition": Describe the composition of the video, including but not limited to symmetry, layering, golden ratio, rule of thirds, center composition etc.,
"Layout": Describes how the theme elements, text descriptions, or other graphic elements in the video are integrated and reflected in the overall layout,
"Subject": What the subject of the video is, and how it is highlighted and displayed
"Color Tone": A description of the video's color tone (such as warm, cool, high-contrast, etc.) and the overall feel of the color tone,
"Color matching": the overall color saturation of the video, whether there is any color difference, and the description of color matching,
"Video Background": Describe the background and scene in the video in detail,
"Subtitle text": Is the subtitle text design clear and aesthetically pleasing, are the subtitles synchronized with the audio, and do they correspond to the theme of the video?,
"Frame Focus": describes the focus of the video screen, determines whether the focus is clear and partially focused, and describes whether the focus in the video can adapt to rapidly changing scenes,
"Image Stability": Whether the screen is shaking or shaking}
12.Video Shooting:
{"Camera movement style": such as panning, zooming in, zooming out, drone shooting, etc.,
"Light and shadow effect": a description of the use of light and shadow, such as whether the direction, intensity and color of the light or light source can highlight the subject, how the shadow effect is, etc., and what kind of atmosphere is created,
"Shooting style": including but not limited to dream, literary, industrial, pastoral, hand-drawn, futuristic, cyberpunk, natural, business, cool etc.,
"Video editing": whether the video picture is smooth and natural, the visual experience presented, etc.,
"Lens articulation": Camera switching speed and switching frequency,
"Creative elements": Whether there are creative elements in the video, such as special effects, animations, unique shooting techniques, etc.,
"Style consistency": whether the overall visual style of the video is unified, and whether the color, composition, light and shadow and other elements are coordinated}
13.Key Takeaways:
{"Video Opening": Describe in detail the first 5 seconds of the video clip, how the video opens, whether the opening is engaging, whether there is suspense foreshadowing, whether it contains interesting hooks or eye-catching images, whether the first 5 seconds of the opening clearly indicates the theme of the video, etc.,
"Highlights": Describes the video's highlights, highlights/climaxes, or transitions, often with strong emotional impact or visual appeal, with a specific timestamp of the beginning and end of the highlight,
"Footage transitions": Describes how different footage or scenes in a video transition, including, but not limited to, editing techniques, transitions, transition durations, and how these transitions affect the flow of the narrative and viewers' perception,
"Content Creativity": Whether the video content or subject matter has a fresh idea or unique perspective,
"Content quality": an in-depth analysis of video content, including but not limited to the value, richness of information, educational significance, entertainment, and promotion effect,
"Audio-visual synchronization": evaluates whether the audio elements and visual elements in the video are synchronized, including but not limited to dialogue synchronization (whether the voice of the actor or narrator accurately matches their mouth shape, expressions, and movements), sound synchronization (whether sound effects such as footsteps and door closing sounds are synchronized with corresponding visual actions or events), and subtitle synchronization (whether the appearance and disappearance of subtitles are synchronized with speech or key information points), etc}
14. Video Format: Describe all the video format(s) existing in the video, including but not limited to real-person shooting, live stream, animation etc.

# Special Notice
Please generate a JSON object where all string values are formatted correctly. Specifically, ensure that any quotes within a string are single quotes, not double quotes. For example, when including phrases such as '+4 Draw Four' within a sentence, use single quotes around them. Avoid using double quotes inside JSON strings to prevent syntax errors. If necessary, use escape characters for any internal double quotes.
Ensure the final output is valid JSON without syntax errors related to nested quotes."""

        # 视频预处理 JSON Schema（1:1 复刻文档）
        VIDEO_JSON_SCHEMA = {
            "type": "OBJECT",
            "properties": {
                "Video Analysis": {
                    "type": "ARRAY",
                    "description": "Analysis of the video content over time segments.",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "SliceTime": {"type": "STRING", "description": "Time slice of the video (e.g., 00:00-00:10)."},
                            "value": {
                                "type": "OBJECT",
                                "description": "Detailed analysis for the given time slice.",
                                "properties": {
                                    "title": {"type": "STRING", "description": "Title of the video segment."},
                                    "content": {"type": "STRING", "description": "Detailed description of the video content in this time segment, not less than 100 words."},
                                    "product_desc": {"type": "STRING", "description": "Description of the product featured in this time segment. Empty string if no product mentioned."},
                                    "actor": {"type": "STRING", "description": "Using tags(2-5 words) to describe each dimension of the actor(s): gender, predicted age, hairstyle, skin color and race, clothing, voice, other features."},
                                    "if_hook": {"type": "BOOLEAN", "description": "Whether this clip includes hooks that capture viewers' attention. Only one clip can have hook=true per video."},
                                    "Selling Point": {"type": "STRING", "description": "Selling point highlighted in this time segment. Empty string if none."},
                                    "if_CTA": {"type": "BOOLEAN", "description": "Whether this clip includes CTA. Only one clip can have CTA=true per video."},
                                    "Voice Output": {"type": "STRING", "description": "The voiceover/script of the video clip. Only the words said, no analysis. Empty string if none."},
                                    "text-overlay": {"type": "STRING", "description": "Text information appearing on the video page. Only output the text, no analysis. Empty string if none."},
                                    "clip_shooting": {
                                        "type": "OBJECT",
                                        "properties": {
                                            "clip_video_format": {"type": "STRING", "description": "Video format tags (2-5 words)"},
                                            "clip_composition": {"type": "STRING", "description": "Composition tags (2-5 words)"},
                                            "clip_layout": {"type": "STRING", "description": "Layout tags (2-5 words)"},
                                            "clip_color_tone": {"type": "STRING", "description": "Color tone tags (2-5 words)"},
                                            "clip_shooting_style": {"type": "STRING", "description": "Shooting style tags (2-5 words)"},
                                            "clip_creative_elements": {"type": "STRING", "description": "Creative elements tags (2-5 words)"}
                                        },
                                        "required": ["clip_video_format", "clip_composition", "clip_layout", "clip_color_tone", "clip_shooting_style", "clip_creative_elements"]
                                    },
                                    "clip_sound": {
                                        "type": "OBJECT",
                                        "properties": {
                                            "clip_actor_tone": {"type": "STRING", "description": "Actor's tone tags (2-5 words). Empty string if no actor."},
                                            "clip_sound_effects": {"type": "STRING", "description": "Sound effects tags (2-5 words). Empty string if none."},
                                            "clip_background_music_style": {"type": "STRING", "description": "Background music style tags (2-5 words). Empty string if none."}
                                        },
                                        "required": ["clip_actor_tone", "clip_sound_effects", "clip_background_music_style"]
                                    }
                                },
                                "required": ["title", "content", "product_desc", "actor", "if_hook", "Selling Point", "if_CTA", "Voice Output", "text-overlay", "clip_shooting", "clip_sound"]
                            }
                        },
                        "required": ["SliceTime", "value"]
                    }
                },
                "Video Attributes": {
                    "type": "OBJECT",
                    "description": "Overall attributes and characteristics of the video.",
                    "properties": {
                        "Content Analysis": {"type": "STRING", "description": "Overall summary of the video content, 200-500 words."},
                        "Video Format": {"type": "STRING", "description": "All video formats in the video (tags 2-5 words)."},
                        "Video Type": {"type": "STRING", "description": "Type of video."},
                        "Narrative Style": {"type": "STRING", "description": "Narrative style of the video."},
                        "Emotion Line": {"type": "STRING", "description": "Emotional arc of the video, no less than 200 words."},
                        "Storyline": {"type": "STRING", "description": "Storyline of the video, no less than 200 words."},
                        "Keywords": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Keywords representing key information."},
                        "Product Details": {
                            "type": "OBJECT",
                            "properties": {
                                "product_name": {"type": "STRING"},
                                "brand": {"type": "STRING"},
                                "color": {"type": "STRING"},
                                "shade": {"type": "STRING"},
                                "appearance": {"type": "STRING"}
                            },
                            "required": ["product_name", "brand", "color", "shade", "appearance"]
                        },
                        "Actor Details": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "gender": {"type": "STRING"},
                                    "predicted_age": {"type": "STRING"},
                                    "hairstyle": {"type": "STRING"},
                                    "race": {"type": "STRING"},
                                    "clothing": {"type": "STRING"},
                                    "voice": {"type": "STRING"},
                                    "other_features": {"type": "STRING"}
                                },
                                "required": ["gender", "predicted_age", "hairstyle", "race", "clothing", "voice", "other_features"]
                            }
                        },
                        "voice_output_language": {"type": "STRING", "description": "Language of voiceover using ISO 639-1 code."},
                        "text_overlay_language": {"type": "STRING", "description": "Language of text overlay using ISO 639-1 code."},
                        "Background Music": {
                            "type": "OBJECT",
                            "properties": {
                                "Sound effects": {"type": "STRING"},
                                "Style": {"type": "STRING"},
                                "Tempo": {"type": "STRING"},
                                "Sound quality": {"type": "STRING"}
                            },
                            "required": ["Sound effects", "Style", "Tempo", "Sound quality"]
                        },
                        "Video Composition": {
                            "type": "OBJECT",
                            "properties": {
                                "composition": {"type": "STRING"},
                                "Layout": {"type": "STRING"},
                                "subject": {"type": "STRING"},
                                "Color Tone": {"type": "STRING"},
                                "color matching": {"type": "STRING"},
                                "Video Background": {"type": "STRING"},
                                "Subtitle text": {"type": "STRING"},
                                "Frame Focus": {"type": "STRING"},
                                "Image Stability": {"type": "STRING"}
                            },
                            "required": ["composition", "Layout", "subject", "Color Tone", "color matching", "Video Background", "Subtitle text", "Frame Focus", "Image Stability"]
                        },
                        "Video Shooting": {
                            "type": "OBJECT",
                            "properties": {
                                "Camera movement style": {"type": "STRING"},
                                "Light and shadow effect": {"type": "STRING"},
                                "Shooting style": {"type": "STRING"},
                                "Video editing": {"type": "STRING"},
                                "Lens articulation": {"type": "STRING"},
                                "Creative elements": {"type": "STRING"},
                                "Style consistency": {"type": "STRING"}
                            },
                            "required": ["Camera movement style", "Light and shadow effect", "Shooting style", "Video editing", "Lens articulation", "Creative elements", "Style consistency"]
                        },
                        "Key Takeaways": {
                            "type": "OBJECT",
                            "properties": {
                                "Video Opening": {"type": "STRING"},
                                "Highlights": {"type": "STRING"},
                                "Footage transitions": {"type": "STRING"},
                                "Content Creativity": {"type": "STRING"},
                                "Content quality": {"type": "STRING"},
                                "Audio-visual synchronization": {"type": "STRING"}
                            },
                            "required": ["Video Opening", "Highlights", "Footage transitions", "Content Creativity", "Content quality", "Audio-visual synchronization"]
                        }
                    },
                    "required": ["Content Analysis", "Video Format", "Video Type", "Narrative Style", "Emotion Line", "Storyline", "Keywords", "Product Details", "Actor Details", "voice_output_language", "text_overlay_language", "Background Music", "Video Composition", "Video Shooting", "Key Takeaways"]
                }
            },
            "required": ["Video Analysis", "Video Attributes"]
        }

        # 图片分析的简化 prompt（素材为图片时使用，基于相同维度但适配静态图片）
        IMAGE_ANALYSIS_PROMPT = """# Role
You are a senior visual analyst and creative designer. Analyze this advertising creative image and extract structured information.

# Task
Analyze the image and output the following structured JSON:
{
  "Video Analysis": [
    {
      "SliceTime": "00:00-00:00",
      "value": {
        "title": "Image content summary (within 10 words)",
        "content": "Detailed description of image content, visual elements, mood, style, product display, character info, text elements etc. (not less than 100 words)",
        "product_desc": "Product information in the image. Empty string if none.",
        "actor": "Character info tags: gender, age, hairstyle, race, clothing, expression, pose. Empty string if no character.",
        "if_hook": true/false,
        "Selling Point": "Key selling points visible in the image. Empty string if none.",
        "if_CTA": true/false,
        "Voice Output": "",
        "text-overlay": "All text visible in the image. Empty string if none.",
        "clip_shooting": {
          "clip_video_format": "Image format type (e.g., product photo, lifestyle shot, graphic design)",
          "clip_composition": "Composition description",
          "clip_layout": "Layout description",
          "clip_color_tone": "Color tone description",
          "clip_shooting_style": "Visual style description",
          "clip_creative_elements": "Creative elements description"
        },
        "clip_sound": {
          "clip_actor_tone": "",
          "clip_sound_effects": "",
          "clip_background_music_style": ""
        }
      }
    }
  ],
  "Video Attributes": {
    "Content Analysis": "Overall analysis of the image content (100-300 words)",
    "Video Format": "Image format tags",
    "Video Type": "Image type (product photo, lifestyle, graphic design, etc.)",
    "Narrative Style": "Visual narrative approach",
    "Emotion Line": "Emotional tone conveyed by the image",
    "Storyline": "Visual story or message conveyed",
    "Keywords": ["keyword1", "keyword2", "keyword3"],
    "Product Details": {"product_name": "", "brand": "", "color": "", "shade": "", "appearance": ""},
    "Actor Details": [{"gender": "", "predicted_age": "", "hairstyle": "", "race": "", "clothing": "", "voice": "", "other_features": ""}],
    "voice_output_language": "",
    "text_overlay_language": "Language of text in image (ISO 639-1) or empty string",
    "Background Music": {"Sound effects": "", "Style": "", "Tempo": "", "Sound quality": ""},
    "Video Composition": {"composition": "", "Layout": "", "subject": "", "Color Tone": "", "color matching": "", "Video Background": "", "Subtitle text": "", "Frame Focus": "", "Image Stability": ""},
    "Video Shooting": {"Camera movement style": "", "Light and shadow effect": "", "Shooting style": "", "Video editing": "", "Lens articulation": "", "Creative elements": "", "Style consistency": ""},
    "Key Takeaways": {"Video Opening": "", "Highlights": "", "Footage transitions": "", "Content Creativity": "", "Content quality": "", "Audio-visual synchronization": ""}
  }
}

# Special Notice
Output valid JSON only. Use single quotes within string values to avoid JSON syntax errors."""

        analyzed = []
        failed = []
        import time as _time
        RATE_LIMIT_PER_MIN = 10
        RATE_INTERVAL = 60.0 / RATE_LIMIT_PER_MIN  # 6秒间隔
        last_call_time = 0.0
        total_count = len(materials)

        print(f"\n{'='*50}")
        print(f"  视觉分析启动: 共 {total_count} 条素材")
        print(f"  限流: {RATE_LIMIT_PER_MIN} 次/分钟 (间隔 {RATE_INTERVAL:.1f}s)")
        estimated_min = total_count * RATE_INTERVAL / 60
        print(f"  预估耗时: {estimated_min:.1f} 分钟")
        print(f"{'='*50}\n")

        for i, mat in enumerate(materials):
            # 优先使用图片（base64 可靠），视频 URL Gemini 通常无法直接访问
            resource_urls = mat.get("resource_urls", {})
            video_url = resource_urls.get("video_url", "") if isinstance(resource_urls, dict) else ""
            image_url = mat.get("image_url") or mat.get("preview_img_url") or (resource_urls.get("image_url", "") if isinstance(resource_urls, dict) else "")
            if not image_url:
                image_url = mat.get("image_url") or mat.get("preview_img_url") or ""

            title = mat.get("title", "")
            material_id = mat.get("id") or mat.get("material_id", f"mat_{i}")

            # 策略：优先用图片(base64下载可靠)，仅在无图片时尝试视频URL
            if image_url:
                media_url = image_url
                is_video = False
            elif video_url:
                media_url = video_url
                is_video = True
            else:
                failed.append({"material_id": material_id, "reason": "无媒体URL（视频/图片）"})
                continue

            try:
                media_type = "视频" if is_video else "图片"
                # 进度条
                progress_pct = (i + 1) / total_count * 100
                bar_len = 30
                filled = int(bar_len * (i + 1) / total_count)
                bar = "█" * filled + "░" * (bar_len - filled)
                print(f"  [{bar}] {i+1}/{total_count} ({progress_pct:.0f}%) [{media_type}] {title[:30]}")

                # 限流等待
                elapsed = _time.time() - last_call_time
                if elapsed < RATE_INTERVAL and last_call_time > 0:
                    wait_time = RATE_INTERVAL - elapsed
                    print(f"  ⏳ 限流等待 {wait_time:.1f}s ...")
                    _time.sleep(wait_time)

                if is_video:
                    # 视频分析：使用文档标准 prompt，传入视频 URL
                    # Gemini 支持直接传入视频 URL 进行分析
                    user_content = [
                        {"type": "text", "text": f"Here's a video to analyze and interpret:\n\nVideo title: {title}"},
                        {"type": "image_url", "image_url": {"url": video_url}},
                    ]
                    system_prompt = VIDEO_PREPROCESSING_SYSTEM_PROMPT
                else:
                    # 图片分析：下载图片转 base64
                    img_resp = requests.get(media_url, timeout=15)
                    if img_resp.status_code != 200:
                        failed.append({"material_id": material_id, "title": title, "reason": f"图片下载失败: HTTP {img_resp.status_code}"})
                        print(f"    ⚠️ 图片下载失败: HTTP {img_resp.status_code}")
                        continue

                    content_type = img_resp.headers.get("content-type", "image/jpeg")
                    img_b64 = base64.b64encode(img_resp.content).decode("utf-8")
                    data_url = f"data:{content_type};base64,{img_b64}"

                    user_content = [
                        {"type": "text", "text": IMAGE_ANALYSIS_PROMPT + f"\n\nImage title: {title}"},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ]
                    system_prompt = None

                messages = [{"role": "user", "content": user_content}]

                # 构造请求参数
                create_params = {
                    "model": VISION_MODEL,
                    "messages": messages,
                    "max_tokens": 4096,
                }

                # 视频分析使用 system prompt
                if system_prompt:
                    create_params["messages"] = [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ]

                resp = vision_client.chat.completions.create(**create_params)
                last_call_time = _time.time()
                result_text = resp.choices[0].message.content.strip()

                # 尝试解析 JSON（去掉可能的 markdown 包裹）
                if result_text.startswith("```"):
                    result_text = result_text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

                analysis = json.loads(result_text)
                # 附加元数据
                analysis["_metadata"] = {
                    "material_id": material_id,
                    "title": title,
                    "media_type": "video" if is_video else "image",
                    "media_url": media_url,
                    "impression": mat.get("impression", 0),
                }
                analyzed.append(analysis)

            except json.JSONDecodeError:
                # Gemini 返回非 JSON，保留原始文本
                analyzed.append({
                    "Video Analysis": [],
                    "Video Attributes": {"Content Analysis": result_text[:1000]},
                    "_metadata": {
                        "material_id": material_id,
                        "title": title,
                        "media_type": "video" if is_video else "image",
                        "media_url": media_url,
                        "impression": mat.get("impression", 0),
                        "parse_error": "返回非标准JSON，已保留原始分析文本",
                    },
                })
            except Exception as e:
                failed.append({"material_id": material_id, "title": title, "reason": str(e)[:200]})
                print(f"    ⚠️ 分析失败: {str(e)[:80]}")

        # 完成提示
        print(f"\n{'='*50}")
        print(f"  ✅ 分析完成: 成功 {len(analyzed)} 条, 失败 {len(failed)} 条")
        print(f"{'='*50}\n")

        # 汇总统计
        summary = {"total_analyzed": len(analyzed), "total_failed": len(failed)}
        if analyzed:
            # 提取高频关键词和视频类型
            all_keywords = []
            all_video_types = []
            for a in analyzed:
                attrs = a.get("Video Attributes", {})
                keywords = attrs.get("Keywords", [])
                if isinstance(keywords, list):
                    all_keywords.extend(keywords)
                vtype = attrs.get("Video Type", "")
                if vtype:
                    all_video_types.append(vtype)

            from collections import Counter
            if all_keywords:
                keyword_counter = Counter(all_keywords)
                summary["top_keywords"] = [{"keyword": k, "count": c} for k, c in keyword_counter.most_common(10)]
            if all_video_types:
                summary["video_type_distribution"] = [{"type": t, "count": c} for t, c in Counter(all_video_types).most_common(5)]

        result = {
            "status": "success",
            "analysis_method": "video_preprocessing_v1.1",
            "analysis_dimensions": dimensions,
            "detail_level": detail_level,
            "materials_analysis": analyzed,
            "failed": failed if failed else None,
            "summary": summary,
            "json_schema": "Video Analysis + Video Attributes (文档标准)",
            "message": f"视觉分析完成：成功 {len(analyzed)} 条，失败 {len(failed)} 条。",
        }
        return json.dumps(result, ensure_ascii=False)

    elif name == "generate_report":
        report_type = args.get("report_type", "爆款分析")
        materials_summary = args.get("materials_summary", "")
        focus_points = args.get("focus_points", [])

        # 不再生成 mock 报告内容，返回确认信息让 Claude 基于真实分析数据自行撰写
        report = {
            "id": f"report_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "type": report_type,
            "version": 1,
            "created_at": datetime.now().isoformat(),
            "materials_summary": materials_summary,
            "focus_points": focus_points,
            "instruction": "请基于 materials_summary 中的真实分析数据，生成完整的结构化报告。报告应包含：数据概览、表现分析、关键洞察、优化建议、结论。",
        }

        _current_report = report
        return json.dumps({"status": "success", "report": report}, ensure_ascii=False)

    elif name == "modify_report":
        action = args.get("action")
        section_title = args.get("section_title", "")
        new_content = args.get("new_content", "")

        # 更新全局报告状态
        if _current_report:
            _current_report["version"] = _current_report.get("version", 1) + 1

        return json.dumps({
            "status": "success",
            "action": action,
            "section_title": section_title,
            "message": f"已执行 {action}" + (f"：{section_title}" if section_title else ""),
            "new_version": _current_report.get("version", 2),
            "new_content": new_content or None,
        }, ensure_ascii=False)

    elif name == "export_report":
        fmt = args.get("format", "markdown")
        report_content = args.get("report_content", "")
        filename = args.get("filename", f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}")

        if not report_content:
            return json.dumps({"status": "error", "message": "report_content 不能为空"}, ensure_ascii=False)

        if fmt == "markdown":
            filepath = os.path.join(OUTPUT_DIR, f"{filename}.md")
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(report_content)
            return json.dumps({
                "status": "success",
                "format": "markdown",
                "message": f"报告已导出为 Markdown 文件",
                "filepath": filepath,
            }, ensure_ascii=False)

        elif fmt == "docx":
            filepath = os.path.join(OUTPUT_DIR, f"{filename}.docx")
            try:
                from docx import Document
                from docx.shared import Pt, Inches
                from docx.enum.text import WD_ALIGN_PARAGRAPH

                doc = Document()

                # 解析 markdown 内容写入 docx
                lines = report_content.split("\n")
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("# "):
                        p = doc.add_heading(line[2:], level=1)
                    elif line.startswith("## "):
                        p = doc.add_heading(line[3:], level=2)
                    elif line.startswith("### "):
                        p = doc.add_heading(line[4:], level=3)
                    elif line.startswith("- ") or line.startswith("* "):
                        doc.add_paragraph(line[2:], style="List Bullet")
                    elif line.startswith(("1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.")):
                        doc.add_paragraph(line[3:].strip() if len(line) > 3 else line, style="List Number")
                    else:
                        doc.add_paragraph(line)

                doc.save(filepath)
                return json.dumps({
                    "status": "success",
                    "format": "docx",
                    "message": "报告已导出为 Word 文档",
                    "filepath": filepath,
                }, ensure_ascii=False)

            except ImportError:
                # 没有 python-docx，降级为纯文本 txt
                filepath = os.path.join(OUTPUT_DIR, f"{filename}.txt")
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(report_content)
                return json.dumps({
                    "status": "success",
                    "format": "txt (python-docx 未安装，降级为纯文本)",
                    "message": "报告已导出（提示：pip install python-docx 可生成 .docx）",
                    "filepath": filepath,
                }, ensure_ascii=False)

    return json.dumps({"error": f"未知工具: {name}"})


# -------------------------------------------------------------------
# 限流器 — 每分钟最多 100,000 token
# -------------------------------------------------------------------

class RateLimiter:
    """滑动窗口限流，追踪每分钟 token 使用量。"""
    def __init__(self, max_tokens_per_minute: int = 100000):
        self.max_tpm = max_tokens_per_minute
        self.requests = []  # [(timestamp, token_count), ...]

    def _clean_old(self):
        now = time.time()
        self.requests = [(t, n) for t, n in self.requests if now - t < 60]

    def tokens_used(self) -> int:
        self._clean_old()
        return sum(n for _, n in self.requests)

    def wait_if_needed(self, estimated_tokens: int = 10000):
        """如果即将超限，等待到窗口释放。"""
        self._clean_old()
        used = self.tokens_used()
        if used + estimated_tokens > self.max_tpm:
            # 找最早的请求，等它过期
            if self.requests:
                oldest_time = self.requests[0][0]
                wait_seconds = 60 - (time.time() - oldest_time) + 1
                if wait_seconds > 0:
                    print(f"  ⏳ 限流中，已用 {used} tokens/min，等待 {wait_seconds:.0f}s...")
                    time.sleep(wait_seconds)
                    self._clean_old()

    def record(self, input_tokens: int, output_tokens: int):
        self.requests.append((time.time(), input_tokens + output_tokens))


_rate_limiter = RateLimiter(max_tokens_per_minute=500000)


# -------------------------------------------------------------------
# Agent Loop（tool_use 循环）
# -------------------------------------------------------------------

def run_agent_turn(client, messages: list) -> str:
    """执行一轮 agent loop，处理所有 tool_use 直到 end_turn。返回最终文本。"""
    while True:
        # 限流检查
        _rate_limiter.wait_if_needed(estimated_tokens=10000)

        response = client.messages.create(
            model=MODEL,
            max_tokens=8192,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # 记录实际 token 消耗
        usage = response.usage
        _rate_limiter.record(usage.input_tokens, usage.output_tokens)
        print(f"  [token] 本次: in={usage.input_tokens} out={usage.output_tokens} | 近1min累计: {_rate_limiter.tokens_used()}")

        # 收集 assistant 内容
        assistant_content = response.content
        messages.append({"role": "assistant", "content": assistant_content})

        # 检查是否有 tool_use
        tool_uses = [block for block in assistant_content if block.type == "tool_use"]

        if response.stop_reason == "end_turn" or not tool_uses:
            # 提取文本输出
            texts = [block.text for block in assistant_content if hasattr(block, "text")]
            return "\n".join(texts)

        # 执行所有工具调用
        tool_results = []
        for tool_use in tool_uses:
            print(f"  [工具] {tool_use.name}({json.dumps(tool_use.input, ensure_ascii=False)[:80]})")
            result = execute_tool(tool_use.name, tool_use.input)
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_use.id,
                "content": result,
            })

        messages.append({"role": "user", "content": tool_results})


# -------------------------------------------------------------------
# 主循环
# -------------------------------------------------------------------

def main():
    client = anthropic.Anthropic(api_key=API_KEY, base_url=BASE_URL)
    messages = []

    print("=" * 60)
    print("  Claude 报告能力测试（API 模式，模型: claude-opus-4-6-v1）")
    print("  输入需求开始对话，输入 q 退出")
    print("=" * 60)
    print()
    print(f"  导出目录: {OUTPUT_DIR}")
    print(f"  素材数据: {REAL_DATA_PATH}（400条）")
    print()
    print("示例：")
    print("  > 帮我分析一下游戏广告素材")
    print("  > 看看kwai上最近有什么爆款")
    print("  > 拉取所有素材生成报告")
    print()

    while True:
        try:
            user_input = input("🧑 你: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n退出。")
            break

        if not user_input or user_input.lower() == "q":
            print("退出。")
            break

        messages.append({"role": "user", "content": user_input})

        print("\n🤖 Claude:", flush=True)
        try:
            reply = run_agent_turn(client, messages)
            print(reply)
            print()
        except anthropic.RateLimitError as e:
            print(f"\n  ⏳ 触发限流，等待 60s 后重试...")
            time.sleep(60)
            try:
                reply = run_agent_turn(client, messages)
                print(reply)
                print()
            except Exception as e2:
                print(f"\n❌ 重试失败: {e2}")
        except anthropic.APIError as e:
            print(f"\n❌ API 错误: {e}")
        except Exception as e:
            print(f"\n❌ 错误: {e}")


if __name__ == "__main__":
    main()