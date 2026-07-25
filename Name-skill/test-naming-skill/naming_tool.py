"""
广告命名工具 — 通用引擎，动态读取 clients/ 目录下的 Excel 规范文件。

新客户接入 = 在 clients/ 下放一个 Excel 文件，无需改代码。

用法：
  python naming_tool.py list                          — 列出可用客户
  python naming_tool.py parse <文件名1> [文件名2...]   — 解析素材文件名
  python naming_tool.py template <client>             — 查看命名模板+需补充字段
  python naming_tool.py generate <client> <params_json> <filenames_json>  — 生成命名
  python naming_tool.py export <results_json> [output_dir]  — 导出 Excel
"""
import io
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill
except ImportError:
    print("错误：需要 pip install openpyxl")
    sys.exit(1)


# -------------------------------------------------------------------
# 路径
# -------------------------------------------------------------------

SKILL_DIR = Path(__file__).parent
CLIENTS_DIR = SKILL_DIR / "clients"
MATERIAL_RULE_FILE = SKILL_DIR / "素材命名规则.xlsx"


# -------------------------------------------------------------------
# 素材文件名解析
# 分隔规则：双下划线 __ 分区域，单下划线 _ 分字段
# -------------------------------------------------------------------

# 区域1：14个字段
SEGMENT1_FIELDS = [
    ("item_id_raw", "商品ID"),         # i-2670987352
    ("time_tag", "时间标签"),            # time
    ("country", "国家"),                # TH
    ("campaign_type", "投放类型"),       # BAU
    ("team", "团队"),                   # agency
    ("material_type", "素材类型"),       # 爆款衍生
    ("hook_type", "开头类型"),           # hookhigh
    ("market", "市场标识"),             # BA
    ("template_type", "模板类型"),       # DTPL
    ("shot_type", "拍摄类型"),          # nonshot
    ("platform", "来源平台"),           # douyin
    ("brand_code", "品牌代码"),         # ELHA
    ("product_name", "产品名称"),       # 电动剃须刀
    ("client", "客户名称"),            # BlueXXX
]

# 区域2：2个字段
SEGMENT2_FIELDS = [
    ("version", "版本号"),              # V5619
    ("size", "尺寸规格"),              # S
]

# 区域3：3个字段
SEGMENT3_FIELDS = [
    ("creative_hook", "创意Hook"),      # AIHook-Pain
    ("sku_tag", "SKU标签"),            # SKU-BD
    ("bgm_type", "背景音乐"),          # HotSong
]


def parse_filename(filename: str) -> dict:
    """解析单个素材文件名，返回结构化字段 dict。"""
    # 去掉扩展名
    name = re.sub(r'\.\w+$', '', filename.strip())

    # 按双下划线分区域
    parts = name.split("__")
    result = {}

    # 区域1：14字段，按单下划线分割
    if len(parts) >= 1:
        fields = parts[0].split("_")
        for i, (key, label) in enumerate(SEGMENT1_FIELDS):
            result[key] = fields[i] if i < len(fields) else ""
        # 提取纯数字 item_id
        raw_id = result.get("item_id_raw", "")
        result["item_id"] = raw_id[2:] if raw_id.startswith("i-") else raw_id

    # 区域2：版本号_尺寸
    if len(parts) >= 2:
        seg2 = parts[1].split("_")
        result["version"] = seg2[0] if len(seg2) > 0 else ""
        result["size"] = seg2[1] if len(seg2) > 1 else ""
    else:
        result["version"] = ""
        result["size"] = ""

    # 区域3：创意Hook_SKU标签_背景音乐
    if len(parts) >= 3:
        # 区域3可能有前导空格（如" AIHook-Pain_SKU-BD_HotSong"）
        seg3_raw = parts[2].strip()
        seg3 = [s.strip() for s in seg3_raw.split("_") if s.strip()]
        result["creative_hook"] = seg3[0] if len(seg3) > 0 else "N"
        result["sku_tag"] = seg3[1] if len(seg3) > 1 else "N"
        result["bgm_type"] = seg3[2] if len(seg3) > 2 else "N"
    else:
        result["creative_hook"] = "N"
        result["sku_tag"] = "N"
        result["bgm_type"] = "N"

    # 推断素材形态
    result["media_type"] = "banner" if result.get("size", "").upper() == "S" else "video"
    result["original_filename"] = filename
    return result


# -------------------------------------------------------------------
# 通用 Excel 规范解析器
# -------------------------------------------------------------------

