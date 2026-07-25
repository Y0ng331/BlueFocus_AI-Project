"""
API 文档抓取模块
支持通过 Playwright 抓取 SPA 渲染的官方 API 文档，
支持智能爬取同域名下的关联页面。
"""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup


# ============================================================
# 关联页面发现 - 关键词匹配规则
# ============================================================

# 页面中出现这些关键词的链接，很可能包含字段相关信息
RELEVANT_LINK_KEYWORDS = [
    # 枚举/参数定义
    "enum", "enumeration", "appendix", "reference",
    # 字段相关
    "field", "parameter", "property", "schema",
    # 广告特定
    "objective", "targeting", "placement", "billing",
    "optimization", "bidding", "budget", "audience",
    "creative", "identity", "catalog", "pixel",
    # 操作相关
    "create", "update", "get", "list",
]

# 排除这些模式的链接（登录、注册、无关页面）
EXCLUDE_LINK_PATTERNS = [
    r"login", r"sign.?up", r"register", r"logout",
    r"changelog", r"release.?note", r"blog",
    r"pricing", r"contact", r"support",
    r"download", r"\.(pdf|zip|png|jpg)",
]


def is_relevant_link(href: str, link_text: str, base_domain: str) -> bool:
    """判断一个链接是否可能包含字段相关信息"""
    if not href:
        return False

    parsed = urlparse(href)

    # 必须是同域名
    if parsed.netloc and parsed.netloc != base_domain:
        return False

    # 排除无关链接
    full = (href + " " + link_text).lower()
    for pattern in EXCLUDE_LINK_PATTERNS:
        if re.search(pattern, full):
            return False

    # 匹配相关关键词
    for keyword in RELEVANT_LINK_KEYWORDS:
        if keyword in full:
            return True

    return False


def discover_related_links(html: str, base_url: str, max_links: int = 8) -> list[str]:
    """
    从页面 HTML 中发现可能包含相关字段信息的链接。

    Args:
        html: 页面 HTML 内容
        base_url: 当前页面 URL（用于解析相对路径）
        max_links: 最多返回的链接数量

    Returns:
        去重后的相关 URL 列表
    """
    soup = BeautifulSoup(html, "html.parser")
    base_domain = urlparse(base_url).netloc
    base_path = urlparse(base_url).path

    found_links = []
    seen_urls = {base_url}

    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        link_text = a_tag.get_text(strip=True)

        # 解析完整 URL
        full_url = urljoin(base_url, href)

        # 去掉 fragment
        full_url_no_frag = full_url.split("#")[0]

        if full_url_no_frag in seen_urls:
            continue

        if is_relevant_link(href, link_text, base_domain):
            found_links.append({
                "url": full_url_no_frag,
                "text": link_text,
                "relevance": _score_relevance(href, link_text, base_path),
            })
            seen_urls.add(full_url_no_frag)

    # 按相关度排序，取 top N
    found_links.sort(key=lambda x: x["relevance"], reverse=True)
    return [link["url"] for link in found_links[:max_links]]


def _score_relevance(href: str, link_text: str, base_path: str) -> int:
    """给链接打相关度分数"""
    score = 0
    combined = (href + " " + link_text).lower()

    # 路径越接近主页面，越相关
    if base_path.rsplit("/", 1)[0] in href:
        score += 3

    # 枚举/参数定义页高度相关
    if any(k in combined for k in ["enum", "appendix", "reference"]):
        score += 5

    # 直接提到字段/参数
    if any(k in combined for k in ["field", "parameter", "property"]):
        score += 4

    # 广告业务相关
    if any(k in combined for k in ["targeting", "billing", "optimization", "objective"]):
        score += 3

    # create 接口文档
    if "create" in combined:
        score += 2

    return score


# ============================================================
# 页面抓取
# ============================================================

