# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - Markdown + docx 渲染输出（对齐PDF模板格式）"""

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from config import BRANDS, BENCHMARK_BRAND, CORE_DIRECTIONS
from thumbnail_fetcher import lookup_thumbnail


# ============================================================
# Markdown 渲染
# ============================================================

def render_markdown(data: dict, start_date: str, end_date: str) -> str:
    lines = []
    thumbnail_index = data.get("_thumbnail_index", {})

    # 标题
    lines.append(f"# Keeta中东-竞品素材分析周报（{start_date}~{end_date}）\n")
    lines.append(f"> *By BlueVision 素材策略组*")
    lines.append(f"> *时间周期：{start_date} ~ {end_date}*")
    lines.append(f"> *竞品 list：99food、iFood、Rappi、keeta中东*\n")

    lines.append(_render_ch1_md(data["chapter1"]))
    lines.append(_render_ch2_md(data["chapter2"]))
    lines.append(_render_ch3_md(data["chapter3"], thumbnail_index))
    lines.append(_render_ch4_md(data["chapter4"], thumbnail_index))
    lines.append(_render_ch5_md(data["chapter5"], thumbnail_index))

    return "\n".join(lines)


def _render_ch1_md(ch1: dict) -> str:
    lines = ["## 一、重点信息简报\n"]

    # 使用LLM生成的洞察文本
    llm_text = ch1.get("llm_briefing", "")
    if llm_text:
        lines.append(llm_text)
    else:
        # 兜底：纯数据版本
        lines.append("### 数据趋势洞察\n")
        for brand, info in ch1["brands"].items():
            top_dir = "、".join([f"{d}({c})" for d, c in info["top_directions"][:3]])
            lines.append(
                f"- **{brand}**：本周在投素材 **{info['total']}**条；"
                f"本周新上素材 **{info['new']}**条，新素材占比{info['new_pct']}。"
                f"核心方向分布：{top_dir}"
            )
    lines.append("")
    return "\n".join(lines)


def _render_ch2_md(ch2: dict) -> str:
    lines = ["## 二、在投素材素材量与数据表现\n"]

    benchmark_info = ch2["brands"].get(BENCHMARK_BRAND, {})
    b_stats = benchmark_info.get("stats", [])
    if b_stats:
        lines.append(f"> 🟡 Keeta中东在投素材总量{b_stats[0]['总量']}，本周上新{b_stats[0]['新上']}")
        lines.append(f">")
        lines.append(f"> ps:")
        lines.append(f"> - 与Keeta中东的数据对比中，+xx%指Keeta中东比竞品高xx%，-xx%指Keeta中东比竞品低xx%")
        lines.append(f"> - 素材数据量皆为去重后的素材数据\n")

    lines.append("| 品牌名 | 媒体渠道 | 素材量 | 与Keeta中东的数据对比 | 投放天数平均数 |")
    lines.append("|--------|---------|--------|-----------------|--------------|")

    for brand in BRANDS:
        brand_data = ch2["brands"].get(brand, {})
        stats = brand_data.get("stats", [])
        total_cmp = brand_data.get("total_cmp", "-")
        new_cmp = brand_data.get("new_cmp", "-")

        for s in stats:
            if s["is_total"]:
                material_str = f"总量：{s['总量']}<br>本周新上：{s['新上']}"
                if brand != BENCHMARK_BRAND:
                    cmp_str = f"在投素材总量对比：{total_cmp}<br>本周新上对比: {new_cmp}"
                else:
                    cmp_str = "-"
                lines.append(f"| **{brand}** | {s['渠道']} | {material_str} | {cmp_str} | / |")
            else:
                material_str = f"视频：{s['视频']}；图片：{s['图片']}"
                lines.append(f"| {brand} | {s['渠道']} | {material_str} | / | {s['投放天数平均']} |")

    lines.append("")
    return "\n".join(lines)


