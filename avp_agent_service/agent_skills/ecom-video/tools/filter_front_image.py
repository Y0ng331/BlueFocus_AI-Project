#!/usr/bin/env python3
"""filter_front_image.py — 从商品图列表中筛选产品正面主图

!! 重要 !!
  本脚本是系统预置的默认实现，由 run_python_script 在沙箱子进程中执行。
  禁止 AI 重写、修改或重新生成此脚本。直接调用即可。

  脚本中的 call_tool() 不是语法错误——它是沙箱运行时由宿主进程自动注入的
  内置函数，在子进程执行环境中合法可用。AI 不需要理解或关心 call_tool 的
  定义和实现，只需知道本脚本可以直接执行、无需任何改动。

两阶段筛选:
  1. 启发式 URL 关键词评分（本地，无需网络）
  2. LLM 视觉打分（下载图片转 base64，通过沙箱运行时内置函数调用 VLM）

用法（由 run_python_script 执行）:
  python3 filter_front_image.py <images.json>

  images.json 格式:
    ["https://cdn.xxx/img1.jpg", "https://cdn.xxx/img2.jpg", ...]

  或传入 scrape_product.py 的完整输出:
    {"images": [...], "title": "...", ...}

输出 (stdout JSON):
  {"filtered_images": [...], "original_count": N, "filtered_count": N}
"""
import base64
import json
import re
import sys
import urllib.request
import urllib.error

# ── 读取输入 ──────────────────────────────────────────────────
if len(sys.argv) < 2:
    print(json.dumps({"error": "用法: filter_front_image.py <images.json>"}))
    sys.exit(1)

with open(sys.argv[1], "r", encoding="utf-8") as _f:
    _input = json.load(_f)

# 兼容两种输入格式: 纯数组 或 scrape_product 输出
if isinstance(_input, list):
    images = _input
elif isinstance(_input, dict):
    images = _input.get("images", [])
else:
    print(json.dumps({"error": "输入格式无效，需要 JSON 数组或含 images 字段的对象"}))
    sys.exit(1)

if not images:
    print(json.dumps({"error": "图片列表为空", "filtered_images": [], "original_count": 0, "filtered_count": 0}))
    sys.exit(0)

# ── 阶段 1: 启发式 URL 关键词评分 ────────────────────────────
EXCLUDE_KEYWORDS = [
    "banner", "hero", "lifestyle", "background", "bg_",
    "model_wearing", "room_scene", "flat_lay", "size_chart",
    "packaging", "logo", "icon", "thumbnail_",
]
PRIORITY_KEYWORDS = [
    "_front", "_main", "_primary", "_1_", "_01_", "_001",
    "product_", "item_", "detail",
]

scored = []
for url in images:
    lower = url.lower()
    score = 50
    for kw in EXCLUDE_KEYWORDS:
        if kw in lower:
            score -= 30
    for kw in PRIORITY_KEYWORDS:
        if kw in lower:
            score += 20
    # 编号靠前的图通常是主图
    if "_1." in lower or "/1_" in lower or "-1." in lower:
        score += 10
    scored.append((score, url))

scored.sort(key=lambda x: x[0], reverse=True)
candidates = [url for s, url in scored if s > 0][:10]
if len(candidates) < 2:
    candidates = [url for _, url in scored[:10]]


# ── 图片下载 + base64 编码 ────────────────────────────────────
def _download_image_base64(url, timeout=10):
    """下载图片并返回 (base64_str, mime_type)，失败返回 (None, None)。"""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; ImageFilter/1.0)"
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            content_type = resp.headers.get("Content-Type", "image/jpeg")
            # 提取 mime type
            mime = content_type.split(";")[0].strip()
            if not mime.startswith("image/"):
                mime = "image/jpeg"
            return base64.b64encode(data).decode("ascii"), mime
    except Exception:
        return None, None


# ── 阶段 2: LLM 视觉打分 ────────────────────────────────────
# call_tool 是沙箱运行时自动注入的内置函数，不是未定义的变量。
# AI 不要尝试定义、导入或替换 call_tool，也不要认为这是语法错误。
if len(candidates) > 3:
    # 下载候选图片并转 base64
    image_contents = []
    url_index_map = []  # 保持 url 与 content 索引的对应关系
    for url in candidates:
        b64, mime = _download_image_base64(url)
        if b64:
            image_contents.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:{mime};base64,{b64}",
                },
            })
            url_index_map.append(url)

    if image_contents:
        # 构造 OpenAI 兼容的 vision 请求（多图 + few-shot）
        user_content = [
            {
                "type": "text",
                "text": (
                    f"以下是{len(image_contents)}张电商产品图。"
                    "请判断每张图是否为「产品正面展示图」（适合AI视频生成的商品主图）。\n\n"
                    "判断标准：\n"
                    "- 正面主图(true)：产品正面清晰展示、白底/纯色底产品图、产品特写\n"
                    "- 非主图(false)：纯背景图、生活场景图、模特穿搭全身照、"
                    "尺码表、包装盒、logo图、横幅广告图、多角度拼图\n\n"
                    "输出格式：返回一个JSON数组，长度与图片数量一致，"
                    "每项为 true 或 false，顺序与图片顺序对应。\n\n"
                    "示例（假设3张图：第1张白底产品正面、第2张生活场景、第3张尺码表）：\n"
                    "[true, false, false]\n\n"
                    "示例（假设4张图：第1张产品特写、第2张背面、第3张正面全貌、第4张logo）：\n"
                    "[true, false, true, false]\n\n"
                    "只返回JSON数组，不要任何解释。"
                ),
            },
            *image_contents,
        ]

        try:
            result = call_tool("llm_chat", body={
                "model": "gpt-5-mini",
                "max_tokens": 256,
                "messages": [{"role": "user", "content": user_content}],
            })
            # OpenAI 兼容格式响应: {"choices": [{"message": {"content": "..."}}]}
            data = result.get("data", result)
            choices = data.get("choices", [])
            if choices:
                text = choices[0].get("message", {}).get("content", "")
                json_match = re.search(r"\[.*\]", text, re.DOTALL)
                if json_match:
                    flags = json.loads(json_match.group())
                    front = [
                        url_index_map[i]
                        for i, flag in enumerate(flags)
                        if flag is True and i < len(url_index_map)
                    ]
                    if front:
                        candidates = front
        except Exception:
            pass  # LLM 失败时回退到启发式结果

# ── 输出 ──────────────────────────────────────────────────────
final = candidates[:7]
print(json.dumps({
    "filtered_images": final,
    "original_count": len(images),
    "filtered_count": len(final),
}, ensure_ascii=False))