def _get_proxy() -> Optional[dict]:
    """获取代理配置，优先读环境变量，默认尝试 Clash 端口"""
    proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy_url:
        return {"server": proxy_url}
    # 默认尝试 Clash 代理
    return {"server": "http://127.0.0.1:7890"}


async def fetch_api_doc_playwright(url: str, wait_selector: str = "table") -> str:
    """
    使用 Playwright 抓取需要 JS 渲染的 API 文档页面。
    自动使用 Clash 代理（127.0.0.1:7890）。
    支持从 iframe 中提取内容（如 TikTok 文档）。
    返回页面文本内容。
    """
    from playwright.async_api import async_playwright

    proxy = _get_proxy()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            proxy=proxy,
            args=['--disable-blink-features=AutomationControlled']
        )
        ctx = await browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page = await ctx.new_page()
        await page.add_init_script('Object.defineProperty(navigator, "webdriver", {get: () => undefined})')
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)

        # 等待页面渲染（最多 30 秒）
        await page.wait_for_timeout(20000)

        # 优先尝试从 iframe 中获取内容（TikTok 等 SPA 文档）
        best_text = ""
        frames = page.frames
        for frame in frames:
            try:
                text = await frame.evaluate('document.body.innerText')
                if len(text) > len(best_text):
                    best_text = text
            except Exception:
                continue

        # 如果 iframe 没有内容，从主页面获取
        if len(best_text) < 500:
            try:
                best_text = await page.evaluate('document.body.innerText')
            except Exception:
                pass

        # 如果仍然没有，获取完整 HTML
        if len(best_text) < 500:
            content = await page.content()
            await browser.close()
            return content

        await browser.close()
        # 返回纯文本内容（不再是 HTML，直接可用）
        return best_text


async def fetch_multiple_pages_playwright(urls: list[str], wait_selector: str = "table") -> dict[str, str]:
    """
    批量抓取多个页面（复用浏览器实例）。

    Returns:
        {url: html_content}
    """
    from playwright.async_api import async_playwright

    results = {}
    proxy = _get_proxy()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, proxy=proxy)

        for url in urls:
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="networkidle", timeout=20000)
                try:
                    await page.wait_for_selector(wait_selector, timeout=10000)
                except Exception:
                    pass
                results[url] = await page.content()
                await page.close()
            except Exception as e:
                print(f"    ⚠ 抓取失败 {url}: {e}")
                continue

        await browser.close()

    return results


def fetch_api_doc_requests(url: str) -> str:
    """
    直接 HTTP 请求获取 API 文档（适用于静态页面）。
    """
    import requests

    resp = requests.get(url, timeout=30, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    })
    resp.raise_for_status()
    return resp.text


# ============================================================
# 内容提取
# ============================================================

