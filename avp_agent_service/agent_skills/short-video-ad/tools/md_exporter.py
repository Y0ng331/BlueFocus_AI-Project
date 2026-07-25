#!/usr/bin/env python3
"""
md_exporter.py — JSON → MD 转换模块

从各步骤产出的 JSON 文件生成对应的人类可读 MD 文档。
所有函数均为幂等操作：读取 JSON → 全量覆盖写入 MD。
"""

import json
import os
import sys
from datetime import datetime


def _esc(text):
    """Escape pipe characters in markdown table cells."""
    if text is None:
        return "—"
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def _link(label, url):
    """Create a markdown link, or — if URL is empty."""
    if not url:
        return "（无）"
    return f"[{label}]({url})"


def _get_project_dir(json_path):
    """Derive project directory from JSON file path."""
    return os.path.dirname(os.path.abspath(json_path))


def _safe_get(d, dotpath, default=""):
    """Get a nested value from dict using dot notation. e.g. 'style.narrative.description'"""
    keys = dotpath.split(".")
    val = d
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k, default)
        else:
            return default
    return val if val is not None else default


def _join_list(val, sep=" / "):
    """Join a list into string, or return as-is if already string."""
    if isinstance(val, list):
        return sep.join(str(v) for v in val)
    return str(val) if val else ""


# ─────────────────────────────────────────────
# 1. 创意策略.md
# ─────────────────────────────────────────────

