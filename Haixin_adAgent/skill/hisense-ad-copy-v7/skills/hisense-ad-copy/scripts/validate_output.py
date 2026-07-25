"""
validate_output.py
==================
校验生成的广告文案，严格控制字符限制、格式规范、语言合规性。

支持平台：
- Instagram (IG): primary_text ≤125, headline ≤40, description ≤30
- Google SEM: headline ≤15, description ≤45, display_path ≤15, business_name ≤15
- TikTok: ad_caption 无严格限制，cta 通常 ≤20

用法：
    from scripts.validate_output import validate_copies, build_review_report
    validated = validate_copies(copies, "ig", char_limits)
    issues = build_review_report(copies, "Italian")
"""

import re
import json
from typing import Any


# ── 默认字符限制 ─────────────────────────────────────────────────────

DEFAULT_CHAR_LIMITS = {
    "ig": {
        "primary_text": 125,
        "headline": 40,
        "description": 30,
    },
    "google_sem": {
        "headline": 15,
        "description": 45,
        "display_path": 15,
        "business_name": 15,
    },
    "tiktok": {
        "ad_caption": 150,
        "cta": 20,
    },
    "sem": {
        "headline": 15,
        "description": 45,
        "display_path": 15,
        "business_name": 15,
    },
}


# ── 硬截断函数 ───────────────────────────────────────────────────────

def _truncate_at_word_boundary(text: str, max_chars: int) -> str:
    """在词边界智能截断文本，确保不超过 max_chars。"""
    text = str(text).strip()
    if len(text) <= max_chars:
        return text

    words = text.split()
    truncated = ""
    for w in words:
        # 计算加空格后的长度
        new_len = len(truncated) + len(w) + (1 if truncated else 0)
        if new_len <= max_chars:
            truncated = f"{truncated} {w}" if truncated else w
        else:
            break

    # 如果完全没有截断成功（在极端短 max_chars 情况下），直接截断
    return truncated if truncated else text[:max_chars]


def _strip_exclamation_marks(text: str) -> str:
    """移除感叹号（SEM 规范要求）。"""
    return str(text).replace("!", "").replace("！", "")


def _normalize_to_list(value: Any) -> list:
    """统一转换为列表格式。"""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        return [v.strip() for v in value.split("\n") if v.strip()]
    return []


# ── 单条文案校验 ─────────────────────────────────────────────────────

def _validate_ig_copies(copies: dict, limits: dict) -> dict:
    """校验 Instagram 文案，超限自动截断。"""
    fixed = dict(copies)

    # Primary Text
    pt = fixed.get("primary_text", "")
    max_pt = limits.get("primary_text", 125)
    pt = _truncate_at_word_boundary(pt, max_pt)
    fixed["primary_text"] = pt

    # Headlines
    headlines = _normalize_to_list(fixed.get("headlines", []))
    max_h = limits.get("headline", 40)
    fixed["headlines"] = [_truncate_at_word_boundary(h, max_h) for h in headlines]

    # Descriptions
    descriptions = _normalize_to_list(fixed.get("descriptions", []))
    max_d = limits.get("description", 30)
    fixed["descriptions"] = [_truncate_at_word_boundary(d, max_d) for d in descriptions]

    return fixed


def _validate_sem_copies(copies: dict, limits: dict) -> dict:
    """校验 Google SEM 文案：截断超限 + 去除感叹号。"""
    fixed = dict(copies)

    # Headlines: ≤15 chars, 无感叹号
    headlines = _normalize_to_list(fixed.get("headlines", []))
    max_h = limits.get("headline", 15)
    validated_h = []
    for h in headlines:
        h = _strip_exclamation_marks(h)
        h = _truncate_at_word_boundary(h, max_h)
        if h:
            validated_h.append(h)
    fixed["headlines"] = validated_h

    # Descriptions: ≤45 chars
    descriptions = _normalize_to_list(fixed.get("descriptions", []))
    max_d = limits.get("description", 45)
    fixed["descriptions"] = [
        _truncate_at_word_boundary(d, max_d) for d in descriptions
    ]

    # Display Paths: ≤15 chars
    if "display_paths" in fixed:
        paths = _normalize_to_list(fixed["display_paths"])
        fixed["display_paths"] = [
            str(p).strip()[:limits.get("display_path", 15)] for p in paths
        ]

    # Business Name: ≤15 chars
    if "business_name" in fixed:
        fixed["business_name"] = str(fixed["business_name"]).strip()[
            :limits.get("business_name", 15)
        ]

    return fixed


def _validate_tiktok_copies(copies: dict, limits: dict) -> dict:
    """校验 TikTok 文案（宽松校验）。"""
    fixed = dict(copies)

    # ad_caption: 软限制
    caption = fixed.get("ad_caption", "")
    max_caption = limits.get("ad_caption", 150)
    fixed["ad_caption"] = _truncate_at_word_boundary(caption, max_caption)

    # cta: 软限制
    cta = fixed.get("cta", "")
    max_cta = limits.get("cta", 20)
    fixed["cta"] = cta[:max_cta]

    return fixed


# ── 主校验入口 ────────────────────────────────────────────────────────

