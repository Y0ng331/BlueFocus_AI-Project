"""
MCP Server 实现 — 报告相关 Skills 的具体执行逻辑。

作为独立进程运行，通过 MCP stdio 协议与 Claude Code 通信。
提供 6 个工具：pull_materials, preview_materials, analyze_materials,
             generate_report, modify_report, export_report

1:1 同步自 test_claude_report.py 中验证通过的逻辑。
"""
import asyncio
import base64
import json
import os
import sys
from datetime import datetime

import openai
import requests
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("report-tools")

# -------------------------------------------------------------------
# 配置
# -------------------------------------------------------------------

API_KEY = os.getenv("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
VISION_BASE_URL = "https://bmc-llm-relay.bluemediagroup.cn/v1"
VISION_MODEL = "gemini-2.5-flash"

# 报告输出模式：
#   "url"  — 生产模式，返回报告页面链接（需后端对接）
#   "inline" — 演示模式，返回分析数据摘要，让 Claude 在对话中输出报告正文
REPORT_MODE = os.getenv("REPORT_MODE", "inline")

# 真实素材数据路径
REAL_DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "..", "API", "output_all.json"
)
# 如果相对路径不存在，尝试绝对路径
if not os.path.exists(REAL_DATA_PATH):
    REAL_DATA_PATH = r"D:\Math毕设\BlueFocus\API\output_all.json"

# -------------------------------------------------------------------
# 全局状态
# -------------------------------------------------------------------

_pulled_materials: list = []  # 缓存最近一次 pull_materials 的完整结果
_current_report: dict = {}
_active_skills: dict = {}  # 已激活的 Skill 信息
_active_tools: set = set()  # 已激活的工具白名单

# Skill 目录
SKILLS_ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agent_skills",
)

# 进度文件路径（供客户端监控）
PROGRESS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".analyze_progress.json")


def _write_progress(current: int, total: int, title: str, status: str = "running"):
    """写入分析进度到文件，供客户端实时读取。"""
    try:
        progress = {
            "current": current,
            "total": total,
            "title": title,
            "status": status,
            "percent": round(current / total * 100, 1) if total > 0 else 0,
        }
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(progress, f, ensure_ascii=False)
    except Exception:
        pass


# -------------------------------------------------------------------
# Skill 发现与激活
# -------------------------------------------------------------------

def _scan_skills() -> list:
    """扫描 agent_skills 目录，返回所有可用 Skill 信息。"""
    skills = []
    if not os.path.isdir(SKILLS_ROOT):
        return skills
    for name in sorted(os.listdir(SKILLS_ROOT)):
        skill_dir = os.path.join(SKILLS_ROOT, name)
        skill_md = os.path.join(skill_dir, "SKILL.md")
        if not os.path.isfile(skill_md):
            continue
        # 解析 YAML frontmatter
        meta = {"name": name, "description": "", "author": ""}
        with open(skill_md, encoding="utf-8") as f:
            content = f.read()
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                for line in parts[1].strip().split("\n"):
                    if ":" in line:
                        k, v = line.split(":", 1)
                        meta[k.strip()] = v.strip()
        skills.append(meta)
    return skills


def _load_skill(skill_name: str) -> dict:
    """加载指定 Skill 的完整信息（SKILL.md + api.json）。"""
    skill_dir = os.path.join(SKILLS_ROOT, skill_name)
    skill_md = os.path.join(skill_dir, "SKILL.md")
    api_json = os.path.join(skill_dir, "api.json")

    if not os.path.isfile(skill_md):
        return {"error": f"Skill '{skill_name}' 不存在"}

    with open(skill_md, encoding="utf-8") as f:
        guide = f.read()

    api_codes = []
    if os.path.isfile(api_json):
        with open(api_json, encoding="utf-8") as f:
            api_codes = json.load(f)

    return {
        "name": skill_name,
        "api_codes": api_codes,
        "guide": guide,
        "skill_dir": skill_dir,
    }


# -------------------------------------------------------------------
# 数据加载与筛选
# -------------------------------------------------------------------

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

COUNTRY_MAP = {
    "巴西": "BRA", "美国": "USA", "印尼": "IDN", "印度尼西亚": "IDN",
    "波兰": "POL", "台湾": "TWN", "香港": "HKG", "菲律宾": "PHL",
    "加拿大": "CAN", "越南": "VNM", "法国": "FRA", "英国": "GBR",
    "日本": "JPN", "德国": "DEU", "泰国": "THA", "新加坡": "SGP",
    "韩国": "KOR", "中国": "CHN", "俄罗斯": "RUS", "印度": "IND",
    "丹麦": "DNK", "荷兰": "NLD",
}

