"""
文档生成模块
将字段对齐分析结果输出为 .docx 格式，
样式对齐 AdsWin X 文档的表格格式。
"""

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def set_cell_shading(cell, color: str):
    """设置单元格背景色"""
    shading_elm = cell._element.get_or_add_tcPr()
    shading = shading_elm.makeelement(
        qn("w:shd"),
        {
            qn("w:val"): "clear",
            qn("w:color"): "auto",
            qn("w:fill"): color,
        },
    )
    shading_elm.append(shading)


def add_field_table(doc: Document, level: str, fields: list[dict], platform: str):
    """
    添加字段表格（主表），对应文档中的:
    字段 | API字段 | 类型 | 必填 | 枚举值 | 说明
    """
    doc.add_heading(f"{platform} {level.title()} 创建字段", level=2)

    headers = ["字段", "API字段", "类型", "必填", "枚举值", "说明"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 表头
    header_row = table.rows[0]
    for i, h in enumerate(headers):
        cell = header_row.cells[i]
        cell.text = h
        set_cell_shading(cell, "4472C4")
        para = cell.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.runs[0]
        run.font.color.rgb = RGBColor(255, 255, 255)
        run.font.bold = True
        run.font.size = Pt(9)

    # 数据行
    for field in fields:
        row = table.add_row()
        values = [
            field.get("field_name_cn", "") or "",
            field.get("api_field", "") or "",
            field.get("type", "") or "",
            _format_required(field.get("required", "") or ""),
            field.get("enum_values", "-") or "-",
            _format_description(field),
        ]
        for i, val in enumerate(values):
            cell = row.cells[i]
            cell.text = str(val) if val is not None else "-"
            para = cell.paragraphs[0]
            for run in para.runs:
                run.font.size = Pt(9)

            # 必填字段高亮
            if i == 3 and val == "✅":
                set_cell_shading(cell, "E2EFDA")

    # 设置列宽
    widths = [Cm(2.5), Cm(3.5), Cm(1.8), Cm(1.8), Cm(4.5), Cm(5.0)]
    for i, width in enumerate(widths):
        for row in table.rows:
            row.cells[i].width = width

    doc.add_paragraph()  # 空行


def add_linkage_table(doc: Document, level: str, linkage_rules: list[dict], platform: str):
    """
    添加联动规则表格，对应文档中的:
    条件 | 规则 (或 规则 | 说明)
    """
    if not linkage_rules:
        return

    doc.add_heading(f"{platform} {level.title()} 字段联动规则", level=3)

    headers = ["条件", "联动效果", "受影响字段"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"

    # 表头
    header_row = table.rows[0]
    for i, h in enumerate(headers):
        cell = header_row.cells[i]
        cell.text = h
        set_cell_shading(cell, "FFC000")
        para = cell.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.runs[0]
        run.font.bold = True
        run.font.size = Pt(9)

    for rule in linkage_rules:
        row = table.add_row()
        row.cells[0].text = rule.get("condition", "")
        row.cells[1].text = rule.get("effect", "")
        affected = rule.get("affected_fields", [])
        row.cells[2].text = ", ".join(affected) if affected else "-"
        for cell in row.cells:
            for para in cell.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(9)

    doc.add_paragraph()


def add_missing_fields_section(doc: Document, missing_fields: list[dict], platform: str, level: str):
    """添加缺失字段警告部分"""
    if not missing_fields:
        return

    doc.add_heading(f"⚠ 缺失字段提醒 ({platform} {level.title()})", level=3)

    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"

    header_row = table.rows[0]
    header_row.cells[0].text = "API字段"
    header_row.cells[1].text = "缺失原因/风险"
    for cell in header_row.cells:
        set_cell_shading(cell, "FF6B6B")
        para = cell.paragraphs[0]
        run = para.runs[0]
        run.font.color.rgb = RGBColor(255, 255, 255)
        run.font.bold = True

    for item in missing_fields:
        row = table.add_row()
        row.cells[0].text = item.get("api_field", "")
        row.cells[1].text = item.get("reason", "")

    doc.add_paragraph()


def generate_docx(
    results: list[dict[str, Any]],
    platform: str,
    output_path: str,
    title: str = None,
):
    """
    生成完整的字段对齐 docx 文档。

    Args:
        results: 各层级的分析结果列表
        platform: 平台名
        output_path: 输出文件路径
        title: 文档标题
    """
    doc = Document()

    # 标题
    doc_title = title or f"{platform} 字段对齐文档"
    doc.add_heading(doc_title, level=0)

    # 概览
    doc.add_heading("1. 文档说明", level=1)
    doc.add_paragraph(
        f"本文档由字段对齐 Agent 自动生成，包含 {platform} 平台各层级创建接口的字段说明、"
        "必填性标注、联动逻辑以及与业务字段的对齐分析。"
    )

    # 各层级
    doc.add_heading("2. 字段对齐详情", level=1)

    for result in results:
        level = result.get("level", "unknown")
        fields = result.get("fields", [])
        linkage_rules = result.get("linkage_rules", [])
        missing_fields = result.get("missing_fields", [])

        add_field_table(doc, level, fields, platform)
        add_linkage_table(doc, level, linkage_rules, platform)
        add_missing_fields_section(doc, missing_fields, platform, level)

    # 保存
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output))
    print(f"✓ 文档已生成: {output}")
    return str(output)


def _format_required(required: str) -> str:
    """格式化必填标记"""
    mapping = {"必填": "✅", "条件必填": "条件必填", "选填": "-"}
    return mapping.get(required, required)


def _format_description(field: dict) -> str:
    """格式化说明字段"""
    desc = field.get("description", "") or ""
    condition = field.get("required_condition", "") or ""
    if condition:
        desc = f"[条件: {condition}] {desc}"
    return desc
