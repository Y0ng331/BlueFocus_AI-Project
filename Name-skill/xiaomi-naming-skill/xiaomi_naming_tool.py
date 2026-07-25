"""
小米广告命名工具 — 根据小米命名规范生成 Campaign / Ad Group / Ad 三级命名。

用法：
  python xiaomi_naming_tool.py template                  — 查看命名模板
  python xiaomi_naming_tool.py interactive               — 交互式生成
  python xiaomi_naming_tool.py generate <params_json>    — JSON参数模式生成
  python xiaomi_naming_tool.py batch <batch_json>        — 批量生成
  python xiaomi_naming_tool.py export <results_json> [output_dir]  — 导出 Excel
"""
import io
import json
import os
import sys
from datetime import datetime
from pathlib import Path

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
except ImportError:
    print("错误：需要 pip install openpyxl")
    sys.exit(1)


SKILL_DIR = Path(__file__).parent


# -------------------------------------------------------------------
# 小米命名规范定义
# -------------------------------------------------------------------

CAMPAIGN_FIELDS = [
    {"name": "服务商", "fixed": "mktmh", "separator": "_"},
    {"name": "落地页", "enum": ["mi.com", "shopee", "lazada", "tts"], "separator": "_"},
    {"name": "国家", "description": "国家简写，如 ID, TH, MY, VN, PH", "separator": "_"},
    {"name": "阶段", "enum": ["preheat", "launch", "opensale", "sustain", "earlybird", "firstsale", "secondsale"], "separator": "_"},
    {"name": "开始时间", "description": "格式如 0601", "separator": "-"},
    {"name": "结束时间", "description": "格式如 0630", "separator": "_"},
    {"name": "项目", "enum": ["rn15", "rn17", "promotion", "redminumber", "pad", "xff", "aiot"], "separator": "_"},
    {"name": "平台", "enum": ["GG", "FB/IG", "TT", "TTD", "Snap", "YTB", "Twitter"], "separator": "_"},
    {"name": "广告类型", "enum": ["VRC", "VVC", "DemandGen", "GDN", "SEM", "Pmax"], "separator": "_"},
    {"name": "广告目标", "enum": ["Awareness", "Consideration", "Traffic", "Conversion"], "separator": "_"},
    {"name": "素材分类", "enum": ["Image", "Video", "Image&Video"], "separator": "_"},
    {"name": "预算来源", "enum": ["Region", "HQ"], "separator": "_"},
    {"name": "投放产品", "description": "投放产品名称", "separator": "_"},
    {"name": "负责人名称", "enum": ["Ivey", "Doris"], "description": "朴常旭=Ivey, 姜一婷=Doris", "separator": ""},
]

ADGROUP_FIELDS = [
    {"name": "人群", "description": "定向包名称，如 Broad_18-44, Interest_Tech", "separator": ""},
]

AD_FIELDS = [
    {"name": "平台", "from_campaign": True, "separator": "_"},
    {"name": "广告类型", "from_campaign": True, "separator": "_"},
    {"name": "尺寸/时长", "description": "图片尺寸或视频时长，如 15s, 30s, 1080x1080", "separator": "_"},
    {"name": "素材大类", "enum": ["mutiple", "1080x1080", "1920x1080", "1200x628", "1080x1920"], "separator": "_"},
    {"name": "落地页", "from_campaign": True, "separator": "_"},
    {"name": "投放产品", "from_campaign": True, "separator": "_"},
    {"name": "素材细分", "description": "如 KSP Video, KOL素材, 明星代言素材", "separator": "_"},
    {"name": "开始时间", "from_campaign": True, "separator": "-"},
    {"name": "结束时间", "from_campaign": True, "separator": ""},
]


# -------------------------------------------------------------------
# 命名生成
# -------------------------------------------------------------------

def generate_campaign_name(params: dict) -> str:
    """生成 Campaign Name。"""
    parts = []
    for field in CAMPAIGN_FIELDS:
        if "fixed" in field:
            value = field["fixed"]
        else:
            value = params.get(field["name"], "")
        parts.append(value)

    # 用分隔符拼接
    result = ""
    for i, (field, value) in enumerate(zip(CAMPAIGN_FIELDS, parts)):
        if i == 0:
            result = value
        else:
            sep = CAMPAIGN_FIELDS[i - 1]["separator"]
            result += sep + value
    return result


def generate_adgroup_name(params: dict) -> str:
    """生成 Ad Group Name。"""
    return params.get("人群", "")


def generate_ad_name(params: dict) -> str:
    """生成 Ad Name。"""
    parts = []
    for field in AD_FIELDS:
        if field.get("from_campaign"):
            value = params.get(field["name"], "")
        else:
            value = params.get(field["name"], "")
        parts.append(value)

    result = ""
    for i, (field, value) in enumerate(zip(AD_FIELDS, parts)):
        if i == 0:
            result = value
        else:
            sep = AD_FIELDS[i - 1]["separator"]
            result += sep + value
    return result


def generate_full(params: dict) -> dict:
    """生成完整的三级命名。"""
    return {
        "campaign_name": generate_campaign_name(params),
        "ad_group_name": generate_adgroup_name(params),
        "ad_name": generate_ad_name(params),
        "params": params,
    }


# -------------------------------------------------------------------
# 批量生成
# -------------------------------------------------------------------