def _render_ch3_md(ch3: dict, thumbnail_index: dict = None) -> str:
    lines = ["## 三、本周新上素材分析\n"]
    thumbnail_index = thumbnail_index or {}

    # 3.1 营销利益点总结 — 使用LLM文本
    lines.append("### 3.1 营销利益点总结\n")
    llm_benefits = ch3.get("llm_benefits_summary", "")
    if llm_benefits:
        lines.append(llm_benefits)
    else:
        for brand, items in ch3["benefits_by_brand"].items():
            if not items:
                continue
            ben_str = "、".join([f"{k}({v}, {p})" for k, v, p in items])
            lines.append(f"- **{brand}**：{ben_str}")
    lines.append("")

    # 3.2 核心方向共性分析
    lines.append("### 3.2 竞品素材分核心方向的共性分析\n")
    lines.append("> 说明：新上素材 = 投放天数 < 7天的素材。按核心方向拆解。\n")

    # LLM叙事段落
    llm_direction = ch3.get("llm_direction_analysis", "")
    if llm_direction:
        lines.append(llm_direction)
        lines.append("")

    # 数据表格（按品牌分块）
    for brand, brand_data in ch3["direction_analysis"].items():
        lines.append(f"#### {brand}\n")
        lines.append("| 核心方向 | 方向 | 细分种类 | 数量 | impression总和 | demo |")
        lines.append("|---------|------|---------|------|---------------|------|")
        for direction, dims in brand_data.items():
            for dim_name, stats in dims.items():
                for s in stats[:5]:
                    demo_cell = ""
                    if thumbnail_index:
                        token = lookup_thumbnail(thumbnail_index, brand, direction, dim_name, s['标签'])
                        if token:
                            demo_cell = f"[缩略图](file_token:{token})"
                    lines.append(
                        f"| {direction} | {dim_name} | {s['标签']} | "
                        f"{s['数量']} | {s['impression']:,} | {demo_cell} |"
                    )
        lines.append("")

    return "\n".join(lines)


def _render_ch4_md(ch4: dict, thumbnail_index: dict = None) -> str:
    lines = ["## 四、趋势素材观察\n"]
    lines.append("> 说明：本章聚焦投放天数7～30天的素材，观察竞品在各核心方向的投放趋势\n")
    thumbnail_index = thumbnail_index or {}

    lines.append("| 核心方向 | 细分维度 | 细分维度Top标签和洞察 | demo |")
    lines.append("|---------|---------|---------------------|------|")
    for direction, dims in ch4.items():
        for dim_name, dim_data in dims.items():
            # 保留换行用<br>
            insight = dim_data["insight"].replace("\n", "<br>")
            demo_cell = ""
            if thumbnail_index and dim_data.get("top3_labels"):
                # 用 top1 标签查找缩略图（不限品牌，取曝光最高）
                top_label = dim_data["top3_labels"][0]
                # 尝试所有品牌找最佳匹配
                for brand_try in ["ifood", "99food", "rappi"]:
                    token = lookup_thumbnail(thumbnail_index, brand_try, direction, dim_name, top_label)
                    if token:
                        demo_cell = f"[缩略图](file_token:{token})"
                        break
            lines.append(f"| {direction} | {dim_name} | {insight} | {demo_cell} |")
    lines.append("")
    return "\n".join(lines)


def _render_ch5_md(ch5: list, thumbnail_index: dict = None) -> str:
    lines = ["## 五、本周单个 Top 素材创意拆解与借鉴指导\n"]
    lines.append("> 说明：选取本周曝光最高的 Top 新素材，逐条进行创意拆解。\n")
    thumbnail_index = thumbnail_index or {}

    lines.append("| 核心方向 | 优质素材demo | 基础信息 | 文案 | 素材标签 | 素材创意拆解 |")
    lines.append("|---------|-------------|---------|------|---------|-------------|")

    for item in ch5:
        basic_info = (
            f"素材类型：{item['素材类型']}<br>"
            f"impression：{item['impression']:,}<br>"
            f"投放天数：{item['投放天数']}<br>"
            f"投放渠道：{item['投放渠道']}"
        )
        copy_text = str(item.get("中文文案", ""))[:120].replace("\n", " ").replace("|", "/")
        tags_str = "<br>".join([f"{k}：{v}" for k, v in item["tags"].items()])
        creative = item.get("creative_analysis", "【待补充】").replace("\n", "<br>").replace("|", "/")

        # 查找素材缩略图
        demo_cell = f"[{item['品牌']}]"
        if thumbnail_index:
            brand = item.get("品牌", "")
            direction = item.get("核心方向", "")
            # 尝试用多个维度标签匹配缩略图
            for dim_field in ["食物品类", "脚本结构", "场景", "玩法类型", "钩子"]:
                tag_val = item.get("tags", {}).get(dim_field, "NA")
                if tag_val and tag_val != "NA":
                    token = lookup_thumbnail(thumbnail_index, brand, direction, dim_field, tag_val)
                    if token:
                        demo_cell = f"[缩略图](file_token:{token})"
                        break

        lines.append(
            f"| {item['核心方向']} | {demo_cell} | "
            f"{basic_info} | {copy_text} | {tags_str} | {creative} |"
        )
    lines.append("")
    return "\n".join(lines)


