"""
parse_requirements.py
=====================
解析海信广告文案需求 Excel 文件，提取：
- 各平台（IG/SEM/TikTok）的产品配置
- 自动检测目标语言
- 支持多语言关键字识别

用法：
    from scripts.parse_requirements import parse_requirements, detect_language
    req = parse_requirements("path/to/requirements.xlsx")
"""

import re
import json
from pathlib import Path
from typing import Any

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False


# ── 语言检测 ─────────────────────────────────────────────────────────

LANGUAGE_KEYWORDS = {
    "italian": "Italian", "italiano": "Italian", "italia": "Italian",
    "french": "French", "français": "French", "france": "French",
    "german": "German", "deutsch": "German",
    "spanish": "Spanish", "español": "Spanish",
    "portuguese": "Portuguese", "português": "Portuguese",
    "dutch": "Dutch", "nederlands": "Dutch",
    "polish": "Polish", "polski": "Polish",
    "czech": "Czech", "čeština": "Czech",
    "uk english": "UK English", "british english": "UK English",
    "english": "English",
}

MARKET_LANGUAGE_MAP = {
    "IT": "Italian", "FR": "French", "DE": "German", "ES": "Spanish",
    "PT": "Portuguese", "NL": "Dutch", "PL": "Polish", "CZ": "Czech",
    "UK": "UK English", "US": "English", "GB": "UK English",
}


def detect_language(filepath: str | Path) -> str:
    """从需求 Excel 中自动检测目标语言。
    
    检测优先级：
    1. 在单元格内容中查找 language/language/lingua 等关键字
    2. 根据市场代码推断（IT/FR/DE...）
    3. 默认 UK English
    
    Args:
        filepath: 需求 Excel 文件路径
    Returns:
        目标语言名称，如 "Italian", "UK English"
    """
    if not HAS_PANDAS:
        return "UK English"

    xls = pd.ExcelFile(filepath)

    for sheet_name in xls.sheet_names:
        try:
            df = pd.read_excel(xls, sheet_name, header=None)
        except Exception:
            continue

        for row_idx in range(min(df.shape[0], 30)):
            for col_idx in range(min(df.shape[1], 10)):
                cell = df.iloc[row_idx, col_idx]
                if pd.isna(cell):
                    continue
                cell_str = str(cell).strip().lower()

                # 检查是否有 "language" 相关标签行
                if any(kw in cell_str for kw in ["language", "lingua", "语言", "sprache", "idioma"]):
                    for search_col in range(col_idx + 1, min(df.shape[1], col_idx + 5)):
                        val = df.iloc[row_idx, search_col]
                        if pd.notna(val):
                            val_lower = str(val).strip().lower()
                            for kw, lang in LANGUAGE_KEYWORDS.items():
                                if kw in val_lower:
                                    return lang
                            val_stripped = str(val).strip()
                            if len(val_stripped) > 2 and val_stripped.isalpha():
                                return val_stripped

                # 直接在单元格内容中查找语言关键词
                for kw, lang in LANGUAGE_KEYWORDS.items():
                    if kw in cell_str and any(
                        hint in cell_str for hint in
                        ["copy in", "write in", "language:", "language=", "in " + kw]
                    ):
                        return lang

    # 根据文件名推断
    all_text = " ".join(xls.sheet_names).upper() + " " + str(filepath).upper()
    for code, lang in MARKET_LANGUAGE_MAP.items():
        if f"-{code}" in all_text or f"_{code}" in all_text:
            return lang

    return "UK English"


# ── 字段映射 ─────────────────────────────────────────────────────────

IG_SEM_FIELDS = {
    "theme|!sub": "theme",
    "sub-theme": "sub_theme",
    "copy|hashtag": "copy_hashtag",
    "product model": "product_model",
    "sales mechanism": "sales_mechanism",
    "promotional|campaign": "promotional_message",
    "landing page url|url": "landing_page",
    "ec chanel": "ec_channel",
    "language|lingua|语言": "language",
    "start": "start_time",
    "end": "end_time",
}