def generate_batch(batch_params: dict) -> list:
    """
    批量生成。

    batch_params 格式：
    {
        "campaign": { ... campaign级别共享参数 ... },
        "ads": [
            {"人群": "...", "尺寸/时长": "...", "素材大类": "...", "素材细分": "..."},
            ...
        ]
    }
    """
    campaign_params = batch_params.get("campaign", {})
    ads = batch_params.get("ads", [])

    results = []
    for ad_params in ads:
        # 合并 campaign + ad 参数
        merged = {**campaign_params, **ad_params}
        result = generate_full(merged)
        results.append(result)

    return results


# -------------------------------------------------------------------
# 模板展示
# -------------------------------------------------------------------

def show_template() -> dict:
    """返回命名模板信息。"""
    template = {
        "client": "小米",
        "naming_format": {
            "campaign": "mktmh_{落地页}_{国家}_{阶段}_{开始时间}-{结束时间}_{项目}_{平台}_{广告类型}_{广告目标}_{素材分类}_{预算来源}_{投放产品}_{负责人}",
            "ad_group": "{人群/定向包名称}",
            "ad": "{平台}_{广告类型}_{尺寸/时长}_{素材大类}_{落地页}_{投放产品}_{素材细分}_{开始时间}-{结束时间}",
        },
        "campaign_fields": [],
        "adgroup_fields": [],
        "ad_fields": [],
    }

    for field in CAMPAIGN_FIELDS:
        if "fixed" in field:
            continue
        info = {"name": field["name"]}
        if "enum" in field:
            info["options"] = field["enum"]
        if "description" in field:
            info["description"] = field["description"]
        template["campaign_fields"].append(info)

    for field in ADGROUP_FIELDS:
        info = {"name": field["name"]}
        if "description" in field:
            info["description"] = field["description"]
        template["adgroup_fields"].append(info)

    for field in AD_FIELDS:
        if field.get("from_campaign"):
            continue
        info = {"name": field["name"]}
        if "enum" in field:
            info["options"] = field["enum"]
        if "description" in field:
            info["description"] = field["description"]
        template["ad_fields"].append(info)

    return template


# -------------------------------------------------------------------
# 交互式模式
# -------------------------------------------------------------------

def interactive_mode():
    """交互式收集参数并生成命名。"""
    print("=" * 60)
    print("小米广告命名助手 - 交互模式")
    print("=" * 60)
    params = {}

    print("\n【Campaign 层级】")
    for field in CAMPAIGN_FIELDS:
        if "fixed" in field:
            print(f"  {field['name']}: {field['fixed']} (固定值)")
            continue
        prompt = f"  {field['name']}"
        if "enum" in field:
            prompt += f" [{'/'.join(field['enum'])}]"
        if "description" in field:
            prompt += f" ({field['description']})"
        prompt += ": "
        value = input(prompt).strip()
        params[field["name"]] = value

    print("\n【Ad Group 层级】")
    for field in ADGROUP_FIELDS:
        prompt = f"  {field['name']}"
        if "description" in field:
            prompt += f" ({field['description']})"
        prompt += ": "
        value = input(prompt).strip()
        params[field["name"]] = value

    print("\n【Ad 层级】")
    for field in AD_FIELDS:
        if field.get("from_campaign"):
            continue
        prompt = f"  {field['name']}"
        if "enum" in field:
            prompt += f" [{'/'.join(field['enum'])}]"
        if "description" in field:
            prompt += f" ({field['description']})"
        prompt += ": "
        value = input(prompt).strip()
        params[field["name"]] = value

    result = generate_full(params)
    print("\n" + "=" * 60)
    print("生成结果：")
    print(f"  Campaign: {result['campaign_name']}")
    print(f"  Ad Group: {result['ad_group_name']}")
    print(f"  Ad:       {result['ad_name']}")
    print("=" * 60)
    return result


# -------------------------------------------------------------------
# Excel 导出
# -------------------------------------------------------------------

def export_excel(results: list, output_dir: str = None) -> str:
    """导出命名结果为 Excel。"""
    if output_dir is None:
        output_dir = str(SKILL_DIR / "output")
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join(output_dir, f"xiaomi_naming_{timestamp}.xlsx")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "小米广告命名结果"

    headers = ["Campaign Name", "Ad Group Name", "Ad Name"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="DAEEF3", end_color="DAEEF3", fill_type="solid")
        cell.alignment = Alignment(horizontal="center")

    for item in results:
        ws.append([
            item.get("campaign_name", ""),
            item.get("ad_group_name", ""),
            item.get("ad_name", ""),
        ])

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 100)

    wb.save(filepath)
    return filepath


# -------------------------------------------------------------------
# CLI
# -------------------------------------------------------------------

def main():
    if hasattr(sys.stdout, 'buffer'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "template":
        tmpl = show_template()
        print(json.dumps(tmpl, ensure_ascii=False, indent=2))

    elif cmd == "interactive":
        interactive_mode()

    elif cmd == "generate":
        if len(sys.argv) < 3:
            print("用法: python xiaomi_naming_tool.py generate '<params_json>'")
            sys.exit(1)
        params = json.loads(sys.argv[2])
        result = generate_full(params)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif cmd == "batch":
        if len(sys.argv) < 3:
            print("用法: python xiaomi_naming_tool.py batch '<batch_json>'")
            sys.exit(1)
        batch_params = json.loads(sys.argv[2])
        results = generate_batch(batch_params)
        print(json.dumps(results, ensure_ascii=False, indent=2))

    elif cmd == "export":
        if len(sys.argv) < 3:
            print("用法: python xiaomi_naming_tool.py export '<results_json>' [output_dir]")
            sys.exit(1)
        results = json.loads(sys.argv[2])
        output_dir = sys.argv[3] if len(sys.argv) > 3 else None
        filepath = export_excel(results, output_dir)
        print(f"已导出: {filepath}")

    else:
        print(f"未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