def validate_copies(
    copies: dict,
    platform: str,
    limits: dict | None = None,
) -> dict:
    """对生成的文案进行硬校验，自动截断超限内容。
    
    Args:
        copies: LLM 生成的文案字典
        platform: "ig" | "google_sem" | "tiktok" | "sem"
        limits: 自定义字符限制，None 则使用默认值
    
    Returns:
        校验后的文案字典（超限内容已截断）
    """
    if limits is None:
        limits = DEFAULT_CHAR_LIMITS.get(platform, {})

    if platform in ("ig", "fbig", "instagram"):
        return _validate_ig_copies(copies, limits)
    elif platform in ("sem", "google_sem", "google"):
        return _validate_sem_copies(copies, limits)
    elif platform in ("tiktok",):
        return _validate_tiktok_copies(copies, limits)
    else:
        return copies


def validate_batch(
    generated: dict,
    requirements: dict | None = None,
) -> dict:
    """批量校验所有平台生成的文案。
    
    Args:
        generated: {"ig": [...], "google_sem": [...], "tiktok": [...]}
        requirements: 可选，包含平台自定义字符限制
    
    Returns:
        校验后的结果字典，超限项已修复
    """
    validated = {}

    # 从 requirements 中提取自定义限制
    templates = (requirements or {}).get("copy_templates", {})
    sem_format = (requirements or {}).get("sem_format", {})

    for platform, items in generated.items():
        if not isinstance(items, list):
            continue

        # 获取该平台的限制
        if platform == "ig":
            tpl = templates.get("ig", {})
            limits = tpl.get("char_limits", DEFAULT_CHAR_LIMITS["ig"])
        elif platform in ("google_sem", "sem"):
            tpl = templates.get("sem", {})
            limits = {
                "headline": sem_format.get("headline_max_chars", 15),
                "description": sem_format.get("description_max_chars", 45),
                "display_path": sem_format.get("display_path_max_chars", 15),
                "business_name": sem_format.get("business_name_max_chars", 15),
            }
        else:
            limits = DEFAULT_CHAR_LIMITS.get(platform, {})

        validated_items = []
        for item in items:
            copies = item.get("copies", {})
            product = item.get("product", "")
            validated_copies = validate_copies(copies, platform, limits)
            validated_items.append({
                "product": product,
                "copies": validated_copies,
            })
        validated[platform] = validated_items

    return validated


# ── 问题报告生成 ─────────────────────────────────────────────────────

def build_char_issue_report(generated: dict, platform: str) -> list[str]:
    """生成字符超限问题报告（不修改数据，仅报告）。"""
    limits = DEFAULT_CHAR_LIMITS.get(platform, {})
    issues = []

    if platform in ("ig", "fbig", "instagram"):
        for item in generated.get("ig", []):
            product = item.get("product", "")
            copies = item.get("copies", {})

            pt = copies.get("primary_text", "")
            max_pt = limits.get("primary_text", 125)
            if len(pt) > max_pt:
                issues.append(
                    f"IG primary_text for {product}: {len(pt)} chars (>{max_pt})"
                )

            for i, h in enumerate(copies.get("headlines", [])):
                max_h = limits.get("headline", 40)
                if len(h) > max_h:
                    issues.append(
                        f"IG headline #{i+1} for {product}: {len(h)} chars (>{max_h})"
                    )

            for i, d in enumerate(copies.get("descriptions", [])):
                max_d = limits.get("description", 30)
                if len(d) > max_d:
                    issues.append(
                        f"IG description #{i+1} for {product}: {len(d)} chars (>{max_d})"
                    )

    elif platform in ("sem", "google_sem", "google"):
        for item in generated.get("google_sem", []):
            product = item.get("product", "")
            copies = item.get("copies", {})

            for i, h in enumerate(copies.get("headlines", [])):
                max_h = limits.get("headline", 15)
                if len(h) > max_h:
                    issues.append(
                        f"SEM headline #{i+1} for {product}: '{h}' = {len(h)} chars (>{max_h})"
                    )
                if "!" in h:
                    issues.append(
                        f"SEM headline #{i+1} for {product}: '{h}' contains '!' (banned)"
                    )

            for i, d in enumerate(copies.get("descriptions", [])):
                max_d = limits.get("description", 45)
                if len(d) > max_d:
                    issues.append(
                        f"SEM description #{i+1} for {product}: {len(d)} chars (>{max_d})"
                    )

    return issues


def build_review_report(
    generated: dict,
    target_language: str,
) -> str:
    """生成 LLM 审核 prompt 中的违规问题汇总（供人工参考）。
    
    此函数不做 LLM 调用，仅预检查可量化的问题（字符数、感叹号）。
    """
    all_issues = []
    for platform in ["ig", "google_sem", "tiktok"]:
        issues = build_char_issue_report(generated, platform)
        all_issues.extend(issues)

    if not all_issues:
        return "（初步字符校验通过，无硬性违规）"

    lines = [f"发现 {len(all_issues)} 个字符超限问题：" if len(all_issues) > 1
             else "发现 1 个字符超限问题："]
    for issue in all_issues[:10]:  # 最多显示10个
        lines.append(f"  - {issue}")
    if len(all_issues) > 10:
        lines.append(f"  ... 还有 {len(all_issues) - 10} 个问题")

    return "\n".join(lines)


# ── CLI ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python validate_output.py <copies.json> [platform]")
        sys.exit(1)

    with open(sys.argv[1]) as f:
        copies = json.load(f)

    platform = sys.argv[2] if len(sys.argv) > 2 else "ig"
    validated = validate_copies(copies, platform)
    print(json.dumps(validated, indent=2, ensure_ascii=False))
