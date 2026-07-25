# -*- coding: utf-8 -*-
"""
Keeta 竞品素材分析周报 - 统一入口

用法：
    python run.py --csv <数据文件路径> --start <开始日期> --end <结束日期>

示例：
    python run.py --csv data.csv --start 2026-04-21 --end 2026-04-27
"""

import argparse
import os
import sys

# 加载 .env 环境变量
try:
    from dotenv import load_dotenv
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    load_dotenv(env_path)
except ImportError:
    pass  # dotenv 未安装时，依赖系统环境变量

# 将 src 目录加入模块搜索路径
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from data_processor import load_csv
from analysis import run_full_analysis
from report_renderer import render_markdown, render_docx


def main():
    parser = argparse.ArgumentParser(description="Keeta 竞品素材分析周报生成器")
    parser.add_argument("--csv", required=True, help="CSV 数据文件路径")
    parser.add_argument("--start", required=True, help="报告起始日期，如 2026-04-21")
    parser.add_argument("--end", required=True, help="报告结束日期，如 2026-04-27")
    parser.add_argument("--output-dir", default=".", help="输出目录（默认当前目录）")
    parser.add_argument("--no-llm", action="store_true", help="不调用 LLM，仅生成纯数据报告")
    parser.add_argument("--base-url", default=None,
                        help="飞书多维表格 URL（用于获取素材缩略图填充 demo 列）。"
                             "格式: https://xxx.feishu.cn/base/XXX?table=tblXXX&view=vewXXX")
    args = parser.parse_args()

    csv_path = args.csv
    start_date = args.start
    end_date = args.end
    output_dir = args.output_dir
    use_llm = not args.no_llm
    base_url = args.base_url

    if not os.path.exists(csv_path):
        print(f"错误：CSV 文件不存在 - {csv_path}")
        sys.exit(1)

    # 检查 API Key
    if use_llm and not os.environ.get("LLM_API_KEY"):
        print("错误：未配置 LLM_API_KEY 环境变量")
        print("请复制 .env.example 为 .env 并填入 API Key，或使用 --no-llm 跳过 LLM 分析")
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)

    # 0. 获取外部缩略图索引（如提供了 Base URL）
    thumbnail_index = {}
    if base_url:
        from thumbnail_fetcher import fetch_and_build_index
        print(f"[0/5] 获取外部素材缩略图索引...")
        thumbnail_index = fetch_and_build_index(base_url)
    elif not base_url:
        # 交互式询问
        user_input = input("请输入飞书多维表格 URL（用于填充 demo 列缩略图，留空跳过）：").strip()
        if user_input:
            from thumbnail_fetcher import fetch_and_build_index
            print(f"[0/5] 获取外部素材缩略图索引...")
            thumbnail_index = fetch_and_build_index(user_input)

    step_offset = 1 if thumbnail_index else 0
    total_steps = 4 + (1 if thumbnail_index else 0)

    # 1. 加载数据
    print(f"[{1+step_offset}/{total_steps+step_offset}] 读取数据: {csv_path}")
    df = load_csv(csv_path)
    print(f"      共 {len(df)} 条素材记录")

    # 2. 运行分析
    print(f"[{2+step_offset}/{total_steps+step_offset}] 运行分析（LLM={'开启' if use_llm else '关闭'}）...")
    analysis_data = run_full_analysis(df, use_llm=use_llm)

    # 2.5 注入缩略图索引到分析数据中
    if thumbnail_index:
        analysis_data["_thumbnail_index"] = thumbnail_index

    # 3. 生成 Markdown
    md_filename = f"报告_{start_date}_{end_date}.md"
    md_path = os.path.join(output_dir, md_filename)
    print(f"[{3+step_offset}/{total_steps+step_offset}] 生成 Markdown: {md_path}")
    md_content = render_markdown(analysis_data, start_date, end_date)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    # 4. 生成 docx
    docx_filename = f"报告_{start_date}_{end_date}.docx"
    docx_path = os.path.join(output_dir, docx_filename)
    print(f"[{4+step_offset}/{total_steps+step_offset}] 生成 Word 文档: {docx_path}")
    render_docx(analysis_data, start_date, end_date, docx_path)

    print(f"\n完成！生成文件：")
    print(f"  - Markdown: {md_path}")
    print(f"  - Word:     {docx_path}")
    if thumbnail_index:
        print(f"  - 缩略图索引: 已填充 {len(thumbnail_index)} 个映射到 demo 列")


if __name__ == "__main__":
    main()
