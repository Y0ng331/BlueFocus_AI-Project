"""
小米广告命名 + UTM 加参 — 对话式 Agent 测试脚本

功能：
  1. 三级命名生成（Campaign / Ad Group / Ad）
  2. UTM 追踪 URL 生成
  3. 素材文件名解析（自动提取素材大类、素材细分）

使用方法：
    python test_xiaomi_naming.py

启动后用自然语言描述需求：
    > 帮我生成 rn17 印尼 launch 阶段的命名，GG平台 VRC，素材文件是 mutiple_KSP Video_xxx.mp4
    > 落地页 URL 是 https://www.mi.com/id/redmi-note-17，帮我加 UTM 参数
    > 改成泰国市场
    > 导出 Excel
    > q (退出)
"""

import json
import os
import sys
from datetime import datetime
from urllib.parse import urlparse, urlencode, urlunparse, parse_qs

import anthropic

# === 配置 ===
API_KEY = os.getenv("BMC_API_KEY", "blueai-4FvbB9vNrMcvytLGBd45L7CGe5wFVmhj1LRqjowd05V")
BASE_URL = os.getenv("BMC_BASE_URL", "https://bmc-llm-relay.bluemediagroup.cn")
MODEL = os.getenv("NAMING_MODEL", "claude-sonnet-4-20250514")

# === 命名规范定义 ===
NAMING_SPEC = """
## 小米广告命名规范

### Campaign Name 格式
mktmh_{落地页}_{站点}_{国家}_{阶段}_{开始时间}-{结束时间}_{项目}_{平台}_{广告类型}_{广告目标}_{素材分类}_{预算来源}_{投放产品}_{负责人}

说明：
- "站点"(Site) = mi.com 对应哪个地区站 (如 es, de, id)，通常与国家相同
- "国家"(Country) = 投放目标国家 (如 es, de, id)
- 大多数情况下 站点=国家，特殊情况可能不同

### Ad Group Name 格式
{人群/定向包名称}

### Ad Name 格式
{平台}_{广告类型}_{尺寸/时长}_{素材大类}_{落地页}_{投放产品}_{素材细分}_{开始时间}-{结束时间}

Ad 层级说明：
- 平台、广告类型、落地页、投放产品、时间 继承自 Campaign 参数
- **素材大类** = 素材文件名的第一个字段（如 mutiple, 1080x1080, 1920x1080, 1200x628, 1080x1920）
- **素材细分** = 素材文件名的第二个字段（如 KSP Video, KOL素材, 明星代言素材, KSP静图）
- **尺寸/时长** = 视频时长(如 15s, 30s)或图片尺寸(如 1080x1080)
- 如果用户提供了素材文件名，从文件名自动解析素材大类和素材细分

### 素材文件名格式
素材文件命名规则：`{素材大类}_{素材细分}_{其他信息}.mp4/jpg/png`
示例：
- `mutiple_KSP Video_v1.mp4` → 素材大类=mutiple, 素材细分=KSP Video
- `1920x1080_KOL素材_张三_15s.mp4` → 素材大类=1920x1080, 素材细分=KOL素材
- `1080x1080_明星代言素材_campaign2.jpg` → 素材大类=1080x1080, 素材细分=明星代言素材

### UTM 追踪 URL 规范

在原始落地页 URL 后追加 UTM 参数：

```
{Origin URL}?utm_campaign={utm_campaign}&utm_channel={channel}&utm_source={source}&utm_medium={medium}&utm_content={objective}-{ad_format}&utm_term={audience}
```

各 UTM 字段说明：
- **utm_campaign** = `mktmh_{落地页简写}_{站点}_{国家}_{阶段}_{预算来源}_{开始时间}-{结束时间}_{项目}`
  - 落地页简写：mi.com→micom, poco→poco, shopee→shopee
  - 阶段如含预算来源：preheat_hq, launch_region 等
- **utm_channel / utm_source / utm_medium** = 从 Channel-Source-Medium 拆分
  - 格式: `{channel}_{source}_{medium}(说明)`
  - 平台映射：
    - GG GDN → display_google_display
    - GG Demand Gen → display_google_display (for Demand Gen)
    - GG PMAX → display_google_cross-network
    - GG Search/SEM → search_google_paid-search
    - GG YouTube/VRC/VVC → display_youtube_paid-video
    - TT → social_tiktok_paid-video
    - FB/IG (Meta) → social_facebook_paid-social
    - Snap → social_snapchat_paid-social
    - Twitter → social_twitter_paid-social
    - Pinterest → social_pinterest_paid-social
- **utm_content** = `{广告目标小写}-{广告类型小写}` (如 awareness-gdn, traffic-demandgen)
- **utm_term** = `{服务商缩写}_{人群简写}`
  - mh = madhouse (mktmh)
  - 人群示例: all, brand, general, competitor, mifans, inmarket, rmkt-web, rmkt-lal, tech-savvy 等

### 字段枚举值

| 字段 | 可选值 |
|------|--------|
| 服务商 | 固定 mktmh |
| 落地页 | mi.com, shopee, lazada, tts |
| 站点/国家 | 2字母简写 (id=印尼, th=泰国, my=马来, vn=越南, ph=菲律宾, in=印度, es=西班牙, de=德国, fr=法国, it=意大利, mx=墨西哥, br=巴西, pk=巴基斯坦, tw=台湾, jp=日本 等) |
| 阶段 | preheat, launch, opensale, sustain, earlybird, firstsale, secondsale, globallaunch, locallaunch, preorder, presale, alwayson, promotion |
| 开始/结束时间 | 4位数字如 0601, 0630 |
| 项目 | rn15, rn17, promotion, redminumber, pad, xff, aiot |
| 平台 | GG, FB/IG, TT, TTD, Snap, YTB, Twitter |
| 广告类型 | VRC, VVC, DemandGen, GDN, SEM, Pmax |
| 广告目标 | Awareness, Consideration, Traffic, Conversion |
| 素材分类 | Image, Video, Image&Video |
| 预算来源 | Region, HQ |
| 投放产品 | 自由填写（如 RedmiNote17Pro） |
| 负责人 | Ivey(朴常旭), Doris(姜一婷) |
| 人群 | 自由填写（如 all, brand, general, competitor, mifans, inmarket, rmkt-web） |
| 素材大类 | mutiple, 1080x1080, 1920x1080, 1200x628, 1080x1920 |
| 素材细分 | KSP Video, KOL素材, 明星代言素材, KSP静图 等 |
"""