COLUMN_PATTERNS = {
    "level": ["层级"],
    "field_name": ["字段"],
    "field_desc": ["字段说明"],
    "field_type": ["字段类型"],
    "material_mapping": ["素材命名生成表对应字段名", "对应字段"],
    "required": ["是否必填"],
    "is_enum": ["是否枚举"],
    "enum_values": ["枚举值"],
    "separator": ["分隔符"],
    "example": ["举例", "示例"],
    "project": ["项目"],
}


def _find_column_index(headers: list, key: str) -> int:
    """根据模式匹配找到列索引，-1 表示未找到。"""
    patterns = COLUMN_PATTERNS.get(key, [])
    for i, h in enumerate(headers):
        if not h:
            continue
        for pat in patterns:
            if pat in str(h):
                return i
    return -1


def _load_client_template(filepath: str) -> dict:
    """从 Excel 文件动态加载客户命名模板。"""
    wb = openpyxl.load_workbook(filepath, data_only=True)
    ws = wb.active

    headers = [cell.value for cell in ws[1]]
    col_idx = {}
    for key in COLUMN_PATTERNS:
        col_idx[key] = _find_column_index(headers, key)

    levels = {}

    for row in ws.iter_rows(min_row=2, values_only=True):
        row_list = list(row)

        level_idx = col_idx.get("level", -1)
        if level_idx < 0 or level_idx >= len(row_list):
            continue
        level = str(row_list[level_idx] or "").strip().lower()
        if not level:
            continue

        if "campaign" in level:
            level = "campaign"
        elif "ad_group" in level or "adgroup" in level or "ad group" in level:
            level = "ad_group"
        elif "ad" in level:
            level = "ad"
        else:
            continue

        fname_idx = col_idx.get("field_name", -1)
        field_name = str(row_list[fname_idx] or "").strip() if fname_idx >= 0 else ""
        if not field_name:
            continue

        ftype_idx = col_idx.get("field_type", -1)
        field_type = str(row_list[ftype_idx] or "").strip() if ftype_idx >= 0 else ""

        mapping_idx = col_idx.get("material_mapping", -1)
        material_mapping = str(row_list[mapping_idx] or "").strip() if mapping_idx >= 0 else ""

        sep_idx = col_idx.get("separator", -1)
        separator = str(row_list[sep_idx] or "_").strip() if sep_idx >= 0 else "_"

        enum_idx = col_idx.get("enum_values", -1)
        enum_values = str(row_list[enum_idx] or "").strip() if enum_idx >= 0 else ""

        desc_idx = col_idx.get("field_desc", -1)
        field_desc = str(row_list[desc_idx] or "").strip() if desc_idx >= 0 else ""

        example_idx = col_idx.get("example", -1)
        example = str(row_list[example_idx] or "").strip() if example_idx >= 0 else ""

        source = _determine_source(field_type, material_mapping)
        material_key = _resolve_material_key(material_mapping, field_name)

        field_def = {
            "name": field_name,
            "description": field_desc,
            "source": source,
            "material_key": material_key,
            "_raw_mapping": material_mapping,
            "separator": separator,
            "enum_values": enum_values,
            "example": example,
        }

        if level not in levels:
            levels[level] = []
        levels[level].append(field_def)

    proj_idx = col_idx.get("project", -1)
    client_name = ""
    for row in ws.iter_rows(min_row=2, max_row=2, values_only=True):
        row_list = list(row)
        if proj_idx >= 0 and proj_idx < len(row_list):
            client_name = str(row_list[proj_idx] or "").strip()
        break

    return {
        "client": client_name,
        "file": os.path.basename(filepath),
        "levels": levels,
    }


def _determine_source(field_type: str, material_mapping: str) -> str:
    """判断字段来源：material / user / fixed。"""
    ft_lower = field_type.lower() if field_type else ""

    if "固定" in ft_lower:
        return "fixed"
    if "素材" in ft_lower:
        return "material"
    if "优化" in ft_lower or "输入" in ft_lower:
        return "user"

    if material_mapping:
        return "material"
    return "user"