GOOGLE_SEM_FIELDS = {
    "theme|!sub": "theme",
    "sub-theme": "sub_theme",
    "product model": "product_model",
    "price": "price",
    "sales mechanism": "sales_mechanism",
    "promotional": "promotional_message",
    "landing page": "landing_page",
    "language|lingua|语言": "language",
    "start": "start_time",
    "end": "end_time",
}


def _extract_product_from_sheet(
    df: "pd.DataFrame", col_idx: int, field_map: dict[str, str]
) -> dict:
    """从 Excel sheet 的某一列提取产品信息。
    
    如果目标列无值，回退到 col 1（Example 列）获取共享信息。
    如果该列完全没有独有数据，则返回空 dict。
    """
    product = {}
    has_own_data = False

    for row_idx in range(min(df.shape[0], 20)):
        label = df.iloc[row_idx, 0]
        if pd.isna(label):
            continue
        label_str = str(label).strip().lower()

        val = df.iloc[row_idx, col_idx] if col_idx < df.shape[1] else None
        used_fallback = False
        if pd.isna(val) or (isinstance(val, str) and not val.strip()):
            val = df.iloc[row_idx, 1] if 1 < df.shape[1] else None
            used_fallback = True
        if pd.isna(val):
            continue
        val_str = str(val).strip()
        if not val_str:
            continue

        if not used_fallback:
            has_own_data = True

        for key_pattern, field_name in field_map.items():
            parts = key_pattern.split("|")
            match = all(p in label_str for p in parts if not p.startswith("!"))
            exclude = any(p[1:] in label_str for p in parts if p.startswith("!"))
            if match and not exclude:
                product[field_name] = val_str
                break

    return product if has_own_data else {}


# ── 解析 Copy 模板 ────────────────────────────────────────────────────

def _parse_copy_templates(xls: "pd.ExcelFile") -> dict:
    """解析需求 Excel 中的 Copy 模板 sheet（FBIG Copy / SEM Copy / Tiktok Copy）。"""
    templates = {}

    # ── FBIG Copy ──
    if "FBIG Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "FBIG Copy", header=None)
        ig_tpl = {
            "fields": [],
            "products": [],
            "char_limits": {"primary_text": 125, "headline": 40, "description": 30},
        }
        if df.shape[0] >= 1:
            for col_idx in [3, 5, 7, 9]:
                if col_idx < df.shape[1]:
                    val = df.iloc[0, col_idx]
                    if pd.notna(val) and str(val).strip():
                        product_name = str(val).strip().split("\n")[0].strip()
                        ig_tpl["products"].append({
                            "name": product_name,
                            "copy_col": col_idx,
                            "count_col": col_idx + 1,
                        })
        ig_tpl["field_row_map"] = {
            "primary_text": 2,
            "headline_1": 5, "headline_2": 6, "headline_3": 7,
            "headline_4": 8, "headline_5": 9,
            "description_1": 10, "description_2": 11, "description_3": 12,
            "description_4": 13, "description_5": 14,
            "cta": 16,
        }
        ig_tpl["headline_count"] = 5
        ig_tpl["description_count"] = 5
        templates["ig"] = ig_tpl

    # ── SEM Copy ──
    if "SEM Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "SEM Copy", header=None)
        sem_tpl = {
            "products": [],
            "char_limits": {
                "headline": 15, "description": 45,
                "display_path": 15, "business_name": 15,
            },
        }
        if df.shape[0] >= 1:
            for col_idx in [3, 5, 7, 9]:
                if col_idx < df.shape[1]:
                    val = df.iloc[0, col_idx]
                    if pd.notna(val) and str(val).strip():
                        product_name = str(val).strip().split("\n")[0].strip()
                        sem_tpl["products"].append({
                            "name": product_name,
                            "copy_col": col_idx,
                            "count_col": col_idx + 1,
                        })
        field_row_map = {}
        for i in range(7):
            field_row_map[f"headline_{i+1}"] = 2 + i
        for i in range(4):
            field_row_map[f"description_{i+1}"] = 9 + i
        field_row_map["landing_page"] = 13
        field_row_map["display_path_1"] = 15
        field_row_map["display_path_2"] = 16
        field_row_map["business_name"] = 17
        sem_tpl["field_row_map"] = field_row_map
        sem_tpl["headline_rows"] = 7
        sem_tpl["description_rows"] = 4
        templates["sem"] = sem_tpl

    # ── TikTok Copy ──
    if "Tiktok Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "Tiktok Copy", header=None)
        tk_tpl = {"products": []}
        if df.shape[0] >= 5:
            for col_idx in [2, 4, 6, 8]:
                if col_idx < df.shape[1]:
                    val = df.iloc[4, col_idx]
                    if pd.notna(val) and str(val).strip():
                        product_name = str(val).strip().split("\n")[0].strip()
                        tk_tpl["products"].append({
                            "name": product_name,
                            "copy_col": col_idx,
                            "count_col": col_idx + 1,
                        })
        tk_tpl["field_row_map"] = {
            "video_code": 6, "ad_caption": 7,
            "landing_page": 8, "cta": 9,
            "user_comment": 10, "video_download": 11,
        }
        templates["tiktok"] = tk_tpl

    return templates