SYSTEM_PROMPT = f"""你是小米广告命名与UTM追踪助手。当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}。

## 你的能力

1. 根据用户的自然语言描述，自动推断所有字段，生成 Campaign / Ad Group / Ad 三级广告命名
2. 生成带 UTM 追踪参数的落地页 URL
3. 从素材文件名中自动解析素材大类和素材细分

{NAMING_SPEC}

## 你有以下工具可用

1. `generate_naming` — 生成广告命名（单条或批量）
2. `parse_material_filenames` — 解析素材文件名，提取素材大类和素材细分
3. `generate_utm_url` — 生成 UTM 追踪 URL
4. `export_naming` — 将生成结果导出为 Excel 文件

## 工作流程

### 智能推断
- 用户说"印尼" → 站点=id, 国家=id
- 用户说"Google" → 平台=GG
- 用户说"15秒视频" → 尺寸/时长=15s, 素材分类=Video
- 用户说"KSP素材" → 素材细分=KSP Video
- 用户说"拉新" → 广告目标=Conversion 或 Traffic
- 用户提供素材文件名 → 解析出素材大类和素材细分

### 素材文件名处理
- 如果用户提供了素材文件名列表，用 `parse_material_filenames` 解析
- 解析结果自动填充 Ad 层级的素材大类和素材细分
- 每个文件名对应一条 Ad

### UTM URL 生成
- 当用户提供落地页原始 URL 时，自动生成带 UTM 参数的追踪 URL
- UTM campaign 使用命名中的核心字段拼接
- 如原始 URL 已有参数(如 ?device=1)，UTM 参数追加在后面

### 缺失字段处理
- 能推断的字段直接推断并告知用户
- 必须确认的字段简短询问
- 不要一次问太多，尽量从上下文推断

### 输出格式
生成结果用表格展示：

| 层级 | 命名 |
|------|------|
| Campaign | mktmh_mi.com_id_id_launch_... |
| Ad Group 1 | Broad_18-44 |
| Ad 1 | GG_VRC_15s_... |

如果有 UTM URL，额外展示：
| 原始URL | UTM追踪URL |
|---------|-----------|
| https://... | https://...?utm_campaign=...&... |

## 注意
- 中文回复，简洁直接
- 生成后主动问"需要调整吗？还是导出 Excel？"
- Campaign命名中 站点和国家 通常一致，但用户可分别指定
"""