# 素材字段中文名 → parse 结果 key 的映射
_MATERIAL_NAME_TO_KEY = {
    "商品ID": "item_id",
    "商品id": "item_id",
    "时间标签": "time_tag",
    "国家": "country",
    "投放类型": "campaign_type",
    "团队": "team",
    "素材类型": "material_type",
    "开头类型": "hook_type",
    "市场标识": "market",
    "模板类型": "template_type",
    "拍摄类型": "shot_type",
    "来源平台": "platform",
    "品牌代码": "brand_code",
    "产品名称": "product_name",
    "客户名称": "client",
    "版本号": "version",
    "尺寸规格": "size",
    "创意Hook": "creative_hook",
    "SKU标签": "sku_tag",
    "背景音乐": "bgm_type",
    "媒体类型": "media_type",
    # 兼容 lazada 风格的映射名
    "营销节点": "campaign_type",
    "OM内容方向": "market",
    "策略脚本": "template_type",
    "原物料形式": "platform",
    "品类": "brand_code",
    "品名": "product_name",
    "选品来源": "material_type",
    "视频&图片编号": "version",
    "视频编号": "version",
}


def _resolve_material_key(material_mapping: str, field_name: str) -> str:
    """将素材字段映射名解析为 parse 结果中的 key。"""
    if not material_mapping:
        return ""

    # 特殊处理：pipeline 字段（创意Hook|SKU标签|背景音乐 用竖线连接）
    creative_keywords = ["创意Hook", "SKU标签", "背景音乐", "创意类型"]
    creative_count = sum(1 for k in creative_keywords if k in material_mapping)
    if creative_count >= 2:
        return "_pipeline1"

    # 特殊处理：mapping 是说明性文字
    if "一般都是" in material_mapping or "一般为" in material_mapping:
        return "_default_value"

    # 直接匹配
    for name, key in _MATERIAL_NAME_TO_KEY.items():
        if name in material_mapping:
            return key

    # 用字段名匹配
    for name, key in _MATERIAL_NAME_TO_KEY.items():
        if name in field_name:
            return key

    return ""


# -------------------------------------------------------------------
# 客户发现
# -------------------------------------------------------------------

def discover_clients() -> dict:
    """扫描 clients/ 目录，返回 {client_name: template_dict}。"""
    clients = {}
    if not CLIENTS_DIR.exists():
        return clients

    for f in CLIENTS_DIR.glob("*.xlsx"):
        if f.name.startswith("~$"):
            continue
        try:
            tmpl = _load_client_template(str(f))
            key = f.stem.replace("-广告命名规范", "").replace("命名规范", "")
            clients[key] = tmpl
        except Exception as e:
            print(f"警告：加载 {f.name} 失败: {e}", file=sys.stderr)
    return clients


# -------------------------------------------------------------------
# 命名生成
# -------------------------------------------------------------------

def _get_field_value(field_def: dict, material: dict, params: dict) -> str:
    """获取单个字段的值。"""
    source = field_def["source"]
    name = field_def["name"]

    if source == "fixed":
        val = field_def.get("enum_values", "") or field_def.get("example", "")
        if val and "、" in val:
            val = val.split("、")[0]
        if val and "," in val:
            val = val.split(",")[0]
        if not val or val == "无":
            desc = field_def.get("description", "")
            if "默认" in desc:
                val = desc.split("默认")[-1].strip()
        return val.strip()

    elif source == "material":
        key = field_def.get("material_key", "")
        if not key:
            return ""

        # pipeline1：创意Hook|SKU标签|背景音乐 用竖线连接
        if key == "_pipeline1":
            return "|".join([
                material.get("creative_hook", "N"),
                material.get("sku_tag", "N"),
                material.get("bgm_type", "N"),
            ])

        # 默认值字段
        if key == "_default_value":
            mapping = field_def.get("_raw_mapping", "")
            if "一般都是" in mapping:
                return mapping.split("一般都是")[-1].strip()
            if "一般为" in mapping:
                return mapping.split("一般为")[-1].strip()
            return "N"

        return material.get(key, "")

    elif source == "user":
        param_key = _normalize_param_key(name)
        return params.get(param_key, params.get(name, ""))

    return ""


def _normalize_param_key(field_name: str) -> str:
    """将中文字段名标准化为参数 key。"""
    key = re.sub(r'[（(].*?[）)]', '', field_name)
    return key.strip()


def generate_names(template: dict, materials: list, params: dict) -> list:
    """根据模板生成三级命名。"""
    levels = template.get("levels", {})
    results = []

    for mat in materials:
        result = {"original_filename": mat.get("original_filename", "")}

        for level_name in ["campaign", "ad_group", "ad"]:
            fields = levels.get(level_name, [])
            if not fields:
                result[f"{level_name}_name"] = ""
                continue

            parts = []
            for i, field_def in enumerate(fields):
                value = _get_field_value(field_def, mat, params)

                if i == 0:
                    parts.append(value)
                else:
                    prev_sep = fields[i - 1].get("separator", "_")
                    if prev_sep == "无" or prev_sep == "None":
                        parts.append(value)
                    else:
                        parts.append(prev_sep + value)

            result[f"{level_name}_name"] = "".join(parts)

        results.append(result)

    return results


