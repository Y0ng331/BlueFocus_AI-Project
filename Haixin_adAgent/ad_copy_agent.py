"""
海信广告文案生成 Agent (LangGraph)
====================================
输入: 过往文案范例 Excel + 新文案需求 Excel
输出: 按平台/产品生成的广告文案 Excel

支持平台:
- Instagram (IG) Dark Post
- Google SEM Search Ads
- TikTok Dark Post
- SEM (Headline + Description)
"""

import os
import re
import sys
import json
import operator
import time
import copy
import requests
from typing import TypedDict, Annotated, Any
from pathlib import Path

import pandas as pd
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, END

# ── 配置 ──────────────────────────────────────────────────────────────
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", None)
LLM_API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))

# 目标语言: 通过环境变量或命令行强制指定，优先级最高
# 例: TARGET_LANGUAGE=Italian python run.py
# 或: python run.py --lang Italian
TARGET_LANGUAGE_OVERRIDE = os.getenv("TARGET_LANGUAGE", "")

# 飞书配置
FEISHU_APP_ID = os.getenv("FEISHU_APP_ID", "")
FEISHU_APP_SECRET = os.getenv("FEISHU_APP_SECRET", "")
FEISHU_SPREADSHEET_TOKEN = os.getenv("FEISHU_SPREADSHEET_TOKEN", "")
FEISHU_ENABLED = bool(FEISHU_APP_ID and FEISHU_APP_SECRET and FEISHU_SPREADSHEET_TOKEN)

DEFAULT_REF_PATH = Path(__file__).parent / "D:\Math毕设\BlueFocus\Haixin_adAgent\GB-Information for Traffic-oriented Ads Set-up - IG.csv"
DEFAULT_REQ_PATH = Path(__file__).parent / "D:\Math毕设\BlueFocus\Haixin_adAgent\GB-Information for Traffic-oriented Ads Set-up - FB_IG Copy.csv"
OUTPUT_PATH = Path(__file__).parent / "generated_ad_copies.xlsx"

# 生成参数
SEM_HEADLINE_COUNT = 15
SEM_DESCRIPTION_COUNT = 4
MAX_RETRIES = 2  # LLM 调用失败时的重试次数


# ── 通用工具函数 ──────────────────────────────────────────────────────

def _parse_json_response(text: str, expect_type: str = "array") -> Any:
    """从 LLM 响应中健壮地提取 JSON。支持 array 和 object 两种类型。"""
    # 先去掉 markdown 代码块
    text = re.sub(r'```(?:json)?\s*', '', text).strip()
    text = re.sub(r'```\s*$', '', text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 尝试提取最外层的 JSON 结构
    if expect_type == "array":
        match = re.search(r'\[.*\]', text, re.DOTALL)
    else:
        match = re.search(r'\{.*\}', text, re.DOTALL)

    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    return [] if expect_type == "array" else {}


def _llm_call_with_retry(llm, messages: list, max_retries: int = MAX_RETRIES) -> str:
    """带重试的 LLM 调用。"""
    for attempt in range(max_retries + 1):
        try:
            response = llm.invoke(messages)
            return response.content
        except Exception as e:
            if attempt < max_retries:
                wait = 2 ** attempt
                print(f"    [WARN] LLM 调用失败 (尝试 {attempt+1}/{max_retries+1}): {e}")
                print(f"    [WAIT] {wait}秒后重试...")
                time.sleep(wait)
            else:
                print(f"    [FAIL] LLM 调用最终失败: {e}")
                return ""


def _validate_char_limits(copies: dict) -> dict:
    """硬编码字符限制校验：截断超限文案，确保绝对不超标。"""
    # SEM Headlines: ≤ 15 chars
    if "headlines" in copies:
        fixed = []
        for h in copies["headlines"]:
            h = str(h).strip()
            # 去掉感叹号
            h = h.replace("!", "")
            if len(h) > 15:
                # 尝试智能截断：在词边界截断
                words = h.split()
                truncated = ""
                for w in words:
                    if len(truncated) + len(w) + (1 if truncated else 0) <= 15:
                        truncated = f"{truncated} {w}" if truncated else w
                    else:
                        break
                h = truncated if truncated else h[:15]
            if h:
                fixed.append(h)
        copies["headlines"] = fixed

    # SEM Descriptions: ≤ 45 chars
    if "descriptions" in copies:
        fixed = []
        for d in copies["descriptions"]:
            d = str(d).strip()
            if len(d) > 45:
                # 在词边界截断，加省略
                words = d.split()
                truncated = ""
                for w in words:
                    if len(truncated) + len(w) + (1 if truncated else 0) <= 42:
                        truncated = f"{truncated} {w}" if truncated else w
                    else:
                        break
                d = truncated if truncated else d[:45]
            if d:
                fixed.append(d)
        copies["descriptions"] = fixed

    # Display Paths: ≤ 15 chars
    if "display_paths" in copies:
        copies["display_paths"] = [str(p).strip()[:15] for p in copies["display_paths"]]

    # Business Name: ≤ 15 chars
    if "business_name" in copies:
        copies["business_name"] = str(copies["business_name"]).strip()[:15]

    return copies


# ── 数据解析工具 ──────────────────────────────────────────────────────

def parse_reference_copies(filepath: str | Path) -> dict[str, list[dict]]:
    """解析过往文案参考 Excel，按 sheet (市场) 提取 GDN Display + SEM 文案。"""
    xls = pd.ExcelFile(filepath)
    all_copies = {}

    for sheet_name in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name, header=None)
        market = sheet_name.replace("Creative Timeline-", "").split("（")[0]
        copies = {"market": market, "display": [], "sem": []}

        for i in range(df.shape[0]):
            for j in range(df.shape[1]):
                val = df.iloc[i, j]
                if pd.isna(val):
                    continue
                val_str = str(val).strip()

                # 提取 Headline
                if "Headline" in val_str and j + 1 < df.shape[1]:
                    text = df.iloc[i, j + 1]
                    if pd.notna(text) and str(text).strip() and str(text).strip() != "0":
                        char_limit = 30
                        if "Long" in val_str:
                            char_limit = 90
                        copies["display"].append({
                            "type": "headline",
                            "label": val_str,
                            "text": str(text).strip(),
                            "char_limit": char_limit,
                        })

                # 提取 Description
                if "Description" in val_str and "line" not in val_str.lower() and j + 1 < df.shape[1]:
                    text = df.iloc[i, j + 1]
                    if pd.notna(text) and str(text).strip() and str(text).strip() != "0":
                        copies["display"].append({
                            "type": "description",
                            "label": val_str,
                            "text": str(text).strip(),
                            "char_limit": 90,
                        })

                # 提取 Callout
                if "Callout" in val_str and "Extensions" not in val_str and j + 1 < df.shape[1]:
                    text = df.iloc[i, j + 1]
                    if pd.notna(text) and str(text).strip():
                        copies["sem"].append({
                            "type": "callout",
                            "text": str(text).strip(),
                        })

        all_copies[market] = copies

    return all_copies


def _extract_product_from_sheet(df: pd.DataFrame, col_idx: int, field_map: dict[str, str]) -> dict:
    """从 Excel sheet 的某一列提取产品信息。
    如果目标列无值，回退到 col 1（Example 列）获取共享信息（如 Theme）。
    如果该列完全没有独有数据（全靠回退），则视为无产品返回空 dict。"""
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