# === 工具定义（属性名必须为英文，Bedrock 限制） ===
TOOLS = [
    {
        "name": "generate_naming",
        "description": "Generate Xiaomi ad naming (Campaign/AdGroup/Ad). All field values should follow Xiaomi naming convention.",
        "input_schema": {
            "type": "object",
            "properties": {
                "campaign": {
                    "type": "object",
                    "description": "Campaign level params",
                    "properties": {
                        "landing_page": {"type": "string", "description": "Landing page: mi.com, shopee, lazada, tts"},
                        "site": {"type": "string", "description": "mi.com site region, 2-letter code like id,th,es"},
                        "country": {"type": "string", "description": "Target country, 2-letter code like id,th,es"},
                        "phase": {"type": "string", "description": "Campaign phase: preheat,launch,opensale,sustain,earlybird,firstsale,secondsale"},
                        "start_time": {"type": "string", "description": "Start date 4-digit like 0601"},
                        "end_time": {"type": "string", "description": "End date 4-digit like 0630"},
                        "project": {"type": "string", "description": "Project: rn15,rn17,promotion,redminumber,pad,xff,aiot"},
                        "platform": {"type": "string", "enum": ["GG", "FB/IG", "TT", "TTD", "Snap", "YTB", "Twitter"]},
                        "ad_type": {"type": "string", "enum": ["VRC", "VVC", "DemandGen", "GDN", "SEM", "Pmax"]},
                        "objective": {"type": "string", "enum": ["Awareness", "Consideration", "Traffic", "Conversion"]},
                        "material_type": {"type": "string", "enum": ["Image", "Video", "Image&Video"]},
                        "budget_source": {"type": "string", "enum": ["Region", "HQ"]},
                        "product": {"type": "string", "description": "Product name like RedmiNote17Pro"},
                        "owner": {"type": "string", "enum": ["Ivey", "Doris"], "description": "Ivey=Park Changxu, Doris=Jiang Yiting"},
                    },
                    "required": ["landing_page", "site", "country", "phase", "start_time", "end_time", "project", "platform", "ad_type", "objective", "material_type", "budget_source", "product", "owner"]
                },
                "ads": {
                    "type": "array",
                    "description": "Ad-level params, one per ad creative",
                    "items": {
                        "type": "object",
                        "properties": {
                            "audience": {"type": "string", "description": "AdGroup targeting name like Broad_18-44, Interest_Tech"},
                            "size_duration": {"type": "string", "description": "Image size or video duration like 15s, 30s, 1080x1080"},
                            "material_category": {"type": "string", "description": "First field of material filename: mutiple,1080x1080,1920x1080,1200x628,1080x1920"},
                            "material_detail": {"type": "string", "description": "Second field of material filename: KSP Video, KOL, celebrity, etc"},
                        },
                        "required": ["audience", "size_duration", "material_category", "material_detail"]
                    }
                }
            },
            "required": ["campaign", "ads"]
        }
    },
    {
        "name": "parse_material_filenames",
        "description": "Parse material filenames to extract material_category (1st field) and material_detail (2nd field). Filename format: {category}_{detail}_{other}.mp4",
        "input_schema": {
            "type": "object",
            "properties": {
                "filenames": {
                    "type": "array",
                    "description": "List of material filenames",
                    "items": {"type": "string"}
                }
            },
            "required": ["filenames"]
        }
    },
    {
        "name": "generate_utm_url",
        "description": "Add UTM tracking parameters to a landing page URL",
        "input_schema": {
            "type": "object",
            "properties": {
                "origin_url": {"type": "string", "description": "Original landing page URL"},
                "landing_page_short": {"type": "string", "description": "Shortened landing page: micom, poco, shopee"},
                "site": {"type": "string", "description": "2-letter site code"},
                "country": {"type": "string", "description": "2-letter country code"},
                "phase": {"type": "string", "description": "Campaign phase"},
                "budget_source": {"type": "string", "description": "hq or region"},
                "start_time": {"type": "string", "description": "4-digit start date"},
                "end_time": {"type": "string", "description": "4-digit end date"},
                "project": {"type": "string", "description": "Project name"},
                "channel_source_medium": {"type": "string", "description": "Like display_google_display, social_tiktok_paid-video"},
                "objective": {"type": "string", "description": "Lowercase: awareness, traffic, consideration, conversion"},
                "ad_format": {"type": "string", "description": "Lowercase ad format: gdn, demandgen, vrc, vvc, pmax, sem"},
                "audience": {"type": "string", "description": "Audience identifier like all, brand, rmkt-web, mifans"}
            },
            "required": ["origin_url", "landing_page_short", "site", "country", "phase", "budget_source", "start_time", "end_time", "project", "channel_source_medium", "objective", "ad_format", "audience"]
        }
    },
    {
        "name": "export_naming",
        "description": "Export naming results to Excel file",
        "input_schema": {
            "type": "object",
            "properties": {
                "results": {
                    "type": "array",
                    "description": "Naming results array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "campaign_name": {"type": "string"},
                            "ad_group_name": {"type": "string"},
                            "ad_name": {"type": "string"},
                            "utm_url": {"type": "string"},
                        }
                    }
                }
            },
            "required": ["results"]
        }
    }
]