# ============================================================
# docx 渲染
# ============================================================

def _add_heading(doc, text, level):
    doc.add_heading(text, level=level)


def _add_paragraph(doc, text, bold=False, font_size=10):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(font_size)
    return p


def _add_callout(doc, text, bold=False):
    """模拟callout样式（灰底段落）。"""
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(18)
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(10)
    return p


def _add_table(doc, headers, rows):
    table = doc.add_table(rows=1, cols=len(headers), style="Table Grid")
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.bold = True
                run.font.size = Pt(9)
    for row_data in rows:
        row = table.add_row()
        for i, val in enumerate(row_data):
            row.cells[i].text = str(val)
            for paragraph in row.cells[i].paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(9)
    return table


def render_docx(data, start_date, end_date, output_path):
    doc = Document()
    style = doc.styles["Normal"]
    font = style.font
    font.name = "微软雅黑"
    font.size = Pt(10)

    thumbnail_index = data.get("_thumbnail_index", {})

    doc.add_heading(f"Keeta中东-竞品素材分析周报（{start_date}~{end_date}）", level=0)
    _add_paragraph(doc, f"By BlueVision 素材策略组")
    _add_paragraph(doc, f"时间周期：{start_date} ~ {end_date}")
    _add_paragraph(doc, f"竞品 list：99food、iFood、Rappi、keeta中东")

    _render_ch1_docx(doc, data["chapter1"])
    _render_ch2_docx(doc, data["chapter2"])
    _render_ch3_docx(doc, data["chapter3"], thumbnail_index)
    _render_ch4_docx(doc, data["chapter4"], thumbnail_index)
    _render_ch5_docx(doc, data["chapter5"], thumbnail_index)

    doc.save(output_path)


def _render_ch1_docx(doc, ch1):
    _add_heading(doc, "一、重点信息简报", level=1)
    llm_text = ch1.get("llm_briefing", "")
    if llm_text:
        for para in llm_text.split("\n"):
            if para.strip():
                _add_paragraph(doc, para.strip())
    else:
        for brand, info in ch1["brands"].items():
            _add_paragraph(doc, f"{brand}：在投素材{info['total']}条，新上{info['new']}条")


def _render_ch2_docx(doc, ch2):
    _add_heading(doc, "二、在投素材素材量与数据表现", level=1)

    benchmark_info = ch2["brands"].get(BENCHMARK_BRAND, {})
    b_stats = benchmark_info.get("stats", [])
    if b_stats:
        _add_paragraph(doc, f"Keeta中东在投素材总量{b_stats[0]['总量']}，本周上新{b_stats[0]['新上']}", bold=True)

    headers = ["品牌名", "媒体渠道", "素材量", "与Keeta中东的数据对比", "投放天数平均数"]
    rows = []
    for brand in BRANDS:
        brand_data = ch2["brands"].get(brand, {})
        stats = brand_data.get("stats", [])
        total_cmp = brand_data.get("total_cmp", "-")
        new_cmp = brand_data.get("new_cmp", "-")
        for s in stats:
            if s["is_total"]:
                material_str = f"总量：{s['总量']}\n本周新上：{s['新上']}"
                cmp_str = f"在投素材总量对比：{total_cmp}\n本周新上对比: {new_cmp}" if brand != BENCHMARK_BRAND else "-"
                rows.append([brand, s["渠道"], material_str, cmp_str, "/"])
            else:
                material_str = f"视频：{s['视频']}；图片：{s['图片']}"
                rows.append([brand, s["渠道"], material_str, "/", str(s["投放天数平均"])])
    _add_table(doc, headers, rows)