LANG_MAP = {
    "中文": "zh-CN", "英文": "en", "英语": "en", "日语": "ja", "日文": "ja",
    "韩语": "ko", "韩文": "ko", "法语": "fr", "德语": "de", "西班牙语": "es",
    "葡萄牙语": "pt", "俄语": "ru", "阿拉伯语": "ar", "越南语": "vi",
    "印尼语": "id", "泰语": "th", "土耳其语": "tr",
}


# 是否使用实时 API（设为 True 则每次从接口拉取，False 则读本地 JSON）
USE_LIVE_API = os.getenv("USE_LIVE_API", "false").lower() == "true"


def _fetch_from_api(app_type: int = 1, page_size: int = 400) -> list:
    """从 ZingFront API 实时拉取素材数据。"""
    import hashlib
    import hmac
    import uuid as _uuid
    from datetime import datetime as _dt, timezone as _tz
    from urllib.parse import quote

    # ZingFront API 配置
    HOST = "openapi.dataideaglobal.com"
    BASE_URL = f"https://{HOST}"
    ACCESS_KEY_ID = "uYMj7omkTZeJJC6ZJSdrcr5iBzCRwQuz"
    ACCESS_KEY_SECRET = "ptAT9fV5Fk1cnN.~6n#%5+O26Gj*t3PY"
    ALGORITHM = "zf3-HMAC-SHA256"
    VERSION = "v1"

    # 内部代理接口
    PROXY_LIST_URL = "http://tc-sg-blueai-test01.domob.cn:8014/api/report/bm/ec/get_gdd_asset_list"

    import time as _time
    now_ts = int(_time.time())
    seven_days_ago = now_ts - 7 * 86400

    body = {
        "app_type": app_type,
        "seen_begin": seven_days_ago,
        "seen_end": now_ts,
        "page": 1,
        "page_size": page_size,
        "sort_field": "-first_seen",
    }
    body_str = json.dumps(body, ensure_ascii=False, separators=(",", ":"))

    def _sha256_hex(data: str) -> str:
        return hashlib.sha256(data.encode("utf-8")).hexdigest()

    def _hmac_sha256_hex(key: str, message: str) -> str:
        return hmac.HMAC(key.encode("utf-8"), message.encode("utf-8"), digestmod=hashlib.sha256).hexdigest()

    zf_date = _dt.now(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    zf_nonce = _uuid.uuid4().hex
    hashed_body = _sha256_hex(body_str)

    headers = {
        "host": HOST,
        "x-zf-action": "creative-list",
        "x-zf-content-sha256": hashed_body,
        "x-zf-date": zf_date,
        "x-zf-signature-nonce": zf_nonce,
        "x-zf-version": VERSION,
        "Content-Type": "application/json",
    }

    # 签名
    sign_header_keys = sorted(
        k.lower() for k in headers
        if k.lower().startswith("x-zf-") or k.lower() == "content-type"
    )
    canonical_headers = ""
    for k in sign_header_keys:
        for orig_k, v in headers.items():
            if orig_k.lower() == k:
                canonical_headers += f"{k}:{v.strip()}\n"
                break
    signed_headers = ";".join(sign_header_keys)

    canonical_request = "\n".join([
        "POST", "/", "", canonical_headers, signed_headers, hashed_body,
    ])
    string_to_sign = f"{ALGORITHM}\n{_sha256_hex(canonical_request)}"
    signature = _hmac_sha256_hex(ACCESS_KEY_SECRET, string_to_sign)
    headers["Authorization"] = (
        f"{ALGORITHM} Credential={ACCESS_KEY_ID},"
        f"SignedHeaders={signed_headers},"
        f"Signature={signature}"
    )

    response = requests.post(PROXY_LIST_URL, headers=headers, data=body_str.encode("utf-8"), timeout=60)
    response.raise_for_status()
    result = response.json()
    return result.get("data", [])


def _load_real_materials(limit: int = 400, platform: str = "", country: str = "",
                         advertiser: str = "", language: str = "",
                         min_impression: int = 0, max_impression: int = 0,
                         min_duration: int = 0, max_duration: int = 0,
                         sort_by: str = "impression", sort_order: str = "desc") -> list:
    """加载素材数据，支持多维度筛选。USE_LIVE_API=true 时从接口实时拉取，否则读本地 JSON。"""
    try:
        if USE_LIVE_API:
            # 从 ZingFront API 实时拉取
            items = _fetch_from_api(app_type=1, page_size=400)
            print(f"  [API] 实时拉取 {len(items)} 条素材", file=sys.stderr)
        else:
            # 从本地 JSON 文件读取
            with open(REAL_DATA_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            items = raw.get("data", [])
    except Exception as e:
        # API 失败时回退到本地文件
        print(f"  [API] 拉取失败({e})，回退到本地文件", file=sys.stderr)
        try:
            with open(REAL_DATA_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            items = raw.get("data", [])
        except (FileNotFoundError, json.JSONDecodeError) as e2:
            return [{"error": f"无法加载素材数据: {e2}"}]

    # 平台筛选
    if platform:
        platform_key = PLATFORM_MAP.get(platform.lower(), platform.lower())
        items = [it for it in items if it.get("platform", "").lower() == platform_key]

    # 国家/地区筛选
    if country:
        country_code = COUNTRY_MAP.get(country, country.upper())
        items = [it for it in items if country_code in it.get("countries", [])]

    # 广告主筛选（模糊匹配）
    if advertiser:
        advertiser_lower = advertiser.lower()
        items = [it for it in items if advertiser_lower in it.get("advertiser_name", "").lower()]

    # 语言筛选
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


# ═══════════════════════════════════════════════════════════════════════════
# 工具定义
# ═══════════════════════════════════════════════════════════════════════════

@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        # ====== Skill 管理工具 ======
        Tool(
            name="list_skills",
            description="列出所有可用的 Skill 名称及说明。首次对话时应先调用此工具了解可用能力。",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        Tool(
            name="activate_skill",
            description="激活指定 Skill，返回该 Skill 的操作手册（SKILL.md）和可用工具列表。激活后按手册执行。",
            inputSchema={
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "要激活的 Skill 名称（从 list_skills 获取）"},
                },
                "required": ["skill_name"],
            },
        ),
        # ====== 业务工具 ======
        Tool(
            name="pull_materials",
            description="根据筛选条件拉取广告素材数据。支持平台、国家、广告主、语言、曝光量、视频时长等多维度筛选。",
            inputSchema={
                "type": "object",
                "properties": {
                    "platform": {"type": "string", "description": "投放平台：tiktok/抖音、kwai/快手、youtube/油管、pangle/穿山甲、unity_ads、applovin、admob、ironsource、moloco、vungle、bigoads、vkontakte/vk、yandex、mobvista、snapchat、twitter"},
                    "country": {"type": "string", "description": "投放国家/地区：支持国家代码(BRA/USA/IDN/POL/TWN/HKG/PHL/CAN/VNM/FRA/GBR/JPN/DEU/THA/SGP/IND/KOR/DNK/NLD)或中文(巴西/美国/日本等)"},
                    "advertiser": {"type": "string", "description": "广告主名称（模糊匹配），如：kwai.com、www.temu.com、Ice Spring Fishing"},
                    "language": {"type": "string", "description": "素材语言：支持语言代码(en/zh-CN/ja/ko/fr/de/es/pt/ru/ar/vi/id/tr)或中文(英文/中文/日语等)"},
                    "min_impression": {"type": "integer", "description": "最低曝光量（数据范围约2-481458）"},
                    "max_impression": {"type": "integer", "description": "最高曝光量"},
                    "min_duration": {"type": "integer", "description": "最短视频时长（秒）"},
                    "max_duration": {"type": "integer", "description": "最长视频时长（秒），数据范围0-1540"},
                    "sort_by": {"type": "string", "enum": ["impression", "heat", "duration", "days"], "description": "排序字段，默认按曝光量"},
                    "sort_order": {"type": "string", "enum": ["desc", "asc"], "description": "排序方式，默认降序"},
                    "limit": {"type": "integer", "description": "数量上限，默认400"},
                    "append": {"type": "boolean", "description": "是否追加到已有素材（而非覆盖）。多次拉取不同条件的素材时设为true，默认false"},
                },
                "required": [],
            },
        ),
        Tool(
            name="preview_materials",
            description="生成素材摘要/预览，供用户确认是否为目标素材。在 pull_materials 之后调用。",
            inputSchema={
                "type": "object",
                "properties": {
                    "summary_style": {
                        "type": "string",
                        "enum": ["brief", "detailed", "table"],
                        "description": "摘要风格：brief=简要概览, detailed=详细信息, table=表格形式",
                    },
                    "top_n": {
                        "type": "integer",
                        "description": "展示前 N 条素材的详情，默认5",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="analyze_materials",
            description="对已拉取的素材进行 AI 视觉分析（视频/图片），提取创意标签、画面风格、营销卖点等结构化数据。自动从最近一次 pull_materials 的结果中读取，无需传入素材列表。",
            inputSchema={
                "type": "object",
                "properties": {
                    "top_n": {"type": "integer", "description": "分析前N条素材，默认全部。已内置限流(10次/分钟)，每条约6秒"},
                    "analysis_dimensions": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "分析维度：创意标签、画面风格、营销卖点、内容结构、情感基调",
                    },
                    "detail_level": {
                        "type": "string",
                        "enum": ["brief", "standard", "detailed"],
                        "description": "分析详细程度",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="generate_report",
            description="生成报告并返回报告页面链接。用户确认素材并完成视觉分析后调用。",
            inputSchema={
                "type": "object",
                "properties": {
                    "report_type": {
                        "type": "string",
                        "enum": ["trending_creative", "custom_analysis"],
                        "description": "报告类型：trending_creative=爆款创意套路报告(不可修改), custom_analysis=自定义素材分析报告(可迭代修改)",
                    },
                    "analysis_data": {
                        "type": "object",
                        "description": "结构化分析数据（由 analyze_materials 产出，自动传入）",
                    },
                    "focus_points": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "重点关注维度（可选）",
                    },
                },
                "required": ["report_type"],
            },
        ),
        Tool(
            name="modify_report",
            description="修改已生成的报告（仅 custom_analysis 类型支持）。返回更新后的报告链接。",
            inputSchema={
                "type": "object",
                "properties": {
                    "report_id": {
                        "type": "string",
                        "description": "要修改的报告 ID（由 generate_report 返回）",
                    },
                    "instructions": {
                        "type": "string",
                        "description": "用户的修改指令（自然语言描述）",
                    },
                },
                "required": ["report_id", "instructions"],
            },
        ),
        Tool(
            name="export_report",
            description="将报告导出为指定格式。",
            inputSchema={
                "type": "object",
                "properties": {
                    "format": {
                        "type": "string",
                        "enum": ["markdown", "json", "feishu_doc"],
                        "description": "导出格式：markdown/json/feishu_doc(飞书云文档)",
                    },
                    "report_content": {
                        "type": "string",
                        "description": "报告完整内容（Markdown 格式）",
                    },
                },
                "required": ["format", "report_content"],
            },
        ),
    ]


# ═══════════════════════════════════════════════════════════════════════════
# 工具执行
# ═══════════════════════════════════════════════════════════════════════════

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    # ====== Skill 管理 ======
    if name == "list_skills":
        skills = _scan_skills()
        result = {
            "status": "success",
            "skills": [{"name": s["name"], "description": s["description"], "author": s.get("author", "")} for s in skills],
            "message": f"共 {len(skills)} 个可用 Skill。使用 activate_skill 激活后按手册操作。",
        }
    elif name == "activate_skill":
        global _active_skills, _active_tools
        skill_name = arguments.get("skill_name", "")
        skill_info = _load_skill(skill_name)
        if "error" in skill_info:
            result = {"status": "error", "message": skill_info["error"]}
        else:
            _active_skills[skill_name] = skill_info
            _active_tools.update(skill_info["api_codes"])
            result = {
                "status": "success",
                "skill_name": skill_name,
                "api_codes": skill_info["api_codes"],
                "guide": skill_info["guide"],
                "message": f"Skill '{skill_name}' 已激活。请按上述操作手册执行。",
            }
    # ====== 业务工具（需先激活 Skill）======
    elif name == "pull_materials":
        result = await _pull_materials(arguments)
    elif name == "preview_materials":
        result = await _preview_materials(arguments)
    elif name == "analyze_materials":
        result = await _analyze_materials(arguments)
    elif name == "generate_report":
        result = await _generate_report(arguments)
    elif name == "modify_report":
        result = await _modify_report(arguments)
    elif name == "export_report":
        result = await _export_report(arguments)
    else:
        result = {"error": f"未知工具: {name}"}

    return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]


# ═══════════════════════════════════════════════════════════════════════════
# Skills 实现（真实逻辑，1:1 同步自 test_claude_report.py）
# ═══════════════════════════════════════════════════════════════════════════

async def _pull_materials(args: dict) -> dict:
    """拉取素材 — 真实数据 + 多维筛选。"""
    global _pulled_materials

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
        # 追加模式：去重后追加（按 id 去重）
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

    return {
        "status": "success",
        "total": len(materials),
        "total_cached": len(_pulled_materials),
        "append_mode": append_mode,
        "filters_applied": filters_applied,
        "materials": materials,
    }


async def _preview_materials(args: dict) -> dict:
    """生成素材摘要/预览 — 从缓存读取，适配真实字段。"""
    materials = _pulled_materials
    summary_style = args.get("summary_style", "brief")
    top_n = args.get("top_n", 5)

    if not materials:
        return {"status": "error", "message": "没有可预览的素材，请先调用 pull_materials"}

    total = len(materials)
    total_impression = sum(m.get("impression", 0) for m in materials)
    avg_impression = total_impression // total if total > 0 else 0
    avg_heat = sum(m.get("heat", 0) for m in materials) / total if total > 0 else 0
    platforms = list(set(m.get("platform", "未知") for m in materials))
    countries = list(set(c for m in materials for c in m.get("countries", [])))

    top_items = [
        {
            "rank": i + 1,
            "title": m.get("title") or "无标题",
            "thumbnail_url": m.get("preview_img_url", ""),
            "media_type": "video" if m.get("video_duration", 0) > 0 else "image",
            "duration": m.get("video_duration", 0),
            "impression": m.get("impression", 0),
            "heat": m.get("heat", 0),
            "platform": m.get("platform", ""),
            "advertiser": m.get("advertiser", ""),
            "countries": m.get("countries", []),
            "publish_time": datetime.fromtimestamp(m["first_seen"]).strftime("%Y-%m-%d") if m.get("first_seen") else "",
            "video_url": m.get("video_url", ""),
        }
        for i, m in enumerate(materials[:top_n])
    ]

    return {
        "status": "success",
        "display_type": "material_cards",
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
    }


async def _analyze_materials(args: dict) -> dict:
    """AI 视觉分析 — 使用 Gemini 2.5 Flash，1:1 复刻文档视频预处理 prompt。"""
    global _pulled_materials
    import time as _time

    materials = _pulled_materials
    top_n = args.get("top_n", 0)
    if top_n > 0:
        materials = materials[:top_n]

    dimensions = args.get("analysis_dimensions", ["创意标签", "画面风格", "营销卖点", "内容结构", "情感基调"])
    detail_level = args.get("detail_level", "standard")

    if not materials:
        return {"status": "error", "message": "没有可分析的素材，请先调用 pull_materials 拉取数据"}

    # 限流配置：每分钟最多 10 次 Gemini 调用，避免触发 RPM 限制
    RATE_LIMIT_PER_MIN = 8
    RATE_INTERVAL = 60.0 / RATE_LIMIT_PER_MIN  # 每次调用间隔 7.5 秒

    total_count = len(materials)
    print(f"\n{'='*50}", file=sys.stderr)
    print(f"  视觉分析启动: 共 {total_count} 条素材", file=sys.stderr)
    print(f"  限流: {RATE_LIMIT_PER_MIN} 次/分钟 (间隔 {RATE_INTERVAL:.1f}s)", file=sys.stderr)
    estimated_min = total_count * RATE_INTERVAL / 60
    print(f"  预估耗时: {estimated_min:.1f} 分钟", file=sys.stderr)
    print(f"{'='*50}\n", file=sys.stderr)

    # 写入初始进度
    _write_progress(0, total_count, "启动分析...", "running")

    # Gemini 视觉分析客户端
    vision_client = openai.OpenAI(api_key=API_KEY, base_url=VISION_BASE_URL)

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

    # 图片分析 prompt（适配静态图片，保持相同 JSON schema）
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
    last_call_time = 0.0

    for i, mat in enumerate(materials):
        # 优先使用图片（base64 可靠），视频 URL Gemini 通常无法直接访问
        video_url = mat.get("video_url", "")
        image_url = mat.get("image_url") or mat.get("preview_img_url") or ""
        title = mat.get("title", "")
        material_id = mat.get("id") or f"mat_{i}"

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

        # ---- 限流等待 ----
        elapsed = _time.time() - last_call_time
        if elapsed < RATE_INTERVAL and last_call_time > 0:
            wait_time = RATE_INTERVAL - elapsed
            print(f"  ⏳ 限流等待 {wait_time:.1f}s ...", file=sys.stderr)
            await asyncio.sleep(wait_time)

        try:
            media_type = "视频" if is_video else "图片"
            # ---- 进度条 ----
            progress_pct = (i + 1) / total_count * 100
            bar_len = 30
            filled = int(bar_len * (i + 1) / total_count)
            bar = "█" * filled + "░" * (bar_len - filled)
            print(f"  [{bar}] {i+1}/{total_count} ({progress_pct:.0f}%) [{media_type}] {title[:30]}", file=sys.stderr)

            if is_video:
                # 视频分析：使用文档标准 prompt，传入视频 URL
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
                    continue

                content_type = img_resp.headers.get("content-type", "image/jpeg")
                # 修复：sp.dataideaglobal.com 返回 application/octet-stream，Gemini 不接受
                if "octet-stream" in content_type or not content_type.startswith("image/"):
                    # 通过文件头判断实际类型
                    header = img_resp.content[:4]
                    if header[:3] == b'\xff\xd8\xff':
                        content_type = "image/jpeg"
                    elif header[:4] == b'\x89PNG':
                        content_type = "image/png"
                    elif header[:4] == b'GIF8':
                        content_type = "image/gif"
                    elif header[:4] == b'RIFF':
                        content_type = "image/webp"
                    else:
                        content_type = "image/jpeg"  # 默认 fallback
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
            _write_progress(i + 1, total_count, title[:30], "running")

        except json.JSONDecodeError:
            # Gemini 返回非标准 JSON，重试一次
            try:
                print(f"    ⚠️ JSON解析失败，重试中...", file=sys.stderr)
                await asyncio.sleep(RATE_INTERVAL)
                resp = vision_client.chat.completions.create(**create_params)
                last_call_time = _time.time()
                result_text = resp.choices[0].message.content.strip()
                if result_text.startswith("```"):
                    result_text = result_text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                analysis = json.loads(result_text)
                analysis["_metadata"] = {
                    "material_id": material_id,
                    "title": title,
                    "media_type": "video" if is_video else "image",
                    "media_url": media_url,
                    "impression": mat.get("impression", 0),
                    "retried": True,
                }
                analyzed.append(analysis)
                _write_progress(i + 1, total_count, f"{title[:20]}(重试成功)", "running")
            except (json.JSONDecodeError, Exception):
                # 重试仍失败，保留原始文本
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
                _write_progress(i + 1, total_count, f"{title[:20]}(JSON降级)", "running")
        except Exception as e:
            error_msg = f"{type(e).__name__}: {str(e)[:200]}"
            failed.append({"material_id": material_id, "title": title, "reason": error_msg})
            print(f"    ⚠️ 分析失败: {error_msg}", file=sys.stderr)
            _write_progress(i + 1, total_count, f"{title[:20]}(失败)", "running")

    # 写入完成进度
    _write_progress(total_count, total_count, "分析完成", "done")

    # 完成提示
    print(f"\n{'='*50}", file=sys.stderr)
    print(f"  ✅ 分析完成: 成功 {len(analyzed)} 条, 失败 {len(failed)} 条", file=sys.stderr)
    print(f"{'='*50}\n", file=sys.stderr)

    # 汇总统计
    summary = {"total_analyzed": len(analyzed), "total_failed": len(failed)}
    if analyzed:
        from collections import Counter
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

        if all_keywords:
            keyword_counter = Counter(all_keywords)
            summary["top_keywords"] = [{"keyword": k, "count": c} for k, c in keyword_counter.most_common(10)]
        if all_video_types:
            summary["video_type_distribution"] = [{"type": t, "count": c} for t, c in Counter(all_video_types).most_common(5)]

    return {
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


async def _generate_report(args: dict) -> dict:
    """生成报告 — 根据 REPORT_MODE 切换输出模式。"""
    global _current_report

    report_type = args.get("report_type", "custom_analysis")
    focus_points = args.get("focus_points", [])

    # 生成报告 ID
    report_id = f"report_{datetime.now().strftime('%Y%m%d%H%M%S')}"

    # 构建报告元数据
    report = {
        "id": report_id,
        "type": report_type,
        "type_label": "爆款创意套路报告" if report_type == "trending_creative" else "自定义素材分析报告",
        "modifiable": report_type == "custom_analysis",
        "version": 1,
        "created_at": datetime.now().isoformat(),
        "materials_count": len(_pulled_materials),
        "focus_points": focus_points,
    }

    _current_report = report

    if REPORT_MODE == "url":
        # ===== 生产模式：返回链接 =====
        report_url = f"/report/{report_id}"
        return {
            "status": "success",
            "mode": "url",
            "report_id": report_id,
            "report_type": report_type,
            "report_type_label": report["type_label"],
            "report_url": report_url,
            "modifiable": report["modifiable"],
            "message": f"{report['type_label']}已生成。" + ("该报告支持多轮迭代修改。" if report["modifiable"] else "该报告为一次性生成，不支持修改。"),
        }
    else:
        # ===== 演示模式：返回分析数据摘要，让 Claude 撰写报告正文 =====
        # 提取素材摘要供 Claude 生成报告
        materials_summary = []
        for m in _pulled_materials[:30]:  # 最多取30条摘要
            materials_summary.append({
                "title": m.get("title", ""),
                "platform": m.get("platform", ""),
                "impression": m.get("impression", 0),
                "advertiser": m.get("advertiser", ""),
                "countries": m.get("countries", []),
                "video_duration": m.get("video_duration", 0),
            })

        return {
            "status": "success",
            "mode": "inline",
            "report_id": report_id,
            "report_type": report_type,
            "report_type_label": report["type_label"],
            "modifiable": report["modifiable"],
            "materials_summary": materials_summary,
            "materials_count": len(_pulled_materials),
            "instruction": "请根据以上素材数据和之前的视觉分析结果，在对话中输出完整的报告正文。报告应包含：数据概览、核心发现、表现分析、关键洞察、优化建议、结论。",
            "message": f"{report['type_label']}框架已生成，请输出完整报告。",
        }


async def _modify_report(args: dict) -> dict:
    """修改报告 — 校验类型是否允许修改。"""
    report_id = args.get("report_id", "")
    instructions = args.get("instructions", "")

    # 校验报告是否存在
    if not _current_report or _current_report.get("id") != report_id:
        return {"status": "error", "message": f"未找到报告 {report_id}，请先生成报告"}

    # 校验报告类型是否支持修改
    if not _current_report.get("modifiable"):
        return {
            "status": "error",
            "message": "爆款创意套路报告不支持二次修改。如需调整，建议重新生成自定义素材分析报告。",
        }

    # 更新版本号
    _current_report["version"] += 1
    _current_report["last_modified"] = datetime.now().isoformat()
    _current_report["last_instructions"] = instructions

    if REPORT_MODE == "url":
        report_url = f"/report/{report_id}"
        return {
            "status": "success",
            "mode": "url",
            "report_id": report_id,
            "report_url": report_url,
            "version": _current_report["version"],
            "message": f"报告已更新至第 {_current_report['version']} 版。",
        }
    else:
        return {
            "status": "success",
            "mode": "inline",
            "report_id": report_id,
            "version": _current_report["version"],
            "instructions": instructions,
            "instruction": f"请根据用户要求「{instructions}」修改报告，输出修改后的完整报告正文。",
            "message": f"已接收修改指令，请输出更新后的报告。",
        }


async def _export_report(args: dict) -> dict:
    """导出报告。"""
    fmt = args.get("format", "markdown")
    report_content = args.get("report_content", "")

    if fmt == "feishu_doc":
        return {
            "status": "success",
            "format": fmt,
            "message": "报告已导出为飞书云文档（TODO: 对接飞书开放 API）",
        }
    elif fmt == "json":
        return {
            "status": "success",
            "format": fmt,
            "content": report_content,
            "message": "报告已导出为 JSON 格式",
        }
    else:
        return {
            "status": "success",
            "format": "markdown",
            "content": report_content,
            "message": "报告已导出为 Markdown 格式",
        }


# ═══════════════════════════════════════════════════════════════════════════
# 入口
# ═══════════════════════════════════════════════════════════════════════════

async def main():
    from mcp.server import InitializationOptions
    from mcp.types import ServerCapabilities

    init_options = InitializationOptions(
        server_name="report-tools",
        server_version="1.0.0",
        capabilities=ServerCapabilities(tools={}),
    )
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, init_options)


if __name__ == "__main__":
    asyncio.run(main())