# ── 主解析函数 ───────────────────────────────────────────────────────

def parse_requirements(filepath: str | Path) -> dict[str, Any]:
    """解析海信广告文案需求 Excel，提取各平台的广告配置。
    
    返回结构：
    {
        "ig": {"platform": "Instagram", "products": [...]},
        "google_sem": {"platform": "Google-SEM", "products": [...]},
        "tiktok": {"platform": "TikTok", "products": [...]},
        "sem_format": {"headline_max_chars": 15, ...},
        "copy_templates": {...},
        "detected_language": "Italian",
    }
    """
    if not HAS_PANDAS:
        return {"error": "pandas not available"}

    xls = pd.ExcelFile(filepath)
    requirements = {}

    # ── IG Sheet ──
    if "IG" in xls.sheet_names:
        df = pd.read_excel(xls, "IG", header=None)
        ig_req = {"platform": "Instagram", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, IG_SEM_FIELDS)
            if product:
                ig_req["products"].append(product)
        requirements["ig"] = ig_req

    # ── Google-SEM Sheet ──
    if "Google-SEM" in xls.sheet_names:
        df = pd.read_excel(xls, "Google-SEM", header=None)
        sem_req = {"platform": "Google-SEM", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, GOOGLE_SEM_FIELDS)
            if product:
                sem_req["products"].append(product)
        requirements["google_sem"] = sem_req

    # ── TikTok Sheet ──
    if "TikTok" in xls.sheet_names:
        df = pd.read_excel(xls, "TikTok", header=None)
        tk_req = {"platform": "TikTok", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, IG_SEM_FIELDS)
            if product:
                tk_req["products"].append(product)
        requirements["tiktok"] = tk_req

    # ── SEM Sheet (Headline/Description 格式) ──
    if "SEM" in xls.sheet_names:
        requirements["sem_format"] = {
            "platform": "SEM",
            "headline_max_chars": 15,
            "headline_min_count": 6,
            "headline_best_count": 15,
            "description_max_chars": 45,
            "description_min_count": 2,
            "display_path_max_chars": 15,
            "business_name_max_chars": 15,
        }

    # ── Copy 模板 ──
    copy_templates = _parse_copy_templates(xls)
    if copy_templates:
        requirements["copy_templates"] = copy_templates

    # ── 自动检测语言 ──
    detected = detect_language(filepath)
    requirements["detected_language"] = detected

    # ── 从产品字段提取语言（优先级高于自动检测）──
    for platform_key in ["ig", "google_sem", "tiktok"]:
        for p in requirements.get(platform_key, {}).get("products", []):
            lang_val = p.get("language", "")
            if lang_val and str(lang_val).strip().lower() not in ("n/a", "nan", ""):
                requirements["detected_language"] = str(lang_val).strip()
                break
        else:
            continue
        break

    return requirements


# ── CLI ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python parse_requirements.py <requirements.xlsx>")
        sys.exit(1)
    result = parse_requirements(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))