# === 工具执行 ===

def _get(d: dict, *keys, default=""):
    """从 dict 中取值，支持多个备选 key。"""
    for k in keys:
        if k in d:
            return d[k]
    return default


def execute_generate_naming(params: dict) -> str:
    """执行命名生成。"""
    campaign = params["campaign"]
    ads = params["ads"]

    # Campaign Name: mktmh_{落地页}_{站点}_{国家}_{阶段}_{开始时间}-{结束时间}_{项目}_{平台}_{广告类型}_{广告目标}_{素材分类}_{预算来源}_{投放产品}_{负责人}
    start = _get(campaign, "start_time", "开始时间")
    end = _get(campaign, "end_time", "结束时间")
    campaign_parts = [
        "mktmh",
        _get(campaign, "landing_page", "落地页"),
        _get(campaign, "site", "站点"),
        _get(campaign, "country", "国家"),
        _get(campaign, "phase", "阶段"),
        f"{start}-{end}",
        _get(campaign, "project", "项目"),
        _get(campaign, "platform", "平台"),
        _get(campaign, "ad_type", "广告类型"),
        _get(campaign, "objective", "广告目标"),
        _get(campaign, "material_type", "素材分类"),
        _get(campaign, "budget_source", "预算来源"),
        _get(campaign, "product", "投放产品"),
        _get(campaign, "owner", "负责人名称", "负责人"),
    ]
    campaign_name = "_".join(campaign_parts)

    results = []
    for ad in ads:
        ad_group_name = _get(ad, "audience", "人群")

        # Ad Name: {平台}_{广告类型}_{尺寸/时长}_{素材大类}_{落地页}_{投放产品}_{素材细分}_{开始时间}-{结束时间}
        ad_parts = [
            _get(campaign, "platform", "平台"),
            _get(campaign, "ad_type", "广告类型"),
            _get(ad, "size_duration", "尺寸/时长"),
            _get(ad, "material_category", "素材大类"),
            _get(campaign, "landing_page", "落地页"),
            _get(campaign, "product", "投放产品"),
            _get(ad, "material_detail", "素材细分"),
            f"{start}-{end}",
        ]
        ad_name = "_".join(ad_parts)

        results.append({
            "campaign_name": campaign_name,
            "ad_group_name": ad_group_name,
            "ad_name": ad_name,
        })

    return json.dumps({"success": True, "count": len(results), "results": results}, ensure_ascii=False)


