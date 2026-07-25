"""
match_reference.py
===================
根据目标语言自动匹配历史参考文案，构建 LLM 上下文。

语言 → 市场映射（LANGUAGE_MARKET_MAP）：
    Italian      → IT
    French       → FR
    German       → DE
    Spanish      → ES
    Portuguese   → PT
    Dutch        → NL
    Polish       → PL
    Czech        → CZ
    UK English   → UK
    English      → US
    默认         → UK

用法：
    from scripts.match_reference import build_reference_context
    context = build_reference_context(ref_copies, "Italian")
"""

import json
import re
from pathlib import Path
from typing import Any

try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False


# ── 语言 → 市场代码映射 ──────────────────────────────────────────────

LANGUAGE_MARKET_MAP = {
    "Italian": "IT", "French": "FR", "German": "DE",
    "Spanish": "ES", "Japanese": "JP", "Portuguese": "PT",
    "Dutch": "NL", "Polish": "PL", "Czech": "CZ",
    "UK English": "UK", "English": "US",
}


# ── 参考文案解析 ─────────────────────────────────────────────────────

def parse_reference_excel(filepath: str | Path) -> dict[str, Any]:
    """解析历史文案参考 Excel，按 sheet（市场）提取 GDN Display + SEM 文案。
    
    返回结构：
    {
        "IT": {"market": "Italy", "display": [...], "sem": [...]},
        "FR": {"market": "France", "display": [...], "sem": [...]},
        ...
    }
    
    每个文案项格式：
    {
        "type": "headline" | "description" | "callout",
        "label": "Headline 1" | "Description" | ...,
        "text": "实际文案内容",
        "char_limit": 30,  # 可选
    }
    """
    if not HAS_PANDAS:
        return {}

    xls = pd.ExcelFile(filepath)
    all_copies = {}

    for sheet_name in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name, header=None)
        # 提取市场名称（如 "IT" / "Italy"）
        market_raw = sheet_name.replace("Creative Timeline-", "").split("（")[0]
        market = market_raw.strip()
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

                # 提取 Description（排除 "headline description" 等误匹配）
                if ("Description" in val_str
                        and "line" not in val_str.lower()
                        and j + 1 < df.shape[1]):
                    text = df.iloc[i, j + 1]
                    if pd.notna(text) and str(text).strip() and str(text).strip() != "0":
                        copies["display"].append({
                            "type": "description",
                            "label": val_str,
                            "text": str(text).strip(),
                            "char_limit": 90,
                        })

                # 提取 Callout
                if ("Callout" in val_str
                        and "Extensions" not in val_str
                        and j + 1 < df.shape[1]):
                    text = df.iloc[i, j + 1]
                    if pd.notna(text) and str(text).strip():
                        copies["sem"].append({
                            "type": "callout",
                            "text": str(text).strip(),
                        })

        all_copies[market] = copies

    return all_copies


# ── 构建参考上下文 ───────────────────────────────────────────────────

def build_reference_context(
    ref_copies: dict[str, Any],
    target_language: str = "UK English",
    max_display: int = 30,
    max_sem: int = 10,
) -> str:
    """根据目标语言构建参考文案文本，供 LLM 学习风格。
    
    自动选择逻辑：
    1. 精确匹配目标语言对应的市场代码（IT → Italy）
    2. 回退链：UK → US → 任意第一个市场
    
    Args:
        ref_copies: parse_reference_excel() 返回的结构
        target_language: 目标语言，如 "Italian", "UK English"
        max_display: 最多返回多少条 display 文案
        max_sem: 最多返回多少条 SEM callout 文案
    
    Returns:
        格式化的参考文案字符串，用于注入 LLM prompt
    """
    market_code = LANGUAGE_MARKET_MAP.get(target_language, "UK")
    copies = ref_copies.get(market_code)

    # 回退链
    if not copies:
        copies = ref_copies.get("UK", ref_copies.get("US", {}))
    if not copies:
        copies = next(iter(ref_copies.values()), {})

    lines = []
    if copies:
        lines.append(f"[Reference market: {copies.get('market', market_code)}]")
        lines.append("")

    # Display 文案（Headlines + Descriptions）
    display = copies.get("display", [])
    for item in display[:max_display]:
        char_info = f" | limit:{item['char_limit']}" if "char_limit" in item else ""
        lines.append(
            f"[{item['type'].upper()} | {item['label']}{char_info}] {item['text']}"
        )

    # SEM Callout
    sem = copies.get("sem", [])
    for item in sem[:max_sem]:
        lines.append(f"[CALLOUT] {item['text']}")

    return "\n".join(lines)


def get_reference_by_platform(
    ref_copies: dict[str, Any],
    target_language: str,
    platform: str,
) -> str:
    """针对特定平台构建精简参考上下文。
    
    Args:
        platform: "ig" | "tiktok" | "sem" | "google_sem"
    """
    market_code = LANGUAGE_MARKET_MAP.get(target_language, "UK")
    copies = ref_copies.get(market_code)

    if not copies:
        copies = ref_copies.get("UK", ref_copies.get("US", {}))
    if not copies:
        copies = next(iter(ref_copies.values()), {})

    lines = [f"[Reference market: {copies.get('market', market_code)}]"]

    if platform in ("ig", "tiktok", "google_sem"):
        display = copies.get("display", [])
        for item in display[:20]:
            lines.append(f"[{item['type'].upper()}] {item['text']}")

    if platform in ("sem", "google_sem"):
        sem = copies.get("sem", [])
        for item in sem[:8]:
            lines.append(f"[CALLOUT] {item['text']}")

    return "\n".join(lines)


# ── CLI ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python match_reference.py <reference.xlsx> [language]")
        sys.exit(1)

    ref = parse_reference_excel(sys.argv[1])
    lang = sys.argv[2] if len(sys.argv) > 2 else "UK English"
    print(build_reference_context(ref, lang))