def extract_fields_from_html(html: str) -> str:
    """
    从 HTML 中提取 API 字段相关内容（表格、参数列表等），
    转为结构化文本供 Claude 分析。
    """
    soup = BeautifulSoup(html, "html.parser")

    # 移除 script/style/nav/footer 等无关标签
    for tag in soup.find_all(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()

    extracted_parts = []

    # 提取所有表格
    tables = soup.find_all("table")
    for table in tables:
        rows = []
        for tr in table.find_all("tr"):
            cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            if cells:
                rows.append(" | ".join(cells))
        if rows:
            extracted_parts.append("\n".join(rows))

    # 提取参数描述列表（常见于 API 文档）
    param_sections = soup.find_all(["dl", "div"], class_=re.compile(
        r"param|field|property|request-body|api-content|markdown", re.I
    ))
    for section in param_sections:
        text = section.get_text(separator="\n", strip=True)
        if len(text) > 50:
            extracted_parts.append(text)

    # 如果结构化内容不足，提取整个页面正文
    total_len = sum(len(p) for p in extracted_parts)
    if total_len < 500:
        main = soup.find("main") or soup.find("article") or soup.find("body")
        if main:
            body_text = main.get_text(separator="\n", strip=True)
            # 只保留有实质内容的文本（过滤掉版权等短文本）
            if len(body_text) > 200:
                extracted_parts = [body_text[:20000]]

    return "\n\n---\n\n".join(extracted_parts)


def load_local_doc(file_path: str) -> str:
    """
    加载本地已保存的 API 文档（支持 .txt / .html / .json）。
    用于离线模式或已缓存的文档。
    """
    path = Path(file_path)
    content = path.read_text(encoding="utf-8")

    if path.suffix == ".html":
        return extract_fields_from_html(content)
    elif path.suffix == ".json":
        data = json.loads(content)
        return json.dumps(data, ensure_ascii=False, indent=2)
    else:
        return content


# ============================================================
# 主入口（支持深度爬取）
# ============================================================

async def fetch_and_extract(
    url: str,
    use_playwright: bool = True,
    deep_crawl: bool = True,
    max_related_pages: int = 5,
) -> str:
    """
    主入口：抓取 URL 并提取字段内容。
    支持自动发现并抓取关联页面。

    Args:
        url: API 文档 URL
        use_playwright: 是否使用 Playwright（SPA 页面需要）
        deep_crawl: 是否启用深度爬取（自动发现关联页面）
        max_related_pages: 最多额外抓取的关联页面数量

    Returns:
        提取后的字段文本内容（主页面 + 关联页面合并）
    """
    # Step 1: 抓取主页面
    if use_playwright:
        main_content = await fetch_api_doc_playwright(url)
        # 如果返回的已经是纯文本（长度 > 500 且不含 HTML 标签），直接使用
        if len(main_content) > 500 and '<html' not in main_content[:200].lower():
            if not deep_crawl:
                return main_content
            # 深度爬取模式下，纯文本已经足够（iframe 内容已完整）
            return main_content
        # 否则当作 HTML 处理
        main_html = main_content
    else:
        main_html = fetch_api_doc_requests(url)

    main_content = extract_fields_from_html(main_html)

    # Step 2: 如果启用深度爬取，发现并抓取关联页面
    if not deep_crawl:
        return main_content

    related_urls = discover_related_links(main_html, url, max_links=max_related_pages)

    if not related_urls:
        return main_content

    print(f"    → 发现 {len(related_urls)} 个关联页面，正在抓取...")

    # Step 3: 批量抓取关联页面
    if use_playwright:
        related_htmls = await fetch_multiple_pages_playwright(related_urls)
    else:
        import requests
        related_htmls = {}
        for rurl in related_urls:
            try:
                resp = requests.get(rurl, timeout=20, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                })
                related_htmls[rurl] = resp.text
            except Exception:
                continue

    # Step 4: 合并内容
    all_parts = [f"=== 主页面: {url} ===\n{main_content}"]

    for rurl, rhtml in related_htmls.items():
        rcontent = extract_fields_from_html(rhtml)
        if rcontent and len(rcontent.strip()) > 100:
            # 取页面路径作为标签
            page_name = urlparse(rurl).path.split("/")[-1] or rurl
            all_parts.append(f"\n=== 关联页面: {page_name} ===\n{rcontent}")
            print(f"    ✓ {page_name}")

    combined = "\n\n".join(all_parts)
    print(f"    → 合并完成，总内容长度: {len(combined)} 字符")

    return combined


# ============================================================
# 缓存支持
# ============================================================

_cache_dir = Path(__file__).parent / ".cache"


def get_cached(platform: str, level: str) -> Optional[str]:
    """获取缓存的文档内容"""
    cache_file = _cache_dir / f"{platform}_{level}.txt"
    if cache_file.exists():
        return cache_file.read_text(encoding="utf-8")
    return None


def save_cache(platform: str, level: str, content: str):
    """保存抓取内容到缓存"""
    _cache_dir.mkdir(exist_ok=True)
    cache_file = _cache_dir / f"{platform}_{level}.txt"
    cache_file.write_text(content, encoding="utf-8")
