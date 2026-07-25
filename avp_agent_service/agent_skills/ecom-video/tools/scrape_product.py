#!/usr/bin/env python3
"""电商产品页图片爬虫 — 支持 Shopline 产品页和分类页

用法: python3 scrape_product.py <URL>
输出: JSON {url, page_type, title, description, images[], image_count}
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

MAX_IMAGES = 7


def fetch_html(url, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 403 and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < retries - 1:
                time.sleep(2)
                continue
            raise
    return ""


def normalize_img_url(src):
    base = src.split("?")[0]
    if not base.startswith("http"):
        return None
    return f"{base}?w=1500&h=1500"


def extract_product_images(html):
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.DOTALL)
    for script in scripts:
        s = script.strip()
        if not s.startswith("["):
            continue
        try:
            data = json.loads(s)
        except (json.JSONDecodeError, ValueError):
            continue
        if not (isinstance(data, list) and data and isinstance(data[0], dict) and "featured_image" in data[0]):
            continue
        seen = {}
        for variant in data:
            fi = variant.get("featured_image") or {}
            src = fi.get("src", "")
            if src and src not in seen:
                seen[src] = True
        urls = [normalize_img_url(u) for u in list(seen.keys())[:MAX_IMAGES]]
        return [u for u in urls if u]

    ld_match = re.search(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
    if ld_match:
        try:
            ld = json.loads(ld_match.group(1))
            images = ld.get("image", [])
            if isinstance(images, str):
                images = [images]
            return [normalize_img_url(u) for u in images[:MAX_IMAGES] if normalize_img_url(u)]
        except (json.JSONDecodeError, ValueError):
            pass

    og_images = re.findall(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html)
    return [normalize_img_url(u) for u in og_images[:MAX_IMAGES] if normalize_img_url(u)]


def extract_collection_images(html):
    pattern = r'href="/products/([a-zA-Z0-9_\-]+)"[^>]*>[\s\S]{0,2000}?<img[^>]+src="(https://[^"?]+(?:myshopline|shopify|cdn)[^"?]*)"'
    matches = re.findall(pattern, html, re.DOTALL)
    seen_slugs = {}
    for slug, img_src in matches:
        if slug not in seen_slugs and len(seen_slugs) < MAX_IMAGES:
            normalized = normalize_img_url(img_src)
            if normalized:
                seen_slugs[slug] = normalized
    return list(seen_slugs.values())


def extract_title(html):
    m = re.search(r"<title[^>]*>([^<]+)</title>", html)
    if m:
        return m.group(1).strip().split("|")[0].strip()
    og_m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
    if og_m:
        return og_m.group(1).strip()
    return ""


def extract_description(html):
    og_m = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', html)
    if og_m:
        return og_m.group(1).strip()
    return ""


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "用法: scrape_product.py <URL>"}))
        sys.exit(1)

    url = sys.argv[1]
    parsed = urllib.parse.urlparse(url)
    path = parsed.path

    try:
        html = fetch_html(url)
    except Exception as e:
        print(json.dumps({"error": f"抓取失败: {str(e)}", "url": url}))
        sys.exit(1)

    if not html:
        print(json.dumps({"error": "页面内容为空", "url": url}))
        sys.exit(1)

    if "/collections/" in path:
        page_type = "collection"
        images = extract_collection_images(html)
    else:
        page_type = "product"
        images = extract_product_images(html)

    result = {
        "url": url,
        "page_type": page_type,
        "title": extract_title(html),
        "description": extract_description(html),
        "images": images,
        "image_count": len(images),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