def get_user_fields(template: dict) -> list:
    """提取需要用户输入的字段（去重）。"""
    fields = []
    seen = set()
    levels = template.get("levels", {})

    for level_name in ["campaign", "ad_group", "ad"]:
        for field_def in levels.get(level_name, []):
            if field_def["source"] == "user":
                key = _normalize_param_key(field_def["name"])
                if key not in seen:
                    seen.add(key)
                    info = {
                        "key": key,
                        "name": field_def["name"],
                        "level": level_name,
                        "description": field_def.get("description", ""),
                    }
                    if field_def.get("enum_values"):
                        info["enum"] = field_def["enum_values"]
                    if field_def.get("example"):
                        info["example"] = field_def["example"]
                    fields.append(info)
    return fields


# -------------------------------------------------------------------
# Excel 导出
# -------------------------------------------------------------------

def export_excel(naming_results: list, output_dir: str = None) -> str:
    """导出命名结果为 Excel。"""
    if output_dir is None:
        output_dir = str(SKILL_DIR / "output")
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = os.path.join(output_dir, f"ad_naming_{timestamp}.xlsx")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "广告命名结果"

    headers = ["素材文件名", "Campaign Name", "Ad Group Name", "Ad Name"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="DAEEF3", end_color="DAEEF3", fill_type="solid")

    for item in naming_results:
        ws.append([
            item.get("original_filename", ""),
            item.get("campaign_name", ""),
            item.get("ad_group_name", ""),
            item.get("ad_name", ""),
        ])

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 80)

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

    if cmd == "list":
        clients = discover_clients()
        if not clients:
            print("未发现任何客户规范文件。请在 clients/ 目录下放置 Excel 文件。")
        else:
            print(f"可用客户 ({len(clients)} 个):")
            for key, tmpl in clients.items():
                levels_str = ", ".join(f"{k}({len(v)}字段)" for k, v in tmpl["levels"].items())
                print(f"  - {key} [{tmpl['file']}]: {levels_str}")

    elif cmd == "parse":
        filenames = sys.argv[2:]
        if not filenames:
            print("用法: python naming_tool.py parse <文件名1> [文件名2...]")
            sys.exit(1)
        results = [parse_filename(f) for f in filenames]
        print(json.dumps(results, ensure_ascii=False, indent=2))

    elif cmd == "template":
        if len(sys.argv) < 3:
            print("用法: python naming_tool.py template <client>")
            sys.exit(1)
        client_key = sys.argv[2]
        clients = discover_clients()
        tmpl = None
        for key, t in clients.items():
            if client_key.lower() in key.lower():
                tmpl = t
                break
        if not tmpl:
            print(f"未找到客户 '{client_key}'，可用: {list(clients.keys())}")
            sys.exit(1)
        user_fields = get_user_fields(tmpl)
        output = {
            "client": tmpl["client"],
            "file": tmpl["file"],
            "user_required_fields": user_fields,
            "levels_summary": {k: len(v) for k, v in tmpl["levels"].items()},
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))

    elif cmd == "generate":
        if len(sys.argv) < 5:
            print("用法: python naming_tool.py generate <client> <params_json> <filenames_json>")
            sys.exit(1)
        client_key = sys.argv[2]
        params = json.loads(sys.argv[3])
        filenames = json.loads(sys.argv[4])

        clients = discover_clients()
        tmpl = None
        for key, t in clients.items():
            if client_key.lower() in key.lower():
                tmpl = t
                break
        if not tmpl:
            print(f"未找到客户 '{client_key}'")
            sys.exit(1)

        materials = [parse_filename(f) for f in filenames]
        results = generate_names(tmpl, materials, params)
        print(json.dumps(results, ensure_ascii=False, indent=2))

    elif cmd == "export":
        if len(sys.argv) < 3:
            print("用法: python naming_tool.py export <results_json> [output_dir]")
            sys.exit(1)
        results = json.loads(sys.argv[2])
        output_dir = sys.argv[3] if len(sys.argv) > 3 else None
        filepath = export_excel(results, output_dir)
        print(filepath)

    else:
        print(f"未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
