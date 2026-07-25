"""
字段对齐 Agent - 主入口
用法:
    # 最常用: 提供官方API链接 + 本地业务字段文档
    python main.py -p tiktok -u "https://business-api.tiktok.com/portal/docs..." -b "./业务字段.docx"

    # 每个层级不同的API链接
    python main.py -p tiktok -u campaign=https://...campaign adgroup=https://...adgroup ad=https://...ad -b "./需求.docx"

    # 使用本地API文档（离线模式）
    python main.py -p tiktok --local-doc campaign=./api_docs/tt_campaign.txt -b "./需求.docx"

    # 不指定 -u 则使用 config.yaml 中预配置的 URL
    python main.py -p tiktok -b "./需求.docx"
"""

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml

from analyzer import FieldAlignmentAnalyzer
from business_fields_extractor import extract_business_fields_with_ai, extract_business_fields_simple
from doc_generator import generate_docx
from fetcher import fetch_and_extract, get_cached, load_local_doc, save_cache


def load_config(config_path: str = None) -> dict:
    """加载配置文件"""
    if config_path is None:
        config_path = Path(__file__).parent / "config.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_api_key() -> str:
    """获取 Claude API Key"""
    key = os.environ.get("BMC_API_KEY", "sk-snfhubk4381BX4oAn9RiFIfls2AAZBiiUHLhKjkhvAvjEX8W")
    return key