def execute_parse_material_filenames(params: dict) -> str:
    """解析素材文件名，提取素材大类和素材细分。"""
    filenames = params["filenames"]
    results = []

    for filename in filenames:
        # 去掉扩展名
        name = filename.rsplit('.', 1)[0] if '.' in filename else filename
        # 按 _ 拆分，第一个字段=素材大类，第二个字段=素材细分
        parts = name.split('_', 2)  # 最多拆3段

        material_category = parts[0] if len(parts) > 0 else ""
        material_detail = parts[1] if len(parts) > 1 else ""

        # 如果素材大类看起来不像标准枚举值，尝试智能识别
        valid_categories = ["mutiple", "1080x1080", "1920x1080", "1200x628", "1080x1920", "multiple"]
        if material_category.lower() not in [v.lower() for v in valid_categories]:
            # 可能是其他格式，尝试匹配尺寸模式
            import re
            size_pattern = re.match(r'(\d+x\d+)', material_category)
            if not size_pattern:
                # 不是标准格式，标记为需要人工确认
                material_category = f"[待确认]{material_category}"

        results.append({
            "filename": filename,
            "素材大类": material_category,
            "素材细分": material_detail,
            "remaining": parts[2] if len(parts) > 2 else "",
        })

    return json.dumps({"success": True, "count": len(results), "results": results}, ensure_ascii=False)


def execute_generate_utm_url(params: dict) -> str:
    """生成 UTM 追踪 URL。"""
    origin_url = params["origin_url"]

    # 构建 utm_campaign: mktmh_{落地页简写}_{站点}_{国家}_{阶段}_{预算来源}_{时间}_{项目}
    budget = _get(params, "budget_source", "预算来源", default="hq").lower()
    phase = _get(params, "phase", "阶段")
    site = _get(params, "site", "站点")
    country = _get(params, "country", "国家")
    landing_short = _get(params, "landing_page_short", "落地页简写")
    start = _get(params, "start_time", "开始时间")
    end = _get(params, "end_time", "结束时间")
    project = _get(params, "project", "项目")

    utm_campaign = f"mktmh_{landing_short}_{site}_{country}_{phase}_{budget}_{start}-{end}_{project}"

    # 拆分 channel_source_medium: "display_google_display(for...)" → channel, source, medium
    csm = params.get("channel_source_medium", "display_google_display")
    csm_clean = csm.split('(')[0].strip()
    csm_parts = csm_clean.split('_', 2)
    channel = csm_parts[0] if len(csm_parts) > 0 else ""
    source = csm_parts[1] if len(csm_parts) > 1 else ""
    medium = csm_parts[2] if len(csm_parts) > 2 else ""

    # utm_content: {objective}-{ad_format}
    objective = _get(params, "objective", "广告目标", default="").lower()
    ad_format = _get(params, "ad_format", "广告类型", default="").lower()
    utm_content = f"{objective}-{ad_format}"

    # utm_term: 直接用人群标识
    audience = _get(params, "audience", "人群", default="all")
    utm_term = audience

    # 构建UTM参数
    utm_params = {
        "utm_campaign": utm_campaign,
        "utm_channel": channel,
        "utm_source": source,
        "utm_medium": medium,
        "utm_content": utm_content,
        "utm_term": utm_term,
    }

    # 处理原始URL（可能已有参数）
    parsed = urlparse(origin_url)
    if parsed.query:
        # 已有参数，追加
        tracking_url = f"{origin_url}&{urlencode(utm_params)}"
    else:
        tracking_url = f"{origin_url}?{urlencode(utm_params)}"

    return json.dumps({
        "success": True,
        "origin_url": origin_url,
        "tracking_url": tracking_url,
        "utm_params": utm_params,
    }, ensure_ascii=False)


