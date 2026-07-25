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
MATERIAL_RULE_FILE = SKILL_DIR / "素材命名新规则.xlsx"


# -------------------------------------------------------------------
# 素材文件名解析（基于 素材命名新规则.xlsx 的固定结构）
# -------------------------------------------------------------------

# 区域1 的14个字段（按「命名拼接示例」sheet 确认的顺序）
SEGMENT1_FIELDS = [
    ("item_id_raw", "商品ID前缀"),       # i-5909657935
    ("date", "日期类型"),                 # time
    ("country", "国家"),                  # TH
    ("season", "营销节点"),               # BAU
    ("material_source", "素材来源"),       # agency
    ("product_source", "选品来源"),        # fun
    ("main_creative", "主创意"),           # skubenefit
    ("om_direction", "OM内容方向"),        # OC
    ("strategy_script", "策略脚本"),       # NONDT
    ("shooting_form", "拍摄形式"),         # nonshot
    ("video_source", "原物料形式"),        # douyin
    ("category", "品类"),                 # FMTG
    ("product_name", "品名"),             # 螃蟹跳跳球
    ("designer", "设计师"),               # BlueXXX
]


def parse_filename(filename: str) -> dict:
    """解析单个素材文件名。"""
    name = re.sub(r'\.\w+$', '', filename.strip())
    parts = name.split("__")
    result = {}

    # 区域1：14字段
    if len(parts) >= 1:
        fields = parts[0].split("_")
        for i, (key, label) in enumerate(SEGMENT1_FIELDS):
            result[key] = fields[i] if i < len(fields) else ""
        raw_id = result.get("item_id_raw", "")
        result["item_id"] = raw_id[2:] if raw_id.startswith("i-") else raw_id

    # 区域2：视频编号_尺寸
    if len(parts) >= 2:
        seg2 = parts[1].split("_")
        result["video_id"] = seg2[0] if len(seg2) > 0 else ""
        result["size"] = seg2[1] if len(seg2) > 1 else ""
    else:
        result["video_id"] = ""
        result["size"] = ""

    # 区域3：创意类型1_2_3
    if len(parts) >= 3:
        seg3 = [s for s in parts[2].split("_") if s]
        result["creative_type_1"] = seg3[0] if len(seg3) > 0 else "N"
        result["creative_type_2"] = seg3[1] if len(seg3) > 1 else "N"
        result["creative_type_3"] = seg3[2] if len(seg3) > 2 else "N"
    else:
        result["creative_type_1"] = "N"
        result["creative_type_2"] = "N"
        result["creative_type_3"] = "N"

    result["material_type"] = "banner" if result.get("size", "").upper() == "S" else "video"
    result["original_filename"] = filename
    return result


# -------------------------------------------------------------------
# 通用 Excel 规范解析器
# -------------------------------------------------------------------