def _detect_language_from_excel(filepath: str | Path) -> str:
    """从需求 Excel 中检测目标语言。
    扫描所有 sheet 的标签列和内容，寻找 language / lingua / 语言 等关键词。
    如果未找到明确指定，根据市场名称(如 IT/Italy)推断，否则默认 UK English。
    """
    xls = pd.ExcelFile(filepath)
    language_keywords = {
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
    # 市场代码 → 语言映射
    market_language_map = {
        "IT": "Italian", "FR": "French", "DE": "German", "ES": "Spanish",
        "PT": "Portuguese", "NL": "Dutch", "PL": "Polish", "CZ": "Czech",
        "UK": "UK English", "US": "English", "GB": "UK English",
    }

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
                # 检查是否有 "language" 相关的标签行
                if any(kw in cell_str for kw in ["language", "lingua", "语言", "sprache", "idioma"]):
                    # 尝试读取同行右侧或下一行的值作为语言
                    for search_col in range(col_idx + 1, min(df.shape[1], col_idx + 5)):
                        val = df.iloc[row_idx, search_col]
                        if pd.notna(val):
                            val_lower = str(val).strip().lower()
                            for kw, lang in language_keywords.items():
                                if kw in val_lower:
                                    return lang
                            # 如果值本身看起来像语言名称，直接用
                            val_stripped = str(val).strip()
                            if len(val_stripped) > 2 and val_stripped.isalpha():
                                return val_stripped
                # 直接在单元格内容中查找语言关键词（如 "Copy in Italian"）
                for kw, lang in language_keywords.items():
                    if kw in cell_str and any(hint in cell_str for hint in
                        ["copy in", "write in", "language:", "language=", "in " + kw]):
                        return lang

    # 根据 sheet 名称或文件名推断市场
    all_text = " ".join(xls.sheet_names).upper() + " " + str(filepath).upper()
    for code, lang in market_language_map.items():
        if f"-{code}" in all_text or f"_{code}" in all_text or f" {code} " in all_text:
            pass  # 仅做弱匹配，不在此强制返回

    return "UK English"  # 默认


def parse_requirements(filepath: str | Path) -> dict[str, Any]:
    """解析新文案需求 Excel，提取各平台的广告配置需求。"""
    xls = pd.ExcelFile(filepath)
    requirements = {}

    ig_sem_fields = {
        "theme|!sub": "theme",
        "sub-theme": "sub_theme",
        "copy|hashtag": "copy_hashtag",
        "product model": "product_model",
        "sales mechanism": "sales_mechanism",
        "promotional|campaign": "promotional_message",
        "landing page url|url": "landing_page",
        "ec chanel": "ec_channel",
        "language|lingua|语言": "language",  # 语言字段
        "start": "start_time",
        "end": "end_time",
    }

    google_sem_fields = {
        "theme|!sub": "theme",
        "sub-theme": "sub_theme",
        "product model": "product_model",
        "price": "price",
        "sales mechanism": "sales_mechanism",
        "promotional": "promotional_message",
        "landing page": "landing_page",
        "language|lingua|语言": "language",  # 语言字段
        "start": "start_time",
        "end": "end_time",
    }

    # ── IG Sheet ──
    if "IG" in xls.sheet_names:
        df = pd.read_excel(xls, "IG", header=None)
        ig_req = {"platform": "Instagram", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, ig_sem_fields)
            if product:
                ig_req["products"].append(product)
        requirements["ig"] = ig_req

    # ── Google-SEM Sheet ──
    if "Google-SEM" in xls.sheet_names:
        df = pd.read_excel(xls, "Google-SEM", header=None)
        sem_req = {"platform": "Google-SEM", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, google_sem_fields)
            if product:
                sem_req["products"].append(product)
        requirements["google_sem"] = sem_req

    # ── TikTok Sheet ──
    if "TikTok" in xls.sheet_names:
        df = pd.read_excel(xls, "TikTok", header=None)
        tk_req = {"platform": "TikTok", "products": []}
        for col_idx in range(2, min(6, df.shape[1])):
            product = _extract_product_from_sheet(df, col_idx, ig_sem_fields)
            if product:
                tk_req["products"].append(product)
        requirements["tiktok"] = tk_req

    # ── SEM Sheet (Headline/Description 格式) ──
    if "SEM" in xls.sheet_names:
        sem_format = {
            "platform": "SEM",
            "headline_max_chars": 15,
            "headline_min_count": 6,
            "headline_best_count": 15,
            "description_max_chars": 45,
            "description_min_count": 2,
            "display_path_max_chars": 15,
            "business_name_max_chars": 15,
        }
        requirements["sem_format"] = sem_format

    # ── 解析 Copy 模板 sheet ──
    copy_templates = _parse_copy_templates(xls)
    if copy_templates:
        requirements["copy_templates"] = copy_templates

    return requirements


def _parse_copy_templates(xls: pd.ExcelFile) -> dict:
    """解析需求 Excel 中的 Copy 模板 sheet（FBIG Copy / SEM Copy / Tiktok Copy），
    提取输出字段定义、字符限制和产品列位置。"""
    templates = {}

    # ── FBIG Copy ──
    if "FBIG Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "FBIG Copy", header=None)
        ig_tpl = {
            "fields": [],
            "products": [],
            "char_limits": {
                "primary_text": 125,
                "headline": 40,
                "description": 30,
            },
        }
        # 提取产品名（Row 1, col 3/5/7/9 即 D/F/H/J）
        if df.shape[0] >= 1:
            for col_idx in [3, 5, 7, 9]:
                if col_idx < df.shape[1]:
                    val = df.iloc[0, col_idx]
                    if pd.notna(val) and str(val).strip():
                        # 产品名在第一行，可能包含Duration/DDL信息
                        product_name = str(val).strip().split("\n")[0].strip()
                        ig_tpl["products"].append({
                            "name": product_name,
                            "copy_col": col_idx,  # Copy 列
                            "count_col": col_idx + 1,  # Count 列
                        })
        # 提取字段定义（行号映射）
        field_row_map = {
            "primary_text": 2,  # Row 3 (0-indexed: 2)
            "headline_1": 5, "headline_2": 6, "headline_3": 7,
            "headline_4": 8, "headline_5": 9,
            "description_1": 10, "description_2": 11, "description_3": 12,
            "description_4": 13, "description_5": 14,
            "cta": 16,
        }
        ig_tpl["field_row_map"] = field_row_map
        ig_tpl["headline_count"] = 5
        ig_tpl["description_count"] = 5
        templates["ig"] = ig_tpl

    # ── SEM Copy ──
    if "SEM Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "SEM Copy", header=None)
        sem_tpl = {
            "products": [],
            "char_limits": {
                "headline": 15,
                "description": 45,
                "display_path": 15,
                "business_name": 15,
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
        # 行号映射
        field_row_map = {}
        for i in range(7):
            field_row_map[f"headline_{i+1}"] = 2 + i  # Row 3-9
        for i in range(4):
            field_row_map[f"description_{i+1}"] = 9 + i  # Row 10-13
        field_row_map["landing_page"] = 13
        field_row_map["display_path_1"] = 15
        field_row_map["display_path_2"] = 16
        field_row_map["business_name"] = 17
        sem_tpl["field_row_map"] = field_row_map
        sem_tpl["headline_rows"] = 7
        sem_tpl["description_rows"] = 4
        templates["sem"] = sem_tpl

    # ── Tiktok Copy ──
    if "Tiktok Copy" in xls.sheet_names:
        df = pd.read_excel(xls, "Tiktok Copy", header=None)
        tk_tpl = {
            "products": [],
        }
        if df.shape[0] >= 5:
            for col_idx in [2, 4, 6, 8]:
                if col_idx < df.shape[1]:
                    val = df.iloc[4, col_idx]  # Row 5 (0-indexed: 4)
                    if pd.notna(val) and str(val).strip():
                        product_name = str(val).strip().split("\n")[0].strip()
                        tk_tpl["products"].append({
                            "name": product_name,
                            "copy_col": col_idx,
                            "count_col": col_idx + 1,
                        })
        field_row_map = {
            "video_code": 6,  # Row 7
            "ad_caption": 7,  # Row 8
            "landing_page": 8,  # Row 9
            "cta": 9,  # Row 10
            "user_comment": 10,  # Row 11
            "video_download": 11,  # Row 12
        }
        tk_tpl["field_row_map"] = field_row_map
        templates["tiktok"] = tk_tpl

    return templates


# ── LangGraph State ──────────────────────────────────────────────────

class AgentState(TypedDict):
    reference_copies: dict
    requirements: dict
    target_language: str  # 目标语言，如 "Italian", "UK English"
    generated_copies: Annotated[dict, operator.ior]
    review_feedback: dict
    final_copies: dict


# ── LLM 实例 ─────────────────────────────────────────────────────────

def get_llm():
    kwargs = {"model": LLM_MODEL, "temperature": 0.7}
    if LLM_BASE_URL:
        kwargs["base_url"] = LLM_BASE_URL
    kwargs["api_key"] = LLM_API_KEY or os.getenv("OPENAI_API_KEY") or "sk-placeholder"
    return ChatOpenAI(**kwargs)


# ── 节点函数 ──────────────────────────────────────────────────────────

def load_data(state: AgentState) -> dict:
    """加载并解析两个 Excel 文件。"""
    ref_path = state.get("ref_path", DEFAULT_REF_PATH)
    req_path = state.get("req_path", DEFAULT_REQ_PATH)

    reference_copies = parse_reference_copies(ref_path)
    requirements = parse_requirements(req_path)

    # ── 检测目标语言 ──
    # 优先级: 1. 命令行参数 --lang  2. 环境变量 TARGET_LANGUAGE  3. Excel产品字段  4. Excel全局检测  5. 默认UK English
    target_language = TARGET_LANGUAGE_OVERRIDE  # 环境变量覆盖

    if not target_language:
        # 从产品字段中提取
        for platform_key in ["ig", "google_sem", "tiktok"]:
            for p in requirements.get(platform_key, {}).get("products", []):
                lang_val = p.get("language", "")
                if lang_val and str(lang_val).strip().lower() not in ("n/a", "nan", ""):
                    target_language = str(lang_val).strip()
                    break
            if target_language:
                break
    if not target_language:
        target_language = _detect_language_from_excel(req_path)
    print(f"  [INFO] 检测到目标语言: {target_language}")

    # ── TikTok 回退: 如果 TikTok 无实际产品数据，复用 IG 的产品列表 ──
    tk_req = requirements.get("tiktok", {})
    ig_req = requirements.get("ig", {})
    tk_products = tk_req.get("products", [])
    # 检测是否全为示例数据 (product_model 以 "E.g." 开头)
    tk_has_real_data = any(
        not str(p.get("product_model", "")).startswith("E.g.")
        for p in tk_products
    )
    if (not tk_has_real_data) and ig_req.get("products"):
        print("  [i] TikTok 需求表无具体产品数据，自动复用 IG 产品列表")
        requirements["tiktok"] = {
            "platform": "TikTok",
            "products": ig_req["products"],
        }

    # 打印解析摘要
    for platform in ["ig", "google_sem", "tiktok"]:
        req = requirements.get(platform, {})
        products = req.get("products", [])
        names = [p.get("product_model", "?") for p in products]
        print(f"  [INFO] {platform}: {len(products)} 个产品 → {names}")

    return {
        "reference_copies": reference_copies,
        "requirements": requirements,
        "target_language": target_language,
    }


# 语言 → 参考市场映射
LANGUAGE_MARKET_MAP = {
    "Italian": "IT", "French": "FR", "German": "DE",
    "Spanish": "ES", "Japanese": "JP", "Portuguese": "PT",
    "Dutch": "NL", "Polish": "PL", "Czech": "CZ",
    "UK English": "UK", "English": "US",
}


def _build_reference_examples(ref_copies: dict, target_language: str = "UK English") -> str:
    """构建参考文案的文本示例，供 LLM 学习风格。
    根据目标语言自动选择对应市场的参考文案。"""
    market = LANGUAGE_MARKET_MAP.get(target_language, "UK")
    copies = ref_copies.get(market)
    # 回退链: 目标市场 → UK → US → 任意第一个
    if not copies:
        copies = ref_copies.get("UK", ref_copies.get("US", {}))
    if not copies:
        copies = next(iter(ref_copies.values()), {})

    lines = []
    if copies:
        lines.append(f"[Reference market: {copies.get('market', market)}]")

    display = copies.get("display", [])
    for item in display[:30]:
        lines.append(f"[{item['type'].upper()} | {item['label']} | limit:{item['char_limit']}] {item['text']}")

    sem = copies.get("sem", [])
    for item in sem[:10]:
        lines.append(f"[CALLOUT] {item['text']}")

    return "\n".join(lines)


# ── 生成节点: Instagram ──────────────────────────────────────────────

IG_HEADLINE_COUNT = 5
IG_DESCRIPTION_COUNT = 5

def generate_ig_copies(state: AgentState) -> dict:
    """生成 Instagram 平台的广告文案，输出格式对齐 FBIG Copy 模板。
    每个产品生成: primary_text + 5 headlines + 5 descriptions + CTA。"""
    req = state["requirements"].get("ig")
    if not req or not req["products"]:
        return {"generated_copies": {"ig": []}}

    target_lang = state.get("target_language", "UK English")
    ref_examples = _build_reference_examples(state["reference_copies"], target_lang)
    llm = get_llm()

    # 从模板获取字符限制
    tpl = state["requirements"].get("copy_templates", {}).get("ig", {})
    char_limits = tpl.get("char_limits", {"primary_text": 125, "headline": 40, "description": 30})
    pt_limit = char_limits["primary_text"]
    h_limit = char_limits["headline"]
    d_limit = char_limits["description"]

    results = []
    for idx, product in enumerate(req["products"]):
        product_name = product.get("product_model", "unknown")
        print(f"    [GEN] IG 生成中: [{idx+1}/{len(req['products'])}] {product_name}")

        prompt = f"""You are an expert ad copywriter for Hisense, a global consumer electronics brand.
Generate Instagram dark post ad copy for the META advertising platform.

**CRITICAL: ALL ad copy MUST be written in {target_lang}.** Every word of primary_text, headlines, descriptions, and cta must be in {target_lang}.
The reference examples below are for style/tone learning only — translate and adapt the style into {target_lang}.

## Reference Ad Copy Style (learn the tone, structure, and branding):
{ref_examples}

## Campaign Requirements:
- Theme: {product.get('theme', 'N/A')}
- Sub-theme: {product.get('sub_theme', 'N/A')}
- Product Model: {product_name}
- Sales Mechanism: {product.get('sales_mechanism', 'N/A')}
- Promotional Message: {product.get('promotional_message', 'N/A')}
- EC Channel: {product.get('ec_channel', 'N/A')}
- Campaign Period: {product.get('start_time', 'N/A')} - {product.get('end_time', 'N/A')}
- Landing Page: {product.get('landing_page', 'N/A')}
- Existing Copy Draft: {product.get('copy_hashtag', 'N/A')}
- **Target Language: {target_lang}**

## Output Format (FBIG Copy Template):
Return a single JSON object with these keys:
- "primary_text": main ad copy in {target_lang}, 2-4 sentences, engaging, with emojis and hashtags. **MUST be ≤ {pt_limit} characters** (excess will be truncated by platform).
- "headlines": array of EXACTLY {IG_HEADLINE_COUNT} headline strings, each ≤ {h_limit} characters, short and punchy.
- "descriptions": array of EXACTLY {IG_DESCRIPTION_COUNT} description strings, each ≤ {d_limit} characters, concise supporting text.
- "cta": Call to Action button text in {target_lang} (e.g. "Shop Now" / "Acquista ora" / "Learn More")

## Rules:
- **ALL text content MUST be in {target_lang}** — do NOT write in English (unless target language is English)
- Keep FIFA World Cup 2026™ branding if the theme mentions it (brand names stay in original form)
- Mention specific product features and deals
- Ensure the {target_lang} text is grammatically correct and sounds natural to native speakers
- Include relevant hashtags like #Hisense #FIFAWorldCup2026 #HisenseBrandDays in primary_text
- If an existing copy draft is provided, use it as inspiration but create original copy
- Character limits are STRICT — count carefully

Return ONLY a valid JSON object. No markdown fences."""

        content = _llm_call_with_retry(llm, [
            SystemMessage(content="You are a professional ad copywriter. Always output valid JSON."),
            HumanMessage(content=prompt),
        ])

        copies = _parse_json_response(content, "object")

        # 校验基本结构
        if not isinstance(copies, dict) or "primary_text" not in copies:
            print(f"    [WARN] {product_name}: 输出格式不符，重试中...")
            content = _llm_call_with_retry(llm, [
                SystemMessage(content="Output ONLY a valid JSON object."),
                HumanMessage(content=f"Generate Instagram ad copy for Hisense {product_name}. "
                             f"Theme: {product.get('theme', '')}. Sub-theme: {product.get('sub_theme', '')}. "
                             f"Keys: primary_text (≤{pt_limit} chars), headlines (array of {IG_HEADLINE_COUNT}, each ≤{h_limit}), "
                             f"descriptions (array of {IG_DESCRIPTION_COUNT}, each ≤{d_limit}), cta. "
                             f"**ALL text in {target_lang}.** Include emojis/hashtags. JSON object only."),
            ])
            copies = _parse_json_response(content, "object")

        if not isinstance(copies, dict):
            copies = {}

        # 确保 headlines/descriptions 是列表
        if not isinstance(copies.get("headlines"), list):
            copies["headlines"] = [copies.get("headline", "")] if copies.get("headline") else []
        if not isinstance(copies.get("descriptions"), list):
            copies["descriptions"] = []

        results.append({
            "product": product_name,
            "copies": copies,
        })
        h_count = len(copies.get("headlines", []))
        d_count = len(copies.get("descriptions", []))
        print(f"    [OK] {product_name}: primary_text + {h_count} headlines + {d_count} descriptions")

    return {"generated_copies": {"ig": results}}


# ── 生成节点: Google SEM ─────────────────────────────────────────────

def generate_google_sem_copies(state: AgentState) -> dict:
    """生成 Google SEM 搜索广告文案，并硬校验字符限制。"""
    req = state["requirements"].get("google_sem")
    sem_format = state["requirements"].get("sem_format", {})
    if not req or not req["products"]:
        return {"generated_copies": {"google_sem": []}}

    target_lang = state.get("target_language", "UK English")
    ref_examples = _build_reference_examples(state["reference_copies"], target_lang)
    llm = get_llm()
    max_h = sem_format.get("headline_max_chars", 15)
    max_d = sem_format.get("description_max_chars", 45)

    results = []
    for idx, product in enumerate(req["products"]):
        product_name = product.get("product_model", "unknown")
        print(f"    [GEN] SEM 生成中: [{idx+1}/{len(req['products'])}] {product_name}")

        prompt = f"""You are an expert Google Ads copywriter for Hisense.

**CRITICAL: ALL ad copy MUST be written in {target_lang}.** Every headline, description, display path, and business name must be in {target_lang}.
The reference examples below are for style learning only — adapt into {target_lang}.

## Reference Ad Copy Style:
{ref_examples}

## Campaign Requirements:
- Theme: {product.get('theme', 'N/A')}
- Sub-theme: {product.get('sub_theme', 'N/A')}
- Product Model: {product_name}
- Sales Mechanism: {product.get('sales_mechanism', 'N/A')}
- Promotional Message: {product.get('promotional_message', 'N/A')}
- Landing Page: {product.get('landing_page', 'N/A')}
- **Target Language: {target_lang}**

## Google Responsive Search Ad Format:
- Headlines: {SEM_HEADLINE_COUNT} headlines in {target_lang}, EACH MUST be ≤ {max_h} characters (STRICTLY enforced)
  * NOT allowed: Exclamation mark (!), ALL CAPS words (e.g. "SALE" is banned, "Sale" is OK)
- Descriptions: {SEM_DESCRIPTION_COUNT} descriptions in {target_lang}, EACH MUST be ≤ {max_d} characters
- Display Paths: 2 paths in {target_lang}, each ≤ 15 chars
- Business Name: 1 name, ≤ 15 chars

## CRITICAL RULES:
1. **ALL text MUST be in {target_lang}** — do NOT write in English (brand names like "Hisense" stay as-is)
2. Count characters VERY carefully. Character limits apply to {target_lang} text.
3. Each headline must be ≤ {max_h} characters. Double-check every single one.
4. No exclamation marks anywhere in headlines.
5. Ensure {target_lang} grammar and spelling are correct.

Output as JSON object:
{{"headlines": ["h1", "h2", ...], "descriptions": ["d1", ...], "display_paths": ["p1", "p2"], "business_name": "name"}}

Return ONLY valid JSON, no markdown fences."""

        content = _llm_call_with_retry(llm, [
            SystemMessage(content="You are a professional ad copywriter. Output valid JSON. Count characters carefully."),
            HumanMessage(content=prompt),
        ])

        copies = _parse_json_response(content, "object")

        # ── 硬编码字符限制校验 ──
        copies = _validate_char_limits(copies)

        # 校验 headline 数量，不足则补充
        headlines = copies.get("headlines", [])
        if len(headlines) < SEM_HEADLINE_COUNT:
            print(f"    [WARN] {product_name}: 只有 {len(headlines)} 条 headline，补充生成中...")
            need = SEM_HEADLINE_COUNT - len(headlines)
            content = _llm_call_with_retry(llm, [
                SystemMessage(content="Output ONLY a JSON array of strings."),
                HumanMessage(content=f"Generate {need} more Google SEM headlines for Hisense {product_name}. "
                             f"Each headline MUST be ≤ {max_h} characters. No exclamation marks. **Write in {target_lang}.** "
                             f"Already have: {headlines}. Generate different ones. Return JSON array only."),
            ])
            extra = _parse_json_response(content, "array")
            if isinstance(extra, list):
                for h in extra:
                    h = str(h).strip().replace("!", "")
                    if len(h) <= max_h and h:
                        headlines.append(h)
                copies["headlines"] = headlines[:SEM_HEADLINE_COUNT]
                copies = _validate_char_limits(copies)

        # 打印字符统计
        for h in copies.get("headlines", []):
            if len(h) > max_h:
                print(f"    [!] 超限 headline: \"{h}\" ({len(h)} > {max_h})")

        results.append({
            "product": product_name,
            "copies": copies,
        })
        print(f"    [OK] {product_name}: {len(copies.get('headlines', []))} headlines, {len(copies.get('descriptions', []))} descriptions")

    return {"generated_copies": {"google_sem": results}}


# ── 生成节点: TikTok ─────────────────────────────────────────────────

def generate_tiktok_copies(state: AgentState) -> dict:
    """生成 TikTok 平台的广告文案，输出格式对齐 Tiktok Copy 模板。
    每个产品生成: ad_caption + cta。"""
    req = state["requirements"].get("tiktok")
    if not req or not req["products"]:
        print("    [i] TikTok: 无产品数据，跳过")
        return {"generated_copies": {"tiktok": []}}

    target_lang = state.get("target_language", "UK English")
    ref_examples = _build_reference_examples(state["reference_copies"], target_lang)
    llm = get_llm()

    results = []
    for idx, product in enumerate(req["products"]):
        product_name = product.get("product_model", "unknown")
        print(f"    [GEN] TikTok 生成中: [{idx+1}/{len(req['products'])}] {product_name}")

        prompt = f"""You are an expert TikTok ad copywriter for Hisense.

**CRITICAL: ALL ad copy MUST be written in {target_lang}.** Every word of ad_caption and cta must be in {target_lang}.
The reference examples below are for style learning only — adapt into {target_lang}.

## Reference Ad Copy Style:
{ref_examples}

## Campaign Requirements:
- Theme: {product.get('theme', 'N/A')}
- Sub-theme: {product.get('sub_theme', 'N/A')}
- Product Model: {product_name}
- Sales Mechanism: {product.get('sales_mechanism', 'N/A')}
- Promotional Message: {product.get('promotional_message', 'N/A')}
- EC Channel: {product.get('ec_channel', 'N/A')}
- Campaign Period: {product.get('start_time', 'N/A')} - {product.get('end_time', 'N/A')}
- **Target Language: {target_lang}**

## Output Format (Tiktok Copy Template):
Return a single JSON object with these keys:
- "ad_caption": TikTok in-feed ad caption in {target_lang}. Catchy, trendy, 1-3 sentences with emojis and hashtags. This will be the video post caption.
- "cta": CTA button text in {target_lang} (e.g. "Shop Now" / "Acquista ora" / "Learn More")

## Rules:
- **ALL text content MUST be in {target_lang}** — do NOT write in English (brand names like "Hisense" stay as-is)
- Be trendy, engaging, concise — TikTok audience expects short, punchy copy
- Ensure the {target_lang} text is grammatically correct and natural-sounding
- Include hashtags like #Hisense #FIFAWorldCup2026 #HisenseBrandDays
- Mention specific product and deals

Return ONLY a valid JSON object. No markdown fences."""

        content = _llm_call_with_retry(llm, [
            SystemMessage(content="You are a professional ad copywriter. Always output valid JSON."),
            HumanMessage(content=prompt),
        ])

        copies = _parse_json_response(content, "object")

        # 校验基本结构
        if not isinstance(copies, dict) or "ad_caption" not in copies:
            print(f"    [WARN] {product_name}: 输出格式不符，重试中...")
            content = _llm_call_with_retry(llm, [
                SystemMessage(content="Output ONLY a valid JSON object."),
                HumanMessage(content=f"Generate TikTok ad copy for Hisense {product_name}. "
                             f"Theme: {product.get('theme', '')}. "
                             f"Keys: ad_caption, cta. **Write ALL text in {target_lang}.** Emojis, hashtags. JSON object only."),
            ])
            copies = _parse_json_response(content, "object")

        if not isinstance(copies, dict):
            copies = {}

        results.append({
            "product": product_name,
            "copies": copies,
        })
        caption_len = len(copies.get("ad_caption", ""))
        print(f"    [OK] {product_name}: ad_caption ({caption_len} chars) + cta")

    return {"generated_copies": {"tiktok": results}}


# ── 审核节点 ──────────────────────────────────────────────────────────

def review_copies(state: AgentState) -> dict:
    """审核生成的文案：检查字符限制、品牌一致性、语言正确性、语义合理性。"""
    llm = get_llm()
    generated = state.get("generated_copies", {})
    target_lang = state.get("target_language", "UK English")

    # 先做一轮硬校验统计
    issues_found = []

    # ── IG 硬校验 ──
    ig_data = generated.get("ig", [])
    for item in ig_data:
        product = item.get("product", "")
        copies = item.get("copies", {})
        pt = copies.get("primary_text", "")
        if pt and len(pt) > 125:
            issues_found.append(f"IG primary_text for {product}: {len(pt)} chars (>125)")
        for i, h in enumerate(copies.get("headlines", [])):
            if len(h) > 40:
                issues_found.append(f"IG headline #{i+1} for {product}: \"{h}\" = {len(h)} chars (>40)")
        for i, d in enumerate(copies.get("descriptions", [])):
            if len(d) > 30:
                issues_found.append(f"IG description #{i+1} for {product}: \"{d}\" = {len(d)} chars (>30)")

    # ── SEM 硬校验 ──
    sem_data = generated.get("google_sem", [])
    for item in sem_data:
        product = item.get("product", "")
        copies = item.get("copies", {})
        for i, h in enumerate(copies.get("headlines", [])):
            if len(h) > 15:
                issues_found.append(f"SEM headline #{i+1} for {product}: \"{h}\" = {len(h)} chars (>15)")
            if "!" in h:
                issues_found.append(f"SEM headline #{i+1} for {product}: \"{h}\" contains '!'")
        for i, d in enumerate(copies.get("descriptions", [])):
            if len(d) > 45:
                issues_found.append(f"SEM description #{i+1} for {product}: \"{d}\" = {len(d)} chars (>45)")

    if issues_found:
        print(f"    [WARN] 硬校验发现 {len(issues_found)} 个问题:")
        for issue in issues_found[:5]:
            print(f"      - {issue}")

    review_prompt = f"""You are an ad copy reviewer for Hisense. Review the following generated ad copies.
**The required target language is: {target_lang}.**

## Generated Copies:
{json.dumps(generated, indent=2, ensure_ascii=False)[:8000]}

## Review Checklist:

### A. Format & Character Limits
1. **IG character limits**: primary_text ≤ 125 chars, each headline ≤ 40 chars, each description ≤ 30 chars
2. **SEM character limits**: headlines ≤ 15 chars, descriptions ≤ 45 chars
3. No exclamation marks (!) in Google SEM headlines
4. No full-word capitalization in SEM headlines (e.g., "SALE" banned, "Sale" OK)
5. IG: each product should have primary_text + 5 headlines + 5 descriptions + cta
6. TikTok: each product should have ad_caption + cta

### B. Language Compliance (CRITICAL)
6. **Language check**: ALL ad copy text (primary_text, headline, cta, ad_text, descriptions) MUST be written in {target_lang}.
   - Flag ANY text that is written in the wrong language (e.g., English text when {target_lang} is required)
   - Brand names (Hisense, FIFA World Cup 2026™) and hashtags may remain in English — that is OK
   - But all descriptive/promotional text MUST be in {target_lang}
7. **Grammar & spelling**: Check that the {target_lang} text is grammatically correct with proper spelling
   - Flag awkward phrasing, incorrect conjugations, wrong gender agreements, or unnatural expressions
8. **Semantic correctness**: Verify the meaning of the {target_lang} text makes sense:
   - Does the copy accurately convey the product features and promotions?
   - Are there any mistranslations or nonsensical phrases?
   - Is the tone appropriate for the platform (IG=engaging, TikTok=trendy, SEM=concise)?

### C. Brand Consistency
9. Brand consistency: Hisense branding, FIFA World Cup 2026™ where applicable

For each violation, provide: platform, product, field, original_text, issue, suggested_fix.
- For language violations, set issue to start with "[LANGUAGE]"
- For semantic violations, set issue to start with "[SEMANTIC]"
- For grammar violations, set issue to start with "[GRAMMAR]"

Output as JSON: {{"violations": [...]}}. If no violations: {{"violations": []}}.
Return ONLY valid JSON, no markdown fences."""

    content = _llm_call_with_retry(llm, [
        SystemMessage(content=f"You are a professional ad reviewer fluent in {target_lang}. "
                      f"Pay special attention to language correctness — all copy must be in {target_lang}. "
                      f"Always output valid JSON."),
        HumanMessage(content=review_prompt),
    ])

    feedback = _parse_json_response(content, "object")
    if not isinstance(feedback, dict) or "violations" not in feedback:
        feedback = {"violations": []}

    violations = feedback.get("violations", [])
    lang_violations = [v for v in violations if any(
        tag in v.get("issue", "") for tag in ["[LANGUAGE]", "[GRAMMAR]", "[SEMANTIC]"]
    )]
    print(f"    [NOTE] 审核完成: {len(violations)} 个违规 (其中语言/语义相关: {len(lang_violations)} 个)")

    return {"review_feedback": feedback}


def fix_copies(state: AgentState) -> dict:
    """根据审核反馈修复文案。
    策略：以原始数据为基础，只让 LLM 修复有问题的字段，然后合并回去。
    避免让 LLM 返回完整 JSON 导致数据丢失。"""
    feedback = state.get("review_feedback", {})
    violations = feedback.get("violations", [])
    generated = state.get("generated_copies", {})
    target_lang = state.get("target_language", "UK English")

    if not violations:
        # 即使无违规，也对 SEM 做硬编码字符限制修复
        final = copy.deepcopy(generated)
        sem_data = final.get("google_sem", [])
        for item in sem_data:
            if "copies" in item:
                item["copies"] = _validate_char_limits(item["copies"])
        return {"final_copies": final}

    # 以原始数据深拷贝为基础
    final = copy.deepcopy(generated)

    # 对 SEM 做硬编码修复（不依赖 LLM）
    sem_data = final.get("google_sem", [])
    for item in sem_data:
        if "copies" in item:
            item["copies"] = _validate_char_limits(item["copies"])

    # 对 IG 和 TikTok 的文案问题 + 所有语言/语义问题，让 LLM 逐条修复
    ig_violations = [v for v in violations if v.get("platform", "").lower() in ("ig", "instagram")]
    tk_violations = [v for v in violations if v.get("platform", "").lower() == "tiktok"]
    lang_violations = [v for v in violations if any(
        tag in v.get("issue", "") for tag in ["[LANGUAGE]", "[GRAMMAR]", "[SEMANTIC]"]
    ) and v.get("platform", "").lower() not in ("ig", "instagram", "tiktok")]

    all_llm_violations = ig_violations + tk_violations + lang_violations
    if all_llm_violations:
        llm = get_llm()
        for v in all_llm_violations:
            original = v.get("original_text", "")
            issue = v.get("issue", "")
            suggested = v.get("suggested_fix", "")
            if original and issue:
                # 针对语言问题使用更具针对性的修复提示
                if any(tag in issue for tag in ["[LANGUAGE]", "[GRAMMAR]", "[SEMANTIC]"]):
                    fix_prompt = (
                        f"Fix the following ad copy issue. The text MUST be in {target_lang}.\n"
                        f"Original: {original}\nIssue: {issue}\nSuggested fix: {suggested}\n\n"
                        f"Return ONLY the corrected text in {target_lang}, nothing else:"
                    )
                    sys_msg = f"Fix the ad copy. Ensure the output is grammatically correct {target_lang}. Return ONLY the corrected text."
                else:
                    fix_prompt = f"Original: {original}\nIssue: {issue}\nSuggested fix: {suggested}\n\nReturn only the corrected text:"
                    sys_msg = "Fix the ad copy issue. Return ONLY the corrected text, nothing else."

                content = _llm_call_with_retry(llm, [
                    SystemMessage(content=sys_msg),
                    HumanMessage(content=fix_prompt),
                ])
                if content and content.strip():
                    # 在 final 数据中查找并替换
                    _replace_text_in_copies(final, original, content.strip())

    violations_count = len(violations)
    print(f"    [OK] Fix complete: {violations_count} violations processed")

    return {"final_copies": final}


def _replace_text_in_copies(data: Any, old_text: str, new_text: str):
    """递归查找并替换文案数据中的特定文本。"""
    if isinstance(data, dict):
        for key, val in data.items():
            if isinstance(val, str) and val.strip() == old_text.strip():
                data[key] = new_text
            else:
                _replace_text_in_copies(val, old_text, new_text)
    elif isinstance(data, list):
        for i, item in enumerate(data):
            if isinstance(item, str) and item.strip() == old_text.strip():
                data[i] = new_text
            else:
                _replace_text_in_copies(item, old_text, new_text)


def should_fix(state: AgentState) -> str:
    """判断是否需要修复文案。"""
    violations = state.get("review_feedback", {}).get("violations", [])
    return "fix" if violations else "done"


# ── 飞书 API 工具函数 ────────────────────────────────────────────────

FEISHU_BASE = "https://open.feishu.cn/open-apis"

def _feishu_get_tenant_token() -> str:
    """获取飞书 tenant_access_token。"""
    url = f"{FEISHU_BASE}/auth/v3/tenant_access_token/internal"
    resp = requests.post(url, json={
        "app_id": FEISHU_APP_ID,
        "app_secret": FEISHU_APP_SECRET,
    }, timeout=10)
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"飞书认证失败: {data.get('msg', data)}")
    return data["tenant_access_token"]


def _feishu_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _feishu_get_sheet_id(token: str, spreadsheet_token: str, title: str) -> str | None:
    """按名称查找 Sheet ID，找不到返回 None。"""
    url = f"{FEISHU_BASE}/sheets/v3/spreadsheets/{spreadsheet_token}/sheets/query"
    resp = requests.get(url, headers=_feishu_headers(token), timeout=10)
    data = resp.json()
    for sheet in data.get("data", {}).get("sheets", []):
        if sheet.get("title") == title:
            return sheet["sheet_id"]
    return None


def _feishu_create_sheet(token: str, spreadsheet_token: str, title: str) -> str:
    """创建新 Sheet 并返回 sheet_id。"""
    url = f"{FEISHU_BASE}/sheets/v2/spreadsheets/{spreadsheet_token}/sheets_batch_update"
    resp = requests.post(url, headers=_feishu_headers(token), json={
        "requests": [{"addSheet": {"properties": {"title": title}}}]
    }, timeout=10)
    data = resp.json()
    replies = data.get("data", {}).get("replies", [])
    if replies:
        return replies[0].get("addSheet", {}).get("properties", {}).get("sheetId", "")
    raise RuntimeError(f"飞书创建 Sheet 失败: {data}")


def _feishu_ensure_sheet(token: str, spreadsheet_token: str, title: str) -> str:
    """确保 Sheet 存在（存在则清空，不存在则创建），返回 sheet_id。"""
    sheet_id = _feishu_get_sheet_id(token, spreadsheet_token, title)
    if sheet_id:
        # 清空现有数据：写入空值前先获取范围 — 简单方案：直接覆盖即可
        return sheet_id
    return _feishu_create_sheet(token, spreadsheet_token, title)


def _feishu_write_rows(token: str, spreadsheet_token: str, sheet_id: str, rows: list[list]):
    """将二维数组写入飞书 Sheet（从 A1 开始覆盖）。"""
    if not rows:
        return
    num_rows = len(rows)
    num_cols = max(len(r) for r in rows)
    # 转成列号字母
    end_col = chr(ord("A") + num_cols - 1) if num_cols <= 26 else "Z"
    range_str = f"{sheet_id}!A1:{end_col}{num_rows}"

    # 补齐每行长度
    padded = [row + [""] * (num_cols - len(row)) for row in rows]

    url = f"{FEISHU_BASE}/sheets/v2/spreadsheets/{spreadsheet_token}/values"
    resp = requests.put(url, headers=_feishu_headers(token), json={
        "valueRange": {
            "range": range_str,
            "values": padded,
        }
    }, timeout=30)
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(f"飞书写入失败: {data.get('msg', data)}")


def _build_ig_rows(ig_data: list) -> list[list]:
    """构建 IG Sheet 二维数组（含表头），对齐 FBIG Copy 模板格式。"""
    header = ["Product", "Primary Text", "P Chars"]
    for i in range(1, 6):
        header.extend([f"Headline {i}", f"H{i} Chars"])
    for i in range(1, 6):
        header.extend([f"Description {i}", f"D{i} Chars"])
    header.append("CTA")
    rows = [header]

    for item in ig_data:
        product = item.get("product", "")
        copies = item.get("copies", {})
        if not copies:
            rows.append([product, "[WARN] 生成失败"] + [""] * (len(header) - 2))
            continue

        pt = copies.get("primary_text", "")
        headlines = copies.get("headlines", [])
        descriptions = copies.get("descriptions", [])
        cta = copies.get("cta", "")

        row = [product, pt, len(pt)]
        for i in range(5):
            h = headlines[i] if i < len(headlines) else ""
            row.extend([h, len(h) if h else 0])
        for i in range(5):
            d = descriptions[i] if i < len(descriptions) else ""
            row.extend([d, len(d) if d else 0])
        row.append(cta)
        rows.append(row)

    return rows


def _build_sem_rows(sem_data: list) -> list[list]:
    """构建 Google-SEM Sheet 二维数组（含表头）。"""
    rows = [["Product", "Headline", "H Chars", "H OK?", "Description", "D Chars", "D OK?", "Display Path", "Business Name"]]
    for item in sem_data:
        product = item.get("product", "")
        copies = item.get("copies", {})
        headlines = copies.get("headlines", [])
        descriptions = copies.get("descriptions", [])
        display_paths = copies.get("display_paths", [])
        business_name = copies.get("business_name", "")
        max_rows = max(len(headlines), len(descriptions), 1)
        for i in range(max_rows):
            h = headlines[i] if i < len(headlines) else ""
            d = descriptions[i] if i < len(descriptions) else ""
            rows.append([
                product if i == 0 else "",
                h, len(h),
                "OK" if 0 < len(h) <= 15 else ("" if not h else "OVER"),
                d, len(d),
                "OK" if 0 < len(d) <= 45 else ("" if not d else "OVER"),
                display_paths[i] if i < len(display_paths) else "",
                business_name if i == 0 else "",
            ])
        rows.append([""] * 9)  # 空行分隔
    return rows


def _build_tiktok_rows(tk_data: list) -> list[list]:
    """构建 TikTok Sheet 二维数组（含表头），对齐 Tiktok Copy 模板格式。"""
    rows = [["Product", "Ad Caption", "Caption Chars", "CTA"]]
    for item in tk_data:
        product = item.get("product", "")
        copies = item.get("copies", {})
        if not copies:
            rows.append([product, "[WARN] 生成失败", 0, ""])
            continue
        caption = copies.get("ad_caption", "")
        cta = copies.get("cta", "")
        rows.append([product, caption, len(caption), cta])
    return rows


def export_to_feishu(final: dict) -> bool:
    """将最终文案导出到飞书电子表格。成功返回 True。"""
    if not FEISHU_ENABLED:
        print("  [SKIP] 飞书未配置，跳过飞书导出")
        return False

    try:
        token = _feishu_get_tenant_token()
        st = FEISHU_SPREADSHEET_TOKEN

        # ── IG Sheet ──
        ig_data = final.get("ig", [])
        if ig_data:
            sheet_id = _feishu_ensure_sheet(token, st, "Instagram")
            _feishu_write_rows(token, st, sheet_id, _build_ig_rows(ig_data))
            print("  [OK] 飞书 Instagram Sheet 写入完成")

        # ── Google-SEM Sheet ──
        sem_data = final.get("google_sem", [])
        if sem_data:
            sheet_id = _feishu_ensure_sheet(token, st, "Google-SEM")
            _feishu_write_rows(token, st, sheet_id, _build_sem_rows(sem_data))
            print("  [OK] 飞书 Google-SEM Sheet 写入完成")

        # ── TikTok Sheet ──
        tk_data = final.get("tiktok", [])
        if tk_data:
            sheet_id = _feishu_ensure_sheet(token, st, "TikTok")
            _feishu_write_rows(token, st, sheet_id, _build_tiktok_rows(tk_data))
            print("  [OK] 飞书 TikTok Sheet 写入完成")

        print(f"  [OK] 飞书导出完成: https://bytedance.feishu.cn/sheets/{st}")
        return True

    except Exception as e:
        print(f"  [FAIL] 飞书导出失败: {e}")
        print("  [INFO] 将使用本地 Excel 导出作为兜底")
        return False


# ── 回填到原始需求 Excel 的 Copy 模板 sheet ──────────────────────────

def export_to_copy_templates(final: dict, req_path: Path, copy_templates: dict):
    """将生成的文案回填到需求 Excel 的 Copy 模板 sheet（FBIG Copy / SEM Copy / Tiktok Copy）。
    使用 openpyxl 直接修改原始文件。"""
    try:
        from openpyxl import load_workbook
    except ImportError:
        print("  [SKIP] openpyxl 未安装，跳过回填")
        return

    try:
        wb = load_workbook(req_path)
    except Exception as e:
        print(f"  [FAIL] 无法打开需求 Excel: {e}")
        return

    # ── 回填 FBIG Copy ──
    ig_tpl = copy_templates.get("ig", {})
    ig_data = final.get("ig", [])
    if ig_tpl and ig_data and "FBIG Copy" in wb.sheetnames:
        ws = wb["FBIG Copy"]
        field_map = ig_tpl.get("field_row_map", {})
        products = ig_tpl.get("products", [])

        for p_idx, tpl_product in enumerate(products):
            if p_idx >= len(ig_data):
                break
            copies = ig_data[p_idx].get("copies", {})
            copy_col = tpl_product["copy_col"] + 1  # openpyxl 1-indexed
            count_col = tpl_product["count_col"] + 1

            # primary_text
            pt = copies.get("primary_text", "")
            pt_row = field_map.get("primary_text", 2) + 1  # 0-indexed → 1-indexed
            ws.cell(row=pt_row, column=copy_col, value=pt)
            ws.cell(row=pt_row, column=count_col, value=len(pt))

            # headlines 1-5
            headlines = copies.get("headlines", [])
            for i in range(5):
                row_key = f"headline_{i+1}"
                if row_key in field_map:
                    row_num = field_map[row_key] + 1
                    h = headlines[i] if i < len(headlines) else ""
                    ws.cell(row=row_num, column=copy_col, value=h)
                    ws.cell(row=row_num, column=count_col, value=len(h))

            # descriptions 1-5
            descriptions = copies.get("descriptions", [])
            for i in range(5):
                row_key = f"description_{i+1}"
                if row_key in field_map:
                    row_num = field_map[row_key] + 1
                    d = descriptions[i] if i < len(descriptions) else ""
                    ws.cell(row=row_num, column=copy_col, value=d)
                    ws.cell(row=row_num, column=count_col, value=len(d))

            # CTA
            cta = copies.get("cta", "")
            cta_row = field_map.get("cta", 16) + 1
            ws.cell(row=cta_row, column=copy_col, value=cta)

        print("  [OK] FBIG Copy sheet 回填完成")

    # ── 回填 SEM Copy ──
    sem_tpl = copy_templates.get("sem", {})
    sem_data = final.get("google_sem", [])
    if sem_tpl and sem_data and "SEM Copy" in wb.sheetnames:
        ws = wb["SEM Copy"]
        field_map = sem_tpl.get("field_row_map", {})
        products = sem_tpl.get("products", [])

        for p_idx, tpl_product in enumerate(products):
            if p_idx >= len(sem_data):
                break
            copies = sem_data[p_idx].get("copies", {})
            copy_col = tpl_product["copy_col"] + 1
            count_col = tpl_product["count_col"] + 1

            # headlines
            headlines = copies.get("headlines", [])
            headline_rows = sem_tpl.get("headline_rows", 7)
            for i in range(min(len(headlines), headline_rows)):
                row_key = f"headline_{i+1}"
                if row_key in field_map:
                    row_num = field_map[row_key] + 1
                    ws.cell(row=row_num, column=copy_col, value=headlines[i])
                    ws.cell(row=row_num, column=count_col, value=len(headlines[i]))

            # descriptions
            descriptions = copies.get("descriptions", [])
            for i in range(min(len(descriptions), 4)):
                row_key = f"description_{i+1}"
                if row_key in field_map:
                    row_num = field_map[row_key] + 1
                    ws.cell(row=row_num, column=copy_col, value=descriptions[i])
                    ws.cell(row=row_num, column=count_col, value=len(descriptions[i]))

            # display paths
            display_paths = copies.get("display_paths", [])
            for i in range(min(len(display_paths), 2)):
                row_key = f"display_path_{i+1}"
                if row_key in field_map:
                    row_num = field_map[row_key] + 1
                    ws.cell(row=row_num, column=copy_col, value=display_paths[i])
                    ws.cell(row=row_num, column=count_col, value=len(display_paths[i]))

            # business name
            bn = copies.get("business_name", "")
            bn_row_key = "business_name"
            if bn_row_key in field_map:
                row_num = field_map[bn_row_key] + 1
                ws.cell(row=row_num, column=copy_col, value=bn)
                ws.cell(row=row_num, column=count_col, value=len(bn))

        print("  [OK] SEM Copy sheet 回填完成")

    # ── 回填 Tiktok Copy ──
    tk_tpl = copy_templates.get("tiktok", {})
    tk_data = final.get("tiktok", [])
    if tk_tpl and tk_data and "Tiktok Copy" in wb.sheetnames:
        ws = wb["Tiktok Copy"]
        field_map = tk_tpl.get("field_row_map", {})
        products = tk_tpl.get("products", [])

        for p_idx, tpl_product in enumerate(products):
            if p_idx >= len(tk_data):
                break
            copies = tk_data[p_idx].get("copies", {})
            copy_col = tpl_product["copy_col"] + 1
            count_col = tpl_product["count_col"] + 1

            # ad_caption
            caption = copies.get("ad_caption", "")
            cap_row = field_map.get("ad_caption", 7) + 1
            ws.cell(row=cap_row, column=copy_col, value=caption)
            ws.cell(row=cap_row, column=count_col, value=len(caption))

            # CTA
            cta = copies.get("cta", "")
            cta_row = field_map.get("cta", 9) + 1
            ws.cell(row=cta_row, column=copy_col, value=cta)
            ws.cell(row=cta_row, column=count_col, value=len(cta))

        print("  [OK] Tiktok Copy sheet 回填完成")

    # 保存
    try:
        wb.save(req_path)
        print(f"  [OK] 已回填到需求 Excel: {req_path}")
    except Exception as e:
        # 如果原文件被占用，保存到备份路径
        backup_path = req_path.parent / f"filled_{req_path.name}"
        try:
            wb.save(backup_path)
            print(f"  [OK] 原文件被占用，已保存到: {backup_path}")
        except Exception as e2:
            print(f"  [FAIL] 回填保存失败: {e2}")


# ── 导出节点 ──────────────────────────────────────────────────────────

def export_to_excel(state: AgentState) -> dict:
    """将最终文案导出为 Excel + 飞书电子表格（如已配置）+ 回填原始需求 Excel。"""
    final = state.get("final_copies", state.get("generated_copies", {}))

    # ── 安全网: 确保 SEM 字符限制（无论是否经过 fix 节点） ──
    for item in final.get("google_sem", []):
        if "copies" in item:
            item["copies"] = _validate_char_limits(item["copies"])

    # ── 回填到原始需求 Excel 的 Copy 模板 sheet ──
    req_path = state.get("req_path", DEFAULT_REQ_PATH)
    copy_templates = state.get("requirements", {}).get("copy_templates", {})
    if copy_templates:
        print("\n  [STEP] 回填到需求 Excel Copy 模板...")
        export_to_copy_templates(final, Path(req_path), copy_templates)

    # ── 飞书导出（优先尝试） ──
    feishu_ok = export_to_feishu(final)

    # ── 本地 Excel 导出（始终执行，作为备份） ──

    with pd.ExcelWriter(OUTPUT_PATH, engine="openpyxl") as writer:

        # ── IG Sheet ──
        ig_data = final.get("ig", [])
        if ig_data:
            ig_rows = _build_ig_rows(ig_data)
            if len(ig_rows) > 1:
                pd.DataFrame(ig_rows[1:], columns=ig_rows[0]).to_excel(writer, sheet_name="Instagram", index=False)

        # ── Google SEM Sheet ──
        sem_data = final.get("google_sem", [])
        if sem_data:
            rows = []
            for item in sem_data:
                product = item.get("product", "")
                copies = item.get("copies", {})
                headlines = copies.get("headlines", [])
                descriptions = copies.get("descriptions", [])
                display_paths = copies.get("display_paths", [])
                business_name = copies.get("business_name", "")

                max_rows = max(len(headlines), len(descriptions), 1)
                for i in range(max_rows):
                    row = {"Product": product if i == 0 else ""}
                    h = headlines[i] if i < len(headlines) else ""
                    d = descriptions[i] if i < len(descriptions) else ""
                    row["Headline"] = h
                    row["H Chars"] = len(h)
                    row["H OK?"] = "✓" if 0 < len(h) <= 15 else ("" if not h else "✗ OVER")
                    row["Description"] = d
                    row["D Chars"] = len(d)
                    row["D OK?"] = "✓" if 0 < len(d) <= 45 else ("" if not d else "✗ OVER")
                    row["Display Path"] = display_paths[i] if i < len(display_paths) else ""
                    row["Business Name"] = business_name if i == 0 else ""
                    rows.append(row)
                rows.append({})  # 空行分隔
            if rows:
                pd.DataFrame(rows).to_excel(writer, sheet_name="Google-SEM", index=False)

        # ── TikTok Sheet ──
        tk_data = final.get("tiktok", [])
        if tk_data:
            tk_rows = _build_tiktok_rows(tk_data)
            if len(tk_rows) > 1:
                pd.DataFrame(tk_rows[1:], columns=tk_rows[0]).to_excel(writer, sheet_name="TikTok", index=False)

    # 打印生成摘要
    print(f"\n{'='*60}")
    print(f"[OK] 本地文案已导出至: {OUTPUT_PATH}")
    if feishu_ok:
        print(f"[OK] 飞书表格已同步: https://bytedance.feishu.cn/sheets/{FEISHU_SPREADSHEET_TOKEN}")
    print(f"{'='*60}")

    ig_count = len(final.get("ig", []))
    sem_h_count = sum(len(item.get("copies", {}).get("headlines", [])) for item in final.get("google_sem", []))
    tk_count = len(final.get("tiktok", []))
    print(f"  Instagram: {ig_count} 个产品 (primary_text + 5 headlines + 5 descriptions)")
    print(f"  Google-SEM: {sem_h_count} 条 headline ({len(final.get('google_sem', []))} 个产品)")
    print(f"  TikTok: {tk_count} 个产品 (ad_caption + cta)")

    return {"final_copies": final}


# ── 构建 LangGraph 工作流 ─────────────────────────────────────────────

def build_graph() -> StateGraph:
    """构建广告文案生成 LangGraph 工作流。"""
    graph = StateGraph(AgentState)

    graph.add_node("load_data", load_data)
    graph.add_node("generate_ig", generate_ig_copies)
    graph.add_node("generate_google_sem", generate_google_sem_copies)
    graph.add_node("generate_tiktok", generate_tiktok_copies)
    graph.add_node("review", review_copies)
    graph.add_node("fix", fix_copies)
    graph.add_node("export", export_to_excel)

    graph.set_entry_point("load_data")

    # load → 三个生成节点并行
    graph.add_edge("load_data", "generate_ig")
    graph.add_edge("load_data", "generate_google_sem")
    graph.add_edge("load_data", "generate_tiktok")

    # 三个生成节点都完成后 → review
    graph.add_edge("generate_ig", "review")
    graph.add_edge("generate_google_sem", "review")
    graph.add_edge("generate_tiktok", "review")

    # review → 条件分支
    graph.add_conditional_edges("review", should_fix, {
        "fix": "fix",
        "done": "export",
    })
    graph.add_edge("fix", "export")
    graph.add_edge("export", END)

    return graph.compile()


# ── 主入口 ────────────────────────────────────────────────────────────

def run(ref_path: str = None, req_path: str = None):
    """运行广告文案生成 Agent。"""
    app = build_graph()

    initial_state = {
        "ref_path": ref_path or DEFAULT_REF_PATH,
        "req_path": req_path or DEFAULT_REQ_PATH,
        "generated_copies": {},
        "review_feedback": {},
        "final_copies": {},
    }

    print("[START] 启动广告文案生成 Agent...")
    print(f"   参考文案: {initial_state['ref_path']}")
    print(f"   需求文件: {initial_state['req_path']}")
    print()

    for step in app.stream(initial_state):
        node_name = list(step.keys())[0]
        print(f"  [OK] 完成节点: {node_name}")

    print("\n[DONE] 全部完成！")


if __name__ == "__main__":
    run()