def execute_export_naming(params: dict) -> str:
    """导出 Excel。"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        return json.dumps({"success": False, "error": "需要 pip install openpyxl"})

    results = params["results"]
    output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join(output_dir, f"xiaomi_naming_{timestamp}.xlsx")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "小米广告命名"

    # 判断是否有UTM URL
    has_utm = any(item.get("utm_url") for item in results)
    headers = ["Campaign Name", "Ad Group Name", "Ad Name"]
    if has_utm:
        headers.append("UTM Tracking URL")

    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="DAEEF3", end_color="DAEEF3", fill_type="solid")

    for item in results:
        row = [
            item.get("campaign_name", ""),
            item.get("ad_group_name", ""),
            item.get("ad_name", ""),
        ]
        if has_utm:
            row.append(item.get("utm_url", ""))
        ws.append(row)

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 120)

    wb.save(filepath)
    return json.dumps({"success": True, "filepath": filepath}, ensure_ascii=False)


def handle_tool_call(tool_name: str, tool_input: dict) -> str:
    """路由工具调用。"""
    if tool_name == "generate_naming":
        return execute_generate_naming(tool_input)
    elif tool_name == "parse_material_filenames":
        return execute_parse_material_filenames(tool_input)
    elif tool_name == "generate_utm_url":
        return execute_generate_utm_url(tool_input)
    elif tool_name == "export_naming":
        return execute_export_naming(tool_input)
    else:
        return json.dumps({"error": f"未知工具: {tool_name}"})


# === 主循环 ===
def main():
    if hasattr(sys.stdout, 'buffer'):
        sys.stdout = open(sys.stdout.fileno(), mode='w', encoding='utf-8', buffering=1)

    client = anthropic.Anthropic(api_key=API_KEY, base_url=BASE_URL)
    messages = []

    print("=" * 60)
    print("小米广告命名 + UTM追踪助手 (对话模式)")
    print("=" * 60)
    print("用自然语言描述你的命名需求，例如：")
    print('  "rn17 印尼 launch，GG VRC，素材文件 mutiple_KSP Video_v1.mp4"')
    print('  "帮我加UTM参数，落地页是 https://www.mi.com/id/redmi-note-17"')
    print('  "改成泰国"  /  "加一组30s的KOL素材"  /  "导出Excel"')
    print('  输入 q 退出')
    print("=" * 60)

    while True:
        try:
            user_input = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not user_input:
            continue
        if user_input.lower() in ("q", "quit", "exit"):
            print("再见！")
            break

        messages.append({"role": "user", "content": user_input})

        # 对话循环（处理工具调用）
        while True:
            try:
                response = client.messages.create(
                    model=MODEL,
                    max_tokens=4096,
                    system=SYSTEM_PROMPT,
                    tools=TOOLS,
                    messages=messages,
                )
            except Exception as e:
                print(f"\n[API 错误] {e}")
                messages.pop()
                break

            assistant_content = response.content
            messages.append({"role": "assistant", "content": assistant_content})

            # 输出文本
            for block in assistant_content:
                if block.type == "text":
                    print(f"\n{block.text}")

            # 处理工具调用
            if response.stop_reason == "tool_use":
                tool_results = []
                for block in assistant_content:
                    if block.type == "tool_use":
                        print(f"\n  [调用工具: {block.name}]")
                        result = handle_tool_call(block.name, block.input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        })
                messages.append({"role": "user", "content": tool_results})
            else:
                break


if __name__ == "__main__":
    main()