def export_strategy_md(blueprint_json_path):
    """从蓝图 JSON 生成 创意策略.md"""
    with open(blueprint_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bp = data.get("blueprint", data)
    product_name = _safe_get(bp, "product.name", "未知产品")

    lines = []
    lines.append(f"# {product_name} — 创作蓝图（策略）")
    lines.append("")

    # ── 表 1: 产品与设定 ──
    lines.append("## 产品与设定")
    lines.append("")
    lines.append("| 字段 | 内容 |")
    lines.append("|------|------|")

    field_map = [
        ("product.name", "product.name"),
        ("product.description", "product.description"),
        ("product.selling_points", "product.selling_points"),
        ("video_params.duration", "video_params.duration"),
        ("video_params.aspect_ratio", "video_params.aspect_ratio"),
        ("video_params.region", "video_params.region"),
        ("video_params.language", "video_params.language"),
        ("purpose.type", "purpose.type"),
        ("video_type.types", "video_type.types"),
        ("video_type.reason", "video_type.reason"),
        ("target_audience.description", "target_audience.description"),
        ("target_audience.source", "target_audience.source"),
        ("brand_tone.description", "brand_tone.description"),
        ("brand_tone.source", "brand_tone.source"),
        ("style.narrative.description", "style.narrative.description"),
        ("style.visual.description", "style.visual.description"),
        ("style.editing.description", "style.editing.description"),
        ("style.source", "style.source"),
    ]
    for label, path in field_map:
        val = _safe_get(bp, path)
        lines.append(f"| {label} | {_esc(_join_list(val))} |")

    lines.append("")
    lines.append("---")
    lines.append("")

    # ── 表 2: 故事线 ──
    lines.append("## 故事线 (storyline)")
    lines.append("")
    storyline = bp.get("storyline", {})
    lines.append(f"**summary**: {_esc(storyline.get('summary', ''))}")
    lines.append(f"**source**: {_esc(storyline.get('source', ''))}")
    lines.append("")
    lines.append("| # | topic | content | script |")
    lines.append("|---|-------|---------|--------|")
    for i, seg in enumerate(storyline.get("segments", []), 1):
        lines.append(
            f"| {i} | {_esc(seg.get('topic', ''))} | {_esc(seg.get('content', ''))} | {_esc(seg.get('script', ''))} |"
        )

    lines.append("")
    lines.append("---")
    lines.append("")

    # ── 表 3: 台词 ──
    lines.append("## 台词 (script)")
    lines.append("")
    script = bp.get("script", {})
    lines.append(f"**locked**: {script.get('locked', False)}")
    lines.append(f"**source**: {_esc(script.get('source', ''))}")
    lines.append("")
    lines.append("| # | lines |")
    lines.append("|---|-------|")
    raw_lines = script.get("lines", "")
    if isinstance(raw_lines, str):
        script_lines = [l for l in raw_lines.split("\n") if l.strip()]
    elif isinstance(raw_lines, list):
        script_lines = raw_lines
    else:
        script_lines = []
    for i, line in enumerate(script_lines, 1):
        lines.append(f"| {i} | {_esc(line)} |")

    lines.append("")

    # Write
    md_path = os.path.join(_get_project_dir(blueprint_json_path), "创意策略.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[Info] 创意策略.md 已生成: {md_path}", file=sys.stderr)
    return md_path


# ─────────────────────────────────────────────
# 2. 资产.md
# ─────────────────────────────────────────────

_CATEGORY_LABELS = {
    "characters": "角色 (characters)",
    "scenes": "场景 (scenes)",
    "voices": "音色 (voices)",
    "props": "道具 (props)",
    "brand_assets": "品牌素材 (brand_assets)",
    "screenshots": "截图 (screenshots)",
    "stickers": "贴纸 (stickers)",
    "product_images": "产品图 (product_images)",
}

_CATEGORY_ORDER = [
    "characters", "scenes", "voices", "props",
    "brand_assets", "screenshots", "stickers", "product_images",
]


def _asset_name(item, category):
    """Get the display name for an asset item."""
    if category == "voices":
        return item.get("character") or item.get("name") or "—"
    return item.get("name") or "—"


def _render_image_category(items, category):
    """Render a table for image-based asset categories (characters, scenes, props, etc.)."""
    lines = []
    lines.append("| 名称 | 变体来源 | 变体标签 | 描述 | image_prompt | 参考图 |")
    lines.append("|------|----------|----------|------|-------------|--------|")
    for item in items:
        ref_img = item.get("original_image_url") or item.get("reference_image") or ""
        lines.append(
            f"| {_esc(_asset_name(item, category))} "
            f"| {_esc(item.get('variant_of') or '—')} "
            f"| {_esc(item.get('variant_label') or '—')} "
            f"| {_esc(item.get('description', ''))} "
            f"| {_esc(item.get('image_prompt', '') or '（无）')} "
            f"| {_link('参考图', ref_img)} |"
        )
    return lines


def _render_voice_category(items):
    """Render a table for voice assets."""
    lines = []
    lines.append("| 名称 | 变体来源 | 变体标签 | 描述 | voice_prompt | 参考音频 |")
    lines.append("|------|----------|----------|------|-------------|----------|")
    for item in items:
        lines.append(
            f"| {_esc(_asset_name(item, 'voices'))} "
            f"| {_esc(item.get('variant_of') or '—')} "
            f"| {_esc(item.get('variant_label') or '—')} "
            f"| {_esc(item.get('description', ''))} "
            f"| {_esc(item.get('voice_prompt', '') or '（无）')} "
            f"| {_link('参考音频', item.get('reference_audio', ''))} |"
        )
    return lines


def _render_product_images(items):
    """Render a table for product images."""
    lines = []
    lines.append("| 名称 | 描述 | image_prompt | 参考图 |")
    lines.append("|------|------|-------------|--------|")
    for item in items:
        ref_img = item.get("original_image_url") or item.get("reference_image") or ""
        lines.append(
            f"| {_esc(item.get('name', '—'))} "
            f"| {_esc(item.get('description', ''))} "
            f"| {_esc(item.get('image_prompt', '') or '（无）')} "
            f"| {_link('参考图', ref_img)} |"
        )
    return lines


def export_assets_md(blueprint_json_path):
    """从蓝图 JSON 生成 资产.md"""
    with open(blueprint_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    bp = data.get("blueprint", data)
    product_name = _safe_get(bp, "product.name", "未知产品")
    assets = bp.get("assets", {})

    lines = []
    lines.append(f"# {product_name} — 创作蓝图（资产）")
    lines.append("")

    for cat in _CATEGORY_ORDER:
        label = _CATEGORY_LABELS.get(cat, cat)
        items = assets.get(cat, [])

        lines.append(f"## {label}")
        lines.append("")

        if not items:
            lines.append("（无）")
        elif cat == "voices":
            lines.extend(_render_voice_category(items))
        elif cat == "product_images":
            lines.extend(_render_product_images(items))
        else:
            lines.extend(_render_image_category(items, cat))

        lines.append("")
        lines.append("---")
        lines.append("")

    md_path = os.path.join(_get_project_dir(blueprint_json_path), "资产.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[Info] 资产.md 已生成: {md_path}", file=sys.stderr)
    return md_path


# ─────────────────────────────────────────────
# 3. 分镜脚本.md
# ─────────────────────────────────────────────

def export_storyboard_md(storyboard_json_path):
    """从分镜 JSON 生成 分镜脚本.md"""
    with open(storyboard_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    vo = data.get("video_overview", {})
    scenes = data.get("scenes", [])
    product_name = vo.get("product_name", "未知产品")
    style = vo.get("full_video_style", {})

    lines = []
    lines.append(f"# {product_name} — 分镜脚本")
    lines.append("")

    # ── 概览表 ──
    lines.append("## 概览")
    lines.append("")
    lines.append("| 字段 | 内容 |")
    lines.append("|------|------|")

    overview_fields = [
        ("产品", vo.get("product_name", "")),
        ("品类", vo.get("product_description", "")),
        ("品牌调性", vo.get("tone", "")),
        ("目标人群", vo.get("target_audience", "")),
        ("总时长", f"{vo.get('total_duration_seconds', '')}s"),
        ("画面比例", vo.get("aspect_ratio", "")),
        ("投放地区", vo.get("region", "")),
        ("语种", vo.get("language", "")),
        ("视频类型", _join_list(vo.get("full_video_type", ""))),
        ("故事线摘要", vo.get("full_video_storyline_summary", "")),
        ("叙事风格", style.get("narrative", "")),
        ("画面风格", style.get("visual", "")),
        ("剪辑风格", style.get("editing", "")),
    ]
    for label, val in overview_fields:
        lines.append(f"| {label} | {_esc(val)} |")

    lines.append("")
    lines.append("---")
    lines.append("")

    # ── 分场 ──
    for scene in scenes:
        sn = scene.get("scene_number", "?")
        topic = scene.get("scene_topic", "")
        lines.append(f"## Scene {sn} — {topic}")
        lines.append("")

        # 场景元数据
        location = scene.get("location", "")
        if isinstance(location, dict):
            location = location.get("name", "") or location.get("description", "")
        tod = scene.get("time_of_day", "")
        if isinstance(tod, dict):
            tod = str(tod)
        lighting = scene.get("lighting", "")
        if isinstance(lighting, dict):
            lighting = str(lighting)
        scene_loc = " / ".join(filter(None, [str(location), str(tod), str(lighting)]))

        chars = scene.get("characters", [])
        if isinstance(chars, list):
            char_str = "；".join(
                f"{c.get('name', '')} — {c.get('action_in_scene', '') or c.get('action', '')}" if isinstance(c, dict) else str(c)
                for c in chars
            )
        else:
            char_str = str(chars)

        props = scene.get("props", [])
        if isinstance(props, list):
            prop_str = "、".join(str(p) for p in props) if props else "—"
        else:
            prop_str = str(props) if props else "—"

        mood = scene.get("mood", "")
        if isinstance(mood, list):
            mood = ", ".join(mood)

        lines.append(f"场景：{scene_loc}")
        lines.append(f"角色：{char_str}")
        lines.append(f"道具：{prop_str}")
        lines.append(f"氛围：{mood}")
        lines.append(f"目的：{scene.get('scene_purpose', '')}")
        lines.append(f"场景内容：{scene.get('scene_content', '')}")
        lines.append("")

        # Shot 表格
        shots = scene.get("shots", [])
        lines.append("| Shot | 时长 | 镜头 | 动作 | 台词 | 音效 | 视觉特效 | 焦点 | 转场 |")
        lines.append("|------|------|------|------|------|------|----------|------|------|")
        for shot in shots:
            audio = shot.get("audio", {})
            if isinstance(audio, dict):
                dialogue = audio.get("dialogue", "")
                sfx = audio.get("sfx", "")
            else:
                dialogue = str(audio)
                sfx = ""

            ve = shot.get("visual_elements", {})
            if isinstance(ve, dict):
                ve_parts = [f"{k}: {v}" for k, v in ve.items() if v]
                ve_str = "; ".join(ve_parts) if ve_parts else "—"
            elif isinstance(ve, list):
                ve_str = "; ".join(str(v) for v in ve) if ve else "—"
            else:
                ve_str = str(ve) if ve else "—"

            dur = shot.get("duration_seconds", "")
            transition = shot.get("transition_to_next", "")
            # Last shot of last scene
            if not transition and scene == scenes[-1] and shot == shots[-1]:
                transition = "（结束）"

            lines.append(
                f"| {shot.get('shot_number', '')} "
                f"| {dur}s "
                f"| {_esc(shot.get('cinematic_direction', ''))} "
                f"| {_esc(shot.get('action', ''))} "
                f"| {_esc(dialogue)} "
                f"| {_esc(sfx)} "
                f"| {_esc(ve_str)} "
                f"| {_esc(shot.get('focus_point', ''))} "
                f"| {_esc(transition)} |"
            )

        lines.append("")
        lines.append("---")
        lines.append("")

    md_path = os.path.join(_get_project_dir(storyboard_json_path), "分镜脚本.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[Info] 分镜脚本.md 已生成: {md_path}", file=sys.stderr)
    return md_path


# ─────────────────────────────────────────────
# 4. 视频结果.md
# ─────────────────────────────────────────────

def _calc_elapsed(started, finished):
    """Calculate elapsed seconds from datetime strings."""
    if not started or not finished:
        return "—"
    try:
        fmt = "%Y-%m-%d %H:%M:%S"
        s = datetime.strptime(started, fmt)
        e = datetime.strptime(finished, fmt)
        secs = (e - s).total_seconds()
        if secs < 60:
            return f"{secs:.0f}s"
        return f"{secs/60:.1f}min"
    except Exception:
        return "—"


def export_video_result_md(video_state_json_path):
    """从视频结果 JSON 生成 视频结果.md"""
    with open(video_state_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    product_name = data.get("product_name", "未知产品")
    status = data.get("status", "unknown")
    total = data.get("total_tasks", 0)
    completed = data.get("completed_tasks", 0)
    scenes = data.get("scenes", {})

    lines = []
    lines.append(f"# {product_name} — 视频结果")
    lines.append("")
    lines.append(f"**状态**: {status} ({completed}/{total} 完成)")
    lines.append("")

    lines.append("| Scene | 主题 | 时长 | 状态 | 视频链接 | 参考资产 | Prompt | 耗时 |")
    lines.append("|-------|------|------|------|----------|----------|--------|------|")

    # scenes is a dict keyed by "scene_1", "scene_2", etc.
    sorted_keys = sorted(scenes.keys(), key=lambda k: int(k.split("_")[-1]) if k.split("_")[-1].isdigit() else 0)

    for key in sorted_keys:
        scene = scenes[key]
        sn = scene.get("scene_number", "")
        topic = scene.get("scene_topic", "")
        vt = scene.get("video_task", {})
        pt = scene.get("prompt_task", {})
        ref_assets = scene.get("reference_assets", [])

        duration = vt.get("duration", "")
        v_status = vt.get("status", "pending")
        video_url = vt.get("video_url", "")
        elapsed = _calc_elapsed(vt.get("started_at"), vt.get("finished_at"))

        # Reference assets summary
        if isinstance(ref_assets, list) and ref_assets:
            asset_names = [a.get("name", "") for a in ref_assets if isinstance(a, dict)]
            asset_str = ", ".join(n for n in asset_names if n)
        else:
            asset_str = "—"

        # Prompt truncation
        prompt = pt.get("prompt", "")
        if len(prompt) > 80:
            prompt = prompt[:80] + "..."

        video_link = _link("视频", video_url) if video_url else "—"

        lines.append(
            f"| {sn} "
            f"| {_esc(topic)} "
            f"| {duration}s "
            f"| {v_status} "
            f"| {video_link} "
            f"| {_esc(asset_str)} "
            f"| {_esc(prompt)} "
            f"| {elapsed} |"
        )

    lines.append("")

    md_path = os.path.join(_get_project_dir(video_state_json_path), "视频结果.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[Info] 视频结果.md 已生成: {md_path}", file=sys.stderr)
    return md_path


# ─────────────────────────────────────────────
# CLI: 可直接运行测试
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="JSON → MD exporter")
    parser.add_argument("--strategy", help="Blueprint JSON path → 创意策略.md")
    parser.add_argument("--assets", help="Blueprint JSON path → 资产.md")
    parser.add_argument("--storyboard", help="Storyboard JSON path → 分镜脚本.md")
    parser.add_argument("--video", help="Video state JSON path → 视频结果.md")
    args = parser.parse_args()

    if args.strategy:
        export_strategy_md(args.strategy)
    if args.assets:
        export_assets_md(args.assets)
    if args.storyboard:
        export_storyboard_md(args.storyboard)
    if args.video:
        export_video_result_md(args.video)

    if not any([args.strategy, args.assets, args.storyboard, args.video]):
        parser.print_help()
