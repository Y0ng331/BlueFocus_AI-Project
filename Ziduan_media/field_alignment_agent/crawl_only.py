"""
独立爬取工具：抓取 API 文档链接，提取字段信息，输出为 .md 和 .docx。

使用方式：
  python crawl_only.py "https://business-api.tiktok.com/portal/docs/create-an-ad-group-reference/v1.3"
  python crawl_only.py "URL1" "URL2" "URL3" -o output_name
"""

import sys
import asyncio
import argparse
from pathlib import Path
from datetime import datetime

from docx import Document
from docx.shared import Pt


async def crawl_url(url: str) -> str:
    """使用 Playwright 抓取 URL，支持 SPA iframe 内容提取。"""
    from playwright.async_api import async_playwright
    import os

    proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    use_proxy = bool(proxy_url) and "--no-proxy" not in sys.argv

    async with async_playwright() as p:
        # 第一次尝试：不指定代理（使用系统代理）
        launch_args = {
            "headless": False,
            "args": ['--disable-blink-features=AutomationControlled']
        }

        for attempt, proxy_config in enumerate([None, "http://127.0.0.1:7890"]):
            try:
                if proxy_config:
                    launch_args["proxy"] = {"server": proxy_config}
                    print(f"  → 重试（使用代理 {proxy_config}）...")

                browser = await p.chromium.launch(**launch_args)
                ctx = await browser.new_context(
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                )
                page = await ctx.new_page()
                await page.add_init_script('Object.defineProperty(navigator, "webdriver", {get: () => undefined})')

                print(f"  → 正在加载: {url}")
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                break  # 成功则跳出重试
            except Exception as e:
                await browser.close()
                if attempt == 0:
                    print(f"  → 直连失败，尝试代理...")
                    continue
                else:
                    raise e

        print(f"  → 等待页面渲染 (20s)...")
        await page.wait_for_timeout(20000)

        # 从所有 frame 中找最长的文本内容
        best_text = ""
        for frame in page.frames:
            try:
                text = await frame.evaluate('document.body.innerText')
                if len(text) > len(best_text):
                    best_text = text
            except Exception:
                continue

        # fallback: 主页面
        if len(best_text) < 500:
            try:
                best_text = await page.evaluate('document.body.innerText')
            except Exception:
                pass

        await browser.close()
        return best_text


def save_as_md(content: str, url: str, output_path: str):
    """保存为 Markdown 文件"""
    md_content = f"# API 文档抓取结果\n\n"
    md_content += f"**来源**: {url}\n\n"
    md_content += f"**抓取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    md_content += f"---\n\n"
    md_content += content

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    print(f"  ✓ MD 已保存: {output_path}")


def save_as_docx(content: str, url: str, output_path: str):
    """保存为 Word 文档"""
    doc = Document()
    doc.add_heading("API 文档抓取结果", level=1)
    doc.add_paragraph(f"来源: {url}")
    doc.add_paragraph(f"抓取时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    doc.add_paragraph("")

    # 按行写入，保持格式
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        # 检测标题行（全大写或特定模式）
        if line.startswith("Parameters") or line.startswith("Request") or line.startswith("Response"):
            doc.add_heading(line, level=2)
        elif line.startswith("Field\tData Type"):
            doc.add_heading("字段列表", level=3)
            # 创建表头
            table = doc.add_table(rows=1, cols=3)
            table.style = "Table Grid"
            hdr = table.rows[0].cells
            hdr[0].text = "Field"
            hdr[1].text = "Data Type"
            hdr[2].text = "Description"
        elif "\t" in line and "table" in dir():
            # 表格数据行
            parts = line.split("\t")
            row = table.add_row()
            for i, part in enumerate(parts[:3]):
                row.cells[i].text = part.strip()
        else:
            para = doc.add_paragraph(line)
            for run in para.runs:
                run.font.size = Pt(10)

    doc.save(output_path)
    print(f"  ✓ DOCX 已保存: {output_path}")


async def main():
    parser = argparse.ArgumentParser(description="爬取 API 文档链接并输出为 md/docx")
    parser.add_argument("urls", nargs="+", help="要爬取的 URL（可以多个）")
    parser.add_argument("-o", "--output", default=None, help="输出文件名（不含后缀）")
    parser.add_argument("--no-proxy", action="store_true", help="不使用代理")
    args = parser.parse_args()

    if args.no_proxy:
        import os
        os.environ["HTTPS_PROXY"] = ""

    output_dir = Path(__file__).parent / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    all_content = []

    print(f"\n{'='*60}")
    print(f"爬取 {len(args.urls)} 个链接")
    print(f"{'='*60}")

    for url in args.urls:
        try:
            content = await crawl_url(url)
            if len(content) > 200:
                print(f"  ✓ 抓取成功: {len(content)} 字符")
                all_content.append(f"## 来源: {url}\n\n{content}")
            else:
                print(f"  ✗ 内容过短 ({len(content)} 字符)，跳过")
        except Exception as e:
            print(f"  ✗ 抓取失败: {e}")

    if not all_content:
        print("\n✗ 没有成功抓取到内容")
        sys.exit(1)

    # 合并内容
    merged = "\n\n---\n\n".join(all_content)

    # 生成输出文件名
    if args.output:
        base_name = args.output
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"api_crawl_{timestamp}"

    md_path = str(output_dir / f"{base_name}.md")
    docx_path = str(output_dir / f"{base_name}.docx")

    # 防重名
    counter = 2
    while Path(md_path).exists():
        md_path = str(output_dir / f"{base_name}_v{counter}.md")
        docx_path = str(output_dir / f"{base_name}_v{counter}.docx")
        counter += 1

    print(f"\n{'='*60}")
    print("保存文档...")
    save_as_md(merged, " | ".join(args.urls), md_path)
    save_as_docx(merged, " | ".join(args.urls), docx_path)
    print(f"\n✓ 完成！")


if __name__ == "__main__":
    asyncio.run(main())