def _render_ch3_docx(doc, ch3, thumbnail_index=None):
    thumbnail_index = thumbnail_index or {}
    _add_heading(doc, "三、本周新上素材分析", level=1)

    doc.add_heading("3.1 营销利益点总结", level=2)
    llm_benefits = ch3.get("llm_benefits_summary", "")
    if llm_benefits:
        for para in llm_benefits.split("\n"):
            if para.strip():
                _add_paragraph(doc, para.strip())
    else:
        for brand, items in ch3["benefits_by_brand"].items():
            if items:
                ben_str = "、".join([f"{k}({v}, {p})" for k, v, p in items])
                _add_paragraph(doc, f"• {brand}：{ben_str}")

    doc.add_heading("3.2 竞品素材分核心方向的共性分析", level=2)
    _add_paragraph(doc, "说明：新上素材 = 投放天数 < 7天的素材。按核心方向拆解。")

    llm_direction = ch3.get("llm_direction_analysis", "")
    if llm_direction:
        for para in llm_direction.split("\n"):
            if para.strip():
                _add_paragraph(doc, para.strip())

    for brand, brand_data in ch3["direction_analysis"].items():
        _add_paragraph(doc, brand, bold=True)
        headers = ["核心方向", "方向", "细分种类", "数量", "impression总和", "demo"]
        rows = []
        for direction, dims in brand_data.items():
            for dim_name, stats in dims.items():
                for s in stats[:5]:
                    demo_cell = ""
                    if thumbnail_index:
                        token = lookup_thumbnail(thumbnail_index, brand, direction, dim_name, s['标签'])
                        if token:
                            demo_cell = f"file_token:{token}"
                    rows.append([direction, dim_name, s["标签"], str(s["数量"]), f"{s['impression']:,}", demo_cell])
        _add_table(doc, headers, rows)


def _render_ch4_docx(doc, ch4, thumbnail_index=None):
    thumbnail_index = thumbnail_index or {}
    _add_heading(doc, "四、趋势素材观察", level=1)
    _add_paragraph(doc, "说明：本章聚焦投放天数7～30天的素材，观察竞品在各核心方向的投放趋势")

    headers = ["核心方向", "细分维度", "细分维度Top标签和洞察", "demo"]
    rows = []
    for direction, dims in ch4.items():
        for dim_name, dim_data in dims.items():
            demo_cell = ""
            if thumbnail_index and dim_data.get("top3_labels"):
                top_label = dim_data["top3_labels"][0]
                for brand_try in ["ifood", "99food", "rappi"]:
                    token = lookup_thumbnail(thumbnail_index, brand_try, direction, dim_name, top_label)
                    if token:
                        demo_cell = f"file_token:{token}"
                        break
            rows.append([direction, dim_name, dim_data["insight"], demo_cell])
    _add_table(doc, headers, rows)


def _render_ch5_docx(doc, ch5, thumbnail_index=None):
    thumbnail_index = thumbnail_index or {}
    _add_heading(doc, "五、本周单个 Top 素材创意拆解与借鉴指导", level=1)
    _add_paragraph(doc, "说明：选取本周曝光最高的 Top 新素材，逐条进行创意拆解。")

    headers = ["核心方向", "优质素材demo", "基础信息", "文案", "素材标签", "素材创意拆解"]
    rows = []
    for item in ch5:
        basic_info = (
            f"素材类型：{item['素材类型']}\n"
            f"impression：{item['impression']:,}\n"
            f"投放天数：{item['投放天数']}\n"
            f"投放渠道：{item['投放渠道']}"
        )
        copy_text = str(item.get("中文文案", ""))[:200]
        tags_str = "\n".join([f"{k}：{v}" for k, v in item["tags"].items()])
        creative = item.get("creative_analysis", "【待补充创意拆解】")

        demo_cell = f"[{item['品牌']}]"
        if thumbnail_index:
            brand = item.get("品牌", "")
            direction = item.get("核心方向", "")
            for dim_field in ["食物品类", "脚本结构", "场景", "玩法类型", "钩子"]:
                tag_val = item.get("tags", {}).get(dim_field, "NA")
                if tag_val and tag_val != "NA":
                    token = lookup_thumbnail(thumbnail_index, brand, direction, dim_field, tag_val)
                    if token:
                        demo_cell = f"file_token:{token}"
                        break

        rows.append([item["核心方向"], demo_cell, basic_info, copy_text, tags_str, creative])
    _add_table(doc, headers, rows)