async def run_alignment(
    platform: str,
    levels: list[str],
    config: dict,
    local_docs: dict[str, str] = None,
    api_urls: dict[str, str] = None,
    api_urls_shared: list[str] = None,
    business_doc_path: str = None,
    use_cache: bool = True,
    deep_crawl: bool = True,
    no_fetch: bool = False,
    output_path: str = None,
):
    """
    执行字段对齐流程。

    Args:
        platform: 平台标识 (tiktok / google_ads)
        levels: 要处理的层级列表
        config: 配置字典
        local_docs: 本地API文档路径 {level: path}
        api_urls: 官方API文档链接 {level: url}
        api_urls_shared: 多个共享URL，合并内容供所有层级使用
        business_doc_path: 业务字段文档路径(.docx/.xlsx)
        use_cache: 是否使用缓存
        deep_crawl: 是否启用深度爬取关联页面
        output_path: 输出路径，None 则自动生成
    """
    platform_config = config["platforms"].get(platform)
    if not platform_config:
        print(f"错误: 未找到平台配置 '{platform}'，可用: {list(config['platforms'].keys())}")
        sys.exit(1)

    platform_name = platform_config["name"]
    model = config.get("claude", {}).get("model", "claude-opus-4-6")
    base_url = config.get("claude", {}).get("base_url", "https://bmc-llm-relay.bluemediagroup.cn")

    # 初始化
    api_key = get_api_key()

    # Step 0: 获取业务字段
    business_fields = config.get("business_fields", {}).get(platform, {})

    if business_doc_path:
        print(f"\n{'='*60}")
        print(f"从业务文档提取字段: {business_doc_path}")
        print(f"{'='*60}")
        try:
            extracted = extract_business_fields_with_ai(business_doc_path, api_key, model, base_url)
            # 合并到 business_fields（以文档提取的为准）
            for level, fields in extracted.get("levels", {}).items():
                business_fields[level] = fields
            print(f"  ✓ 提取成功:")
            for level, fields in business_fields.items():
                print(f"    {level}: {len(fields)} 个字段")
        except Exception as e:
            print(f"  ✗ 提取失败: {e}")
            print(f"  将使用 config.yaml 中的默认业务字段")

    analyzer = FieldAlignmentAnalyzer(api_key=api_key, model=model, base_url=base_url)

    # 如果有多个共享URL 且 no_fetch 模式，直接跳过抓取
    shared_api_content = None
    if api_urls_shared and not no_fetch:
        print(f"\n{'='*60}")
        print(f"抓取 {len(api_urls_shared)} 个官方文档链接并合并...")
        print(f"{'='*60}")
        all_contents = []
        for url in api_urls_shared:
            print(f"  → 抓取: {url}")
            try:
                content = await fetch_and_extract(
                    url, use_playwright=True, deep_crawl=deep_crawl
                )
                if content and len(content.strip()) > 100:
                    all_contents.append(f"=== 来源: {url} ===\n{content}")
                    print(f"  ✓ 成功 ({len(content)} 字符)")
                else:
                    print(f"  ✗ 内容过短，跳过")
            except Exception as e:
                print(f"  ✗ 抓取失败: {e}")
        if all_contents:
            shared_api_content = "\n\n".join(all_contents)
            print(f"  → 合并完成，总内容: {len(shared_api_content)} 字符")
    elif api_urls_shared and no_fetch:
        print(f"\n  → 不抓取模式：将 {len(api_urls_shared)} 个链接作为参考传给 Claude")

    results = []

    for level in levels:
        print(f"\n{'='*60}")
        print(f"处理: {platform_name} - {level.upper()}")
        print(f"{'='*60}")

        # Step 1: 获取 API 文档内容
        api_doc_content = None
        level_api_urls = []  # 收集该层级的参考链接

        # 优先使用合并的共享内容
        if shared_api_content:
            api_doc_content = shared_api_content
            if api_urls_shared:
                level_api_urls = api_urls_shared

        # 其次使用本地文档
        elif local_docs and level in local_docs:
            print(f"  → 使用本地文档: {local_docs[level]}")
            api_doc_content = load_local_doc(local_docs[level])

        # 其次使用缓存
        elif use_cache:
            cached = get_cached(platform, level)
            if cached and len(cached.strip()) > 100:
                print(f"  → 使用缓存文档")
                api_doc_content = cached

        # 尝试在线抓取
        if api_doc_content is None and not no_fetch:
            url = None
            if api_urls and level in api_urls:
                url = api_urls[level]
            else:
                endpoint_key = f"{level}_create" if level != "ad_group" else "adgroup_create"
                endpoint = platform_config.get("endpoints", {}).get(endpoint_key, "")
                if not endpoint:
                    endpoint = platform_config.get("endpoints", {}).get(level, "")
                if endpoint:
                    url = platform_config["api_doc_base_url"] + endpoint

            if url:
                level_api_urls.append(url)
                print(f"  → 尝试抓取: {url}")
                try:
                    fetched = await fetch_and_extract(
                        url, use_playwright=True, deep_crawl=deep_crawl
                    )
                    if fetched and len(fetched.strip()) > 200:
                        api_doc_content = fetched
                        save_cache(platform, level, api_doc_content)
                        print(f"  → 抓取成功，已缓存")
                    else:
                        print(f"  → 抓取内容不足，将使用 Claude 知识库分析")
                except Exception as e:
                    print(f"  → 抓取失败 ({e})，将使用 Claude 知识库分析")

        # no_fetch 模式：只收集 URL 作为参考
        if api_doc_content is None and no_fetch:
            if api_urls and level in api_urls:
                level_api_urls.append(api_urls[level])
            print(f"  → 不抓取模式，使用 Claude 知识库分析")

        # 即使没有抓取到内容，只要有 URL 或平台信息，也可以让 Claude 分析
        if not api_doc_content and not level_api_urls:
            # 没有任何信息，用默认 URL
            level_api_urls = [f"https://business-api.tiktok.com/portal/docs (TikTok {level} create API)"]
            print(f"  → 将使用 Claude 对 {platform_name} API 的知识进行分析")

        # Step 2: 获取业务字段
        level_business_fields = business_fields.get(level, [])
        print(f"  → 业务字段数量: {len(level_business_fields)}")

        # Step 3: 调用 Claude 分析
        print(f"  → 调用 Claude 分析中...")
        try:
            result = analyzer.analyze_with_retry(
                platform=platform_name,
                level=level,
                api_doc_content=(api_doc_content or "")[:12000],
                business_fields=level_business_fields,
                api_urls=level_api_urls if level_api_urls else None,
            )
            results.append(result)
            print(f"  ✓ 分析完成: {len(result.get('fields', []))} 个字段, "
                  f"{len(result.get('linkage_rules', []))} 条联动规则")
        except Exception as e:
            print(f"  ✗ 分析失败: {e}")
            continue

    if not results:
        print("\n✗ 没有成功的分析结果，无法生成文档")
        return

    # Step 4: 生成文档
    if output_path is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        levels_str = "_".join(levels)
        base_name = f"{platform}_{levels_str}_{timestamp}"
        output_dir = Path(__file__).parent / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = str(output_dir / f"{base_name}.docx")
        # 如果同名文件已存在，追加版本号
        counter = 2
        while Path(output_path).exists():
            output_path = str(output_dir / f"{base_name}_v{counter}.docx")
            counter += 1

    print(f"\n{'='*60}")
    print("生成文档...")
    generate_docx(
        results=results,
        platform=platform_name,
        output_path=output_path,
        title=f"{platform_name} 字段对齐文档 (自动生成)",
    )

    # 同时输出 JSON 供后续使用
    json_path = output_path.replace(".docx", ".json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"✓ JSON 数据已保存: {json_path}")

    print(f"\n{'='*60}")
    print("全部完成!")
    print(f"{'='*60}")


def main():
    parser = argparse.ArgumentParser(
        description="字段对齐 Agent - 自动对齐广告平台 API 字段与业务字段"
    )
    parser.add_argument(
        "--platform", "-p",
        default="tiktok",
        help="平台标识 (tiktok / google_ads)，默认 tiktok",
    )
    parser.add_argument(
        "--levels", "-l",
        default="campaign,adgroup,ad",
        help="要处理的层级，逗号分隔，默认 campaign,adgroup,ad",
    )
    parser.add_argument(
        "--config", "-c",
        default=None,
        help="配置文件路径，默认使用同目录下的 config.yaml",
    )
    parser.add_argument(
        "--business-doc", "-b",
        default=None,
        help="业务字段文档路径 (.docx / .xlsx / .csv)，自动提取业务需要的字段",
    )
    parser.add_argument(
        "--api-url", "-u",
        nargs="*",
        help="官方 API 文档链接，格式: level=url 或直接传 url（应用到所有层级）\n"
             "示例: campaign=https://... adgroup=https://...\n"
             "或: https://...(单个链接应用到所有层级)",
    )
    parser.add_argument(
        "--local-doc",
        nargs="*",
        help="本地API文档路径，格式: level=path (如 campaign=./docs/tt_campaign.txt)",
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help="输出文件路径，默认自动生成",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="禁用缓存，强制重新抓取",
    )
    parser.add_argument(
        "--no-deep-crawl",
        action="store_true",
        help="禁用深度爬取，只抓取传入的 URL 本身，不追踪关联页面",
    )
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="不进行网页抓取，直接将 URL 作为参考链接交给 Claude 用其知识库分析",
    )

    args = parser.parse_args()

    # 加载配置
    config = load_config(args.config)

    # 解析层级
    levels = [l.strip() for l in args.levels.split(",")]

    # 解析本地文档
    local_docs = {}
    if args.local_doc:
        for item in args.local_doc:
            if "=" in item:
                level, path = item.split("=", 1)
                local_docs[level.strip()] = path.strip()

    # 解析 API URL
    api_urls = {}
    api_urls_shared = []  # 多个裸URL，合并内容供所有层级使用
    if args.api_url:
        for item in args.api_url:
            if "=" in item and not item.startswith("http"):
                # 格式: level=url
                level, url = item.split("=", 1)
                api_urls[level.strip()] = url.strip()
            else:
                # 裸 URL
                api_urls_shared.append(item.strip())

        # 如果只有一个裸URL，应用到所有层级（旧行为）
        if len(api_urls_shared) == 1 and not api_urls:
            for level in levels:
                api_urls[level] = api_urls_shared[0]
            api_urls_shared = []
        # 如果有多个裸URL，保留在 api_urls_shared，后续合并抓取

    # 运行
    asyncio.run(
        run_alignment(
            platform=args.platform,
            levels=levels,
            config=config,
            local_docs=local_docs,
            api_urls=api_urls,
            api_urls_shared=api_urls_shared,
            business_doc_path=args.business_doc,
            use_cache=not args.no_cache,
            deep_crawl=not args.no_deep_crawl,
            no_fetch=args.no_fetch,
            output_path=args.output,
        )
    )


if __name__ == "__main__":
    main()
