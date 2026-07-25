#!/usr/bin/env python3
"""
视频拼接 + TOS 上传独立工具

将多段视频 URL 按顺序拼接为完整视频，上传至火山 TOS，回写蓝图，删除本地文件。

用法：
  # 方式 1: 从 video-result JSON 读取各 scene 的 URL
  python3 concat_upload.py --video-result <path> [--blueprint <path>] [--product-name <name>]

  # 方式 2: 直接传视频 URL 列表
  python3 concat_upload.py --urls <url1>,<url2>,<url3> [--blueprint <path>] [--product-name <name>]

  # 方式 3: 从 stdin 读取 JSON（格式: {"urls": [...]} 或 {"video_result": "path"}）
  echo '{"urls":["url1","url2"]}' | python3 concat_upload.py [--blueprint <path>]

环境变量（全部从 CONCAT_UPLOAD_ 前缀读取）：
  CONCAT_UPLOAD_TOS_ACCESS_KEY
  CONCAT_UPLOAD_TOS_SECRET_KEY
  CONCAT_UPLOAD_TOS_ENDPOINT
  CONCAT_UPLOAD_TOS_REGION
  CONCAT_UPLOAD_TOS_BUCKET
  CONCAT_UPLOAD_TOS_CDN_DOMAIN
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import ssl; ssl._create_default_https_context = ssl._create_unverified_context
from datetime import datetime, timezone, timedelta

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_tos_upload

# ── Constants ────────────────────────────────────────────────────────────────

MEDIA_DIR = os.path.expanduser(os.environ.get("MEDIA_PROJECT_DIR", "~/.openclaw/media/project"))
MAX_TOS_RETRY = 2
TZ = timezone(timedelta(hours=8))

# ── Project directory ────────────────────────────────────────────────────────

_project_dir = ""  # will be set from blueprint path
_log_file_handle = None


# ── Logging ──────────────────────────────────────────────────────────────────

def init_log_file(project_dir: str):
    """Initialize log file in project_dir/logs/."""
    global _log_file_handle
    if not project_dir:
        return
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"concat_{ts_str}.log")
    _log_file_handle = open(log_path, "w", encoding="utf-8")

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, file=sys.stderr, flush=True)
    if _log_file_handle:
        _log_file_handle.write(line + "\n")
        _log_file_handle.flush()


def log_banner(title: str):
    log("")
    log("=" * 60)
    log(f"  {title}")
    log("=" * 60)


# ── Video URL Extraction ────────────────────────────────────────────────────

def urls_from_video_result(result_path: str) -> list:
    """Extract ordered video URLs from a video-result JSON file."""
    with open(result_path, "r", encoding="utf-8") as f:
        state = json.load(f)

    scenes = state.get("scenes", {})
    if not scenes:
        raise RuntimeError(f"No scenes found in {result_path}")

    scene_keys = sorted(scenes.keys(), key=lambda x: int(x.split("_")[1]))
    urls = []
    for sk in scene_keys:
        url = scenes[sk].get("video_task", {}).get("video_url", "")
        if not url:
            raise RuntimeError(f"{sk} has no video_url in {result_path}")
        urls.append(url)

    return urls


# ── Step 1: Download & Concat ───────────────────────────────────────────────

def _probe_duration(path: str) -> float:
    """Probe video duration in seconds. Returns 0.0 on failure."""
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=10,
        )
        if probe.returncode == 0 and probe.stdout.strip():
            return float(probe.stdout.strip())
    except Exception:
        pass
    return 0.0


def step_concat(video_urls: list, product_name: str = "video") -> dict:
    """Download video URLs and concat with ffmpeg.
    Returns dict with keys: output_path, parts (list of {index, size_mb, duration_s}),
    total_duration, total_size_mb."""
    log_banner("Step 1/3: 下载 & FFmpeg 拼接")
    log(f"  Videos to concat: {len(video_urls)}")

    if len(video_urls) == 0:
        raise RuntimeError("No video URLs provided")

    # Download all — use project_dir/asset/video/ if available, else tempdir
    if _project_dir:
        tmp_dir = os.path.join(_project_dir, "asset", "video")
        os.makedirs(tmp_dir, exist_ok=True)
    else:
        tmp_dir = tempfile.mkdtemp(prefix="concat_upload_")
    local_files = []
    parts_info = []
    for i, url in enumerate(video_urls, 1):
        local_path = os.path.join(tmp_dir, f"part_{i:03d}.mp4")
        log(f"  Downloading part {i}/{len(video_urls)}...")
        try:
            urllib.request.urlretrieve(url, local_path)
        except Exception as e:
            raise RuntimeError(f"Failed to download part {i}: {e}\n  URL: {url[:120]}")
        size_mb = os.path.getsize(local_path) / 1024 / 1024
        dur = _probe_duration(local_path)
        log(f"    {size_mb:.1f} MB, {dur:.1f}s")
        local_files.append(local_path)
        parts_info.append({"index": i, "size_mb": size_mb, "duration_s": dur})

    # If only 1 video, no need to concat
    if len(local_files) == 1:
        log("  Only 1 video, skipping FFmpeg concat")
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = os.path.join(_project_dir, "asset", "video") if _project_dir else MEDIA_DIR
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, f"{product_name}_final_{ts}.mp4")
        shutil.copy2(local_files[0], output_path)
        # Cleanup only the downloaded part file, NOT the whole directory
        try:
            os.remove(local_files[0])
        except OSError:
            pass
        size_mb = os.path.getsize(output_path) / 1024 / 1024
        log(f"  Final video: {output_path} ({size_mb:.1f} MB)")
        return {
            "output_path": output_path,
            "parts": parts_info,
            "total_duration": parts_info[0]["duration_s"],
            "total_size_mb": size_mb,
        }

    # Create concat list
    concat_file = os.path.join(tmp_dir, "concat.txt")
    with open(concat_file, "w") as f:
        for lf in local_files:
            f.write(f"file '{lf}'\n")

    # FFmpeg concat
    output_dir = os.path.join(_project_dir, "asset", "video") if _project_dir else MEDIA_DIR
    os.makedirs(output_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = os.path.join(output_dir, f"{product_name}_final_{ts}.mp4")

    log(f"  Concatenating {len(local_files)} videos...")
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_file,
         "-c", "copy", output_path],
        capture_output=True, timeout=300,
    )

    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"FFmpeg concat failed: {stderr[:500]}")

    # Probe final duration
    total_duration = _probe_duration(output_path)

    size_mb = os.path.getsize(output_path) / 1024 / 1024
    log(f"  ✅ Final video: {output_path}")
    log(f"     Duration: {total_duration:.1f}s, Size: {size_mb:.1f} MB")

    # Cleanup temp downloads (only part files + concat list, NOT the final output)
    for lf in local_files:
        try:
            os.remove(lf)
        except OSError:
            pass
    try:
        os.remove(concat_file)
    except OSError:
        pass

    return {
        "output_path": output_path,
        "parts": parts_info,
        "total_duration": total_duration,
        "total_size_mb": size_mb,
    }


# ── Step 2: TOS Upload ──────────────────────────────────────────────────────

def upload_to_tos(local_path: str, tos_key: str) -> str:
    """Upload file to TOS via platform API. Returns CDN URL or empty string."""
    return platform_tos_upload(local_path, tos_key, max_retries=MAX_TOS_RETRY + 1)


def step_upload(local_video_path: str) -> str:
    """Upload final video to TOS. Returns CDN URL or empty string."""
    log_banner("Step 2/3: 上传至火山 TOS")

    filename = os.path.basename(local_video_path)
    tos_key = f"concat-upload/{filename}"
    file_size_mb = os.path.getsize(local_video_path) / 1024 / 1024
    log(f"  Uploading {filename} ({file_size_mb:.1f} MB)...")

    tos_url = upload_to_tos(local_video_path, tos_key)

    if not tos_url:
        log("  ❌ TOS upload failed! Keeping local file as fallback.")
        return ""

    log(f"  ✅ TOS URL: {tos_url}")
    return tos_url


# ── Step 3: Blueprint Update + Cleanup ──────────────────────────────────────

def step_update_blueprint_and_cleanup(
    tos_url: str, local_video_path: str, blueprint_path: str = None
) -> None:
    """Update blueprint result_video_url and delete local video file."""
    log_banner("Step 3/3: 回写蓝图 & 清理本地文件")

    now_str = datetime.now(TZ).isoformat()

    # ── Update blueprint ──
    if blueprint_path and os.path.exists(blueprint_path):
        try:
            with open(blueprint_path, "r", encoding="utf-8") as f:
                bp_data = json.load(f)

            bp = bp_data.get("blueprint", bp_data)

            new_entry = {
                "video_url": tos_url,
                "created_at": now_str,
            }

            # Append to result_video_url
            if "result_video_url" not in bp:
                bp["result_video_url"] = []
            bp["result_video_url"].append(new_entry)

            # Write back
            if "blueprint" in bp_data:
                bp_data["blueprint"] = bp
            with open(blueprint_path, "w", encoding="utf-8") as f:
                json.dump(bp_data, f, ensure_ascii=False, indent=2)

            log(f"  ✅ Blueprint updated: {blueprint_path}")
            log(f"     result_video_url entries: {len(bp['result_video_url'])}")
        except Exception as e:
            log(f"  ⚠️ Failed to update blueprint: {e}")
            log(f"  TOS URL is still valid: {tos_url}")
    else:
        if blueprint_path:
            log(f"  ⚠️ Blueprint not found: {blueprint_path}")
        else:
            log(f"  ⚠️ No --blueprint provided, skipping blueprint update")

    # ── Delete local video file ──
    if os.path.exists(local_video_path):
        try:
            os.remove(local_video_path)
            log(f"  🗑️ Deleted local file: {local_video_path}")
        except Exception as e:
            log(f"  ⚠️ Failed to delete local file: {e}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="视频拼接 + TOS 上传工具（独立使用）"
    )
    parser.add_argument(
        "--video-result", dest="video_result", default=None,
        help="视频结果 JSON 路径（从 video-producer 输出读取各 scene URL）"
    )
    parser.add_argument(
        "--urls", default=None,
        help="视频 URL 列表，逗号分隔（按顺序拼接）"
    )
    parser.add_argument(
        "--blueprint", default=None,
        help="蓝图 JSON 路径（回写 result_video_url 字段）"
    )
    parser.add_argument(
        "--product-name", dest="product_name", default=None,
        help="产品名称（用于文件命名，默认从蓝图或 video-result 提取）"
    )
    args = parser.parse_args()

    start_time = datetime.now()
    log("=" * 60)
    log("  视频拼接 + TOS 上传 🎬")
    log("=" * 60)

    # ── Resolve video URLs ──
    video_urls = []
    product_name = args.product_name or "video"

    if args.urls:
        # Mode: direct URL list
        video_urls = [u.strip() for u in args.urls.split(",") if u.strip()]
        log(f"  Input mode: --urls ({len(video_urls)} URLs)")

    elif args.video_result:
        # Mode: video-result JSON
        if not os.path.exists(args.video_result):
            log(f"ERROR: video-result not found: {args.video_result}")
            sys.exit(1)
        video_urls = urls_from_video_result(args.video_result)
        # Extract product name from video-result if not provided
        if not args.product_name:
            with open(args.video_result, "r", encoding="utf-8") as f:
                vr = json.load(f)
            product_name = vr.get("product_name", "video")
        log(f"  Input mode: --video-result ({len(video_urls)} scenes)")

    else:
        # Mode: stdin JSON
        stdin_data = sys.stdin.read().strip()
        if not stdin_data:
            log("ERROR: No input. Use --urls, --video-result, or pipe JSON to stdin.")
            sys.exit(1)
        try:
            stdin_json = json.loads(stdin_data)
        except json.JSONDecodeError:
            log("ERROR: stdin is not valid JSON")
            sys.exit(1)

        if "urls" in stdin_json:
            video_urls = stdin_json["urls"]
        elif "video_result" in stdin_json:
            vr_path = stdin_json["video_result"]
            if not os.path.exists(vr_path):
                log(f"ERROR: video_result not found: {vr_path}")
                sys.exit(1)
            video_urls = urls_from_video_result(vr_path)
            if not args.product_name:
                with open(vr_path, "r", encoding="utf-8") as f:
                    vr = json.load(f)
                product_name = vr.get("product_name", "video")
        else:
            log("ERROR: stdin JSON must have 'urls' or 'video_result' key")
            sys.exit(1)
        log(f"  Input mode: stdin ({len(video_urls)} URLs)")

    # Extract product name from blueprint if still default
    if product_name == "video" and args.blueprint and os.path.exists(args.blueprint):
        try:
            with open(args.blueprint, "r", encoding="utf-8") as f:
                bp_data = json.load(f)
            bp = bp_data.get("blueprint", bp_data)
            product_name = bp.get("product", {}).get("name", "video")
        except Exception:
            pass

    log(f"  Product name: {product_name}")
    log(f"  Video URLs: {len(video_urls)}")

    # Initialize project directory and log file from blueprint path
    global _project_dir
    if args.blueprint and os.path.exists(args.blueprint):
        _project_dir = os.path.dirname(os.path.abspath(args.blueprint))
        init_log_file(_project_dir)

    if not video_urls:
        log("ERROR: No video URLs to process")
        sys.exit(1)

    try:
        # ── Step 1: Download & Concat ──
        concat_result = step_concat(video_urls, product_name)
        local_video = concat_result["output_path"]

        # ── Step 2: TOS Upload ──
        tos_url = step_upload(local_video)

        if not tos_url:
            # Upload failed, output local path
            elapsed = (datetime.now() - start_time).total_seconds()
            log("")
            log("=" * 60)
            log(f"  ⚠️ 拼接完成但 TOS 上传失败 ({elapsed:.0f}s)")
            log(f"  本地文件: {local_video}")
            log("=" * 60)
            print(local_video)
            sys.exit(1)

        # ── Step 3: Blueprint Update + Cleanup ──
        step_update_blueprint_and_cleanup(tos_url, local_video, args.blueprint)

        # ── Final Report ──
        elapsed = (datetime.now() - start_time).total_seconds()
        project_folder = os.path.basename(_project_dir) if _project_dir else "N/A"
        video_source = os.path.basename(args.video_result) if args.video_result else "直接 URL 输入"
        parts = concat_result["parts"]
        total_dur = concat_result["total_duration"]
        total_size = concat_result["total_size_mb"]

        log("")
        log("=" * 60)
        log("  ✅ 视频拼接上传完成")
        log("=" * 60)
        log("")
        log(f"  📁 项目目录:  {project_folder}")
        log(f"  📄 视频来源:  {video_source}")
        log(f"  ⏱️  总耗时:    {elapsed:.0f}s")
        log("")
        log("  ── 处理详情 ──")
        for p in parts:
            log(f"    片段 {p['index']}: {p['duration_s']:.1f}s / {p['size_mb']:.1f} MB")
        log(f"    ────────────────────")
        log(f"    合计:  {total_dur:.1f}s / {total_size:.1f} MB ({len(parts)} 个片段)")
        log("")
        log(f"  🔗 成片 URL:")
        log(f"  {tos_url}")
        log("")
        log(f"  [点击查看成片]({tos_url})")
        log("=" * 60)

        # stdout: TOS URL + markdown link (方便飞书直接点击)
        print(tos_url)
        print(f"[点击查看成片]({tos_url})")

    except Exception as e:
        elapsed = (datetime.now() - start_time).total_seconds()
        log("")
        log("=" * 60)
        log(f"  ❌ 失败 ({elapsed:.0f}s)")
        log(f"  错误: {e}")
        log("=" * 60)
        sys.exit(1)


if __name__ == "__main__":
    main()
