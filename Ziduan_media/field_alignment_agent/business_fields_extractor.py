"""
业务字段提取模块
从本地 .docx / .xlsx / .csv 文件中提取业务必须使用的字段列表。
"""

import json
import re
from pathlib import Path
from typing import Optional

from anthropic import Anthropic


def extract_fields_from_docx(file_path: str) -> str:
    """
    从 .docx 文件中提取所有文本和表格内容，
    返回纯文本供 Claude 分析。
    """
    from docx import Document

    doc = Document(file_path)
    parts = []

    # 段落
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text.strip())

    # 表格
    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            rows.append(" | ".join(cells))
        parts.append("\n".join(rows))

    return "\n\n".join(parts)


def extract_fields_from_xlsx(file_path: str) -> str:
    """
    从 .xlsx 文件中提取所有 sheet 内容，返回纯文本。
    """
    try:
        import openpyxl
    except ImportError:
        raise ImportError("需要安装 openpyxl: pip install openpyxl")

    wb = openpyxl.load_workbook(file_path, read_only=False, data_only=True)
    parts = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        parts.append(f"=== Sheet: {sheet_name} ===")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            if any(cells):
                parts.append(" | ".join(cells))

    wb.close()
    return "\n".join(parts)


def extract_fields_from_csv(file_path: str) -> str:
    """从 .csv 文件中提取内容"""
    return Path(file_path).read_text(encoding="utf-8")


def extract_raw_content(file_path: str) -> str:
    """根据文件类型提取原始文本内容"""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".docx":
        return extract_fields_from_docx(file_path)
    elif suffix in (".xlsx", ".xls"):
        return extract_fields_from_xlsx(file_path)
    elif suffix == ".csv":
        return extract_fields_from_csv(file_path)
    elif suffix == ".txt":
        return path.read_text(encoding="utf-8")
    else:
        raise ValueError(f"不支持的文件格式: {suffix}，支持 .docx / .xlsx / .csv / .txt")


EXTRACT_PROMPT = """你是广告投放领域专家。请从以下业务文档内容中，提取出各层级的业务必须使用的字段列表。

## 文档内容
```
{content}
```

## 要求
1. 识别文档中涉及的广告平台（TikTok / Google Ads / Meta 等）
2. 按层级（Campaign / Ad Group / Ad）分组
3. 提取每个层级中业务必须使用的 API 字段名（英文字段名）
4. 如果文档中只有中文名没有英文字段名，尽量推断对应的 API 字段名

## 输出格式（JSON）
{{
  "platform": "tiktok",
  "levels": {{
    "campaign": ["advertiser_id", "objective_type", ...],
    "adgroup": ["campaign_id", "adgroup_name", ...],
    "ad": ["adgroup_id", "ad_name", ...]
  }}
}}

只输出 JSON，不要其他内容。"""


def extract_business_fields_with_ai(
    file_path: str,
    api_key: str,
    model: str = "claude-opus-4-6-v1",
    base_url: str = "https://bmc-llm-relay.bluemediagroup.cn",
) -> dict:
    """
    使用 Claude 从业务文档中智能提取字段列表。

    Args:
        file_path: 业务文档路径 (.docx / .xlsx / .csv)
        api_key: Anthropic API Key
        model: 使用的模型

    Returns:
        {"platform": "tiktok", "levels": {"campaign": [...], "adgroup": [...], "ad": [...]}}
    """
    # 提取文档内容
    raw_content = extract_raw_content(file_path)

    # 限制长度
    if len(raw_content) > 15000:
        raw_content = raw_content[:15000] + "\n...(截断)"

    # 调用 Claude
    client = Anthropic(api_key=api_key, base_url=base_url)
    response = client.messages.create(
        model=model,
        max_tokens=4096,
        messages=[{
            "role": "user",
            "content": EXTRACT_PROMPT.format(content=raw_content),
        }],
    )

    text = response.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1]
    if text.endswith("```"):
        text = text.rsplit("```", 1)[0]

    return json.loads(text.strip())


def extract_business_fields_simple(file_path: str) -> list[str]:
    """
    简单模式：不用 AI，直接通过正则从文档中提取看起来像 API 字段名的内容。
    适用于文档中已包含明确的英文字段名的情况。
    """
    raw_content = extract_raw_content(file_path)

    # 匹配 snake_case 字段名模式
    pattern = r'\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b'
    matches = re.findall(pattern, raw_content)

    # 去重保持顺序
    seen = set()
    fields = []
    for m in matches:
        if m not in seen and len(m) > 3:
            seen.add(m)
            fields.append(m)

    return fields


if __name__ == "__main__":
    """测试用：直接运行可提取指定文件中的字段"""
    import sys

    if len(sys.argv) < 2:
        print("用法: python business_fields_extractor.py <文件路径> [--ai]")
        print("  不带 --ai: 简单正则提取")
        print("  带 --ai: 使用 Claude 智能提取（需要 ANTHROPIC_API_KEY）")
        sys.exit(1)

    file_path = sys.argv[1]
    use_ai = "--ai" in sys.argv

    if use_ai:
        import os
        api_key = os.environ.get("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
        if not api_key:
            print("错误: 需要设置 BMC_API_KEY 环境变量")
            sys.exit(1)
        result = extract_business_fields_with_ai(file_path, api_key)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        fields = extract_business_fields_simple(file_path)
        print(f"提取到 {len(fields)} 个字段:")
        for f in fields:
            print(f"  - {f}")