# 列名模糊匹配映射
COLUMN_PATTERNS = {
    "level": ["层级"],
    "field_name": ["字段"],
    "field_desc": ["字段说明"],
    "field_type": ["字段类型"],
    "material_mapping": ["素材命名生成表对应字段名", "对应字段"],
    "required": ["是否必填"],
    "is_enum": ["是否枚举"],
    "enum_values": ["枚举值"],
    "separator": ["分隔符"],  # 匹配包含"分隔符"的列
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

    # 读取列头
    headers = [cell.value for cell in ws[1]]

    # 找到各列索引
    col_idx = {}
    for key in COLUMN_PATTERNS:
        col_idx[key] = _find_column_index(headers, key)

    # 读取所有数据行
    levels = {}  # {"campaign": [...], "ad group": [...], "ad": [...]}

    for row in ws.iter_rows(min_row=2, values_only=True):
        row_list = list(row)

        # 获取层级
        level_idx = col_idx.get("level", -1)
        if level_idx < 0 or level_idx >= len(row_list):
            continue
        level = str(row_list[level_idx] or "").strip().lower()
        if not level:
            continue

        # 标准化层级名
        if "campaign" in level:
            level = "campaign"
        elif "ad_group" in level or "adgroup" in level or "ad group" in level:
            level = "ad_group"
        elif "ad" in level:
            level = "ad"
        else:
            continue

        # 获取字段名
        fname_idx = col_idx.get("field_name", -1)
        field_name = str(row_list[fname_idx] or "").strip() if fname_idx >= 0 else ""
        if not field_name:
            continue

        # 获取字段类型
        ftype_idx = col_idx.get("field_type", -1)
        field_type = str(row_list[ftype_idx] or "").strip() if ftype_idx >= 0 else ""

        # 获取素材字段映射
        mapping_idx = col_idx.get("material_mapping", -1)
        material_mapping = str(row_list[mapping_idx] or "").strip() if mapping_idx >= 0 else ""

        # 获取分隔符
        sep_idx = col_idx.get("separator", -1)
        separator = str(row_list[sep_idx] or "_").strip() if sep_idx >= 0 else "_"

        # 获取枚举值
        enum_idx = col_idx.get("enum_values", -1)
        enum_values = str(row_list[enum_idx] or "").strip() if enum_idx >= 0 else ""

        # 获取字段说明
        desc_idx = col_idx.get("field_desc", -1)
        field_desc = str(row_list[desc_idx] or "").strip() if desc_idx >= 0 else ""

        # 获取举例
        example_idx = col_idx.get("example", -1)
        example = str(row_list[example_idx] or "").strip() if example_idx >= 0 else ""

        # 确定字段来源
        source = _determine_source(field_type, material_mapping, field_name, field_desc)

        # 确定素材字段 key
        material_key = _resolve_material_key(material_mapping, field_name)

        field_def = {
            "name": field_name,
            "description": field_desc,
            "source": source,          # "material" / "user" / "fixed"
            "material_key": material_key,
            "_raw_mapping": material_mapping,
            "separator": separator,
            "enum_values": enum_values,
            "example": example,
        }

        if level not in levels:
            levels[level] = []
        levels[level].append(field_def)

    # 提取客户名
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


def _determine_source(field_type: str, material_mapping: str, field_name: str, field_desc: str = "") -> str:
    """判断字段来源：material / user / fixed。"""
    ft_lower = field_type.lower() if field_type else ""

    if "固定" in ft_lower:
        return "fixed"
    if "素材" in ft_lower:
        return "material"
    if "优化" in ft_lower or "输入" in ft_lower:
        return "user"

    # 如果没有字段类型列（如小米），通过映射、描述和名称推断
    if material_mapping:
        return "material"

    # 字段说明中有"默认"→ 固定值
    if field_desc and "默认" in field_desc:
        return "fixed"

    # 默认为用户输入
    return "user"


# 素材文件名字段 → parse 结果 key 的映射
_MATERIAL_NAME_TO_KEY = {
    "国家": "country",
    "营销节点": "season",
    "商品id": "item_id",
    "商品ID": "item_id",
    "素材来源": "material_source",
    "选品来源": "product_source",
    "主创意": "main_creative",
    "OM内容方向": "om_direction",
    "OM 内容方向": "om_direction",
    "策略脚本": "strategy_script",
    "拍摄形式": "shooting_form",
    "原物料形式": "video_source",
    "品类": "category",
    "品名": "product_name",
    "设计师": "designer",
    "视频&图片编号": "video_id",
    "视频编号": "video_id",
    "尺寸": "size",
    "创意类型1": "creative_type_1",
    "创意类型2": "creative_type_2",
    "创意类型3": "creative_type_3",
}


def _resolve_material_key(material_mapping: str, field_name: str) -> str:
    """将素材字段映射名解析为 parse 结果中的 key。"""
    if not material_mapping:
        return ""

    # 特殊处理：如果映射中包含多个创意类型（pipeline1字段）
    creative_count = sum(1 for k in ["创意类型1", "创意类型2", "创意类型3"] if k in material_mapping)
    if creative_count >= 2:
        return "_pipeline1"  # 特殊标记，表示需要拼接三个创意类型

    # 特殊处理：mapping 写的是说明性文字（如"一般都是N"）
    if "一般都是" in material_mapping or "一般为" in material_mapping:
        return "_default_value"

    # 直接匹配
    for name, key in _MATERIAL_NAME_TO_KEY.items():
        if name in material_mapping:
            return key

    # 尝试用字段名匹配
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
        if f.name.startswith("~$"):  # 跳过临时文件
            continue
        try:
            tmpl = _load_client_template(str(f))
            # 用文件名（去扩展名）作为 key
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
        # 固定值：从枚举值、举例或描述中提取
        val = field_def.get("enum_values", "") or field_def.get("example", "")
        # 如果枚举值含多个选项，取第一个
        if val and "、" in val:
            val = val.split("、")[0]
        if val and "," in val:
            val = val.split(",")[0]
        # 如果没有枚举/举例，尝试从描述中提取"默认xxx"
        if not val or val == "无":
            desc = field_def.get("description", "")
            if "默认" in desc:
                val = desc.split("默认")[-1].strip()
        return val.strip()

    elif source == "material":
        key = field_def.get("material_key", "")
        if not key:
            return ""

        # 特殊标记：pipeline1 — 创意类型1|2|3 用竖线连接
        if key == "_pipeline1":
            return "|".join([
                material.get("creative_type_1", "N"),
                material.get("creative_type_2", "N"),
                material.get("creative_type_3", "N"),
            ])

        # 特殊标记：默认值字段（如"一般都是N"）
        if key == "_default_value":
            # 从映射描述中提取默认值
            mapping = field_def.get("_raw_mapping", "")
            if "一般都是" in mapping:
                return mapping.split("一般都是")[-1].strip()
            if "一般为" in mapping:
                return mapping.split("一般为")[-1].strip()
            return "N"

        return material.get(key, "")

    elif source == "user":
        # 用字段名作为 params 的 key（标准化）
        param_key = _normalize_param_key(name)
        return params.get(param_key, params.get(name, ""))

    return ""


def _normalize_param_key(field_name: str) -> str:
    """将中文字段名标准化为参数 key。"""
    # 去掉括号内容和特殊字符
    key = re.sub(r'[（(].*?[）)]', '', field_name)
    key = key.strip()
    return key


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
                    # 使用前一个字段的分隔符连接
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
        # 模糊匹配客户名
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
