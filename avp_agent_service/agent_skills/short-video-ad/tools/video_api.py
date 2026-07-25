#!/usr/bin/env python3
"""
video_api.py -- Video generation API client, TOS upload, and audio handling.

Handles all communication with the Seedance / JiMeng video generation API,
TOS object storage uploads, and audio duration enforcement (trim + re-upload).
"""

import json
import os
import time
from datetime import datetime

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_video_create, platform_tos_upload

import state_manager
from state_manager import log, MAX_RETRY

# ── Constants ────────────────────────────────────────────────────────────────

VIDEO_MODEL = os.environ.get("VIDEO_PRODUCER_MODEL", os.environ.get("VIDEO_MODEL", ""))

MAX_AUDIO_DURATION = 15  # Seedance 2.0 r2v requires audio <= 15.2s, we trim to 15s

# ── TOS Upload（委托平台 API） ───────────────────────────────────────────────

def upload_to_tos(local_path: str, tos_key: str) -> str:
    """Upload file to TOS via platform API. Returns CDN URL or empty string."""
    return platform_tos_upload(local_path, tos_key, max_retries=MAX_RETRY + 1)


# ── Audio Handling ───────────────────────────────────────────────────────────

def trim_audio_if_needed(audio_url: str, max_seconds: float = MAX_AUDIO_DURATION) -> str:
    """检查远程音频时长，如果超过 max_seconds 则用 ffmpeg 截取前 N 秒，
    上传到 TOS 返回新的 CDN URL。否则原样返回。"""
    import subprocess
    import tempfile

    try:
        tmp_in = _download_audio(audio_url)
        duration = _probe_duration(tmp_in)

        # 不超限则直接返回
        if duration <= max_seconds + 0.5:
            os.remove(tmp_in)
            return audio_url

        log(f"  Audio too long ({duration:.1f}s > {max_seconds:.1f}s), trimming...")
        trimmed_url = _trim_and_upload(tmp_in, max_seconds)
        return trimmed_url if trimmed_url else audio_url

    except Exception as e:
        log(f"  Audio trim error: {e}, using original URL")
        return audio_url


def _download_audio(audio_url: str) -> str:
    """下载远程音频到临时文件，返回本地路径。"""
    import tempfile
    import urllib.request
    from urllib.parse import quote, urlparse, urlunparse
    f = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    tmp_in = f.name
    f.close()
    parsed = urlparse(audio_url)
    encoded_path = quote(parsed.path, safe='/:@!$&\'()*+,;=')
    encoded_url = urlunparse(parsed._replace(path=encoded_path))
    urllib.request.urlretrieve(encoded_url, tmp_in)
    return tmp_in


def _probe_duration(local_path: str) -> float:
    """获取本地音频文件的时长（秒）。ffprobe 失败时用文件大小粗估。"""
    import subprocess
    duration = None
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", local_path],
            capture_output=True, text=True, timeout=10
        )
        if probe.returncode == 0 and probe.stdout.strip():
            duration = float(probe.stdout.strip())
    except Exception:
        pass

    if duration is None:
        file_size = os.path.getsize(local_path)
        duration = file_size / 16000
        log(f"  Audio duration estimated: ~{duration:.1f}s (ffprobe unavailable)")
    else:
        log(f"  Audio duration: {duration:.1f}s")

    return duration


def _trim_and_upload(tmp_in: str, max_seconds: float) -> str | None:
    """用 ffmpeg 截取前 max_seconds 秒，上传 TOS，清理临时文件。成功返回 CDN URL，失败返回 None。"""
    import subprocess
    import tempfile
    import uuid
    voice_dir = os.path.join(state_manager._project_dir, "asset", "voice") if state_manager._project_dir else tempfile.gettempdir()
    os.makedirs(voice_dir, exist_ok=True)
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_suffix = uuid.uuid4().hex[:8]  # 避免多线程并发时文件名冲突
    tmp_out = os.path.join(voice_dir, f"trimmed_{ts_str}_{unique_suffix}.mp3")
    result = subprocess.run(
        ["ffmpeg", "-y", "-i", tmp_in, "-t", str(max_seconds),
         "-acodec", "copy", tmp_out],
        capture_output=True, timeout=30
    )
    os.remove(tmp_in)

    if result.returncode != 0 or not os.path.exists(tmp_out) or os.path.getsize(tmp_out) == 0:
        log(f"  ffmpeg trim failed (code={result.returncode}), using original URL")
        if os.path.exists(tmp_out):
            os.remove(tmp_out)
        return None

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    tos_key = f"asset-generator/voices/trimmed_{ts}_{os.path.basename(tmp_out)}"
    trimmed_url = upload_to_tos(tmp_out, tos_key)
    os.remove(tmp_out)

    if trimmed_url:
        log(f"  Trimmed audio uploaded: {trimmed_url}")
        return trimmed_url
    else:
        log(f"  TOS upload failed, using original URL")
        return None


def enforce_audio_budget(audio_urls: list[str], budget: float = 15.0) -> list[str]:
    """确保一组音频的总时长不超过 budget 秒。

    策略：
    1. 先下载所有音频并探测时长
    2. 如果总时长 <= budget，全部原样返回
    3. 如果总时长 > budget，每个音频的上限 = budget / n
       超过上限的音频进行截断 + 上传 TOS + 替换 URL
    """
    if not audio_urls:
        return audio_urls

    n = len(audio_urls)
    per_limit = budget / n

    # 1. 下载并探测所有音频时长
    infos = []  # list of (url, local_path, duration)
    for url in audio_urls:
        try:
            local_path = _download_audio(url)
            duration = _probe_duration(local_path)
            infos.append((url, local_path, duration))
        except Exception as e:
            log(f"  Audio download/probe error for {url}: {e}, keeping original")
            infos.append((url, None, 0.0))

    total_duration = sum(d for _, _, d in infos)
    log(f"  Audio budget check: {n} audios, total={total_duration:.1f}s, budget={budget}s, per_limit={per_limit:.1f}s")

    # 2. 总时长不超限，全部清理并原样返回
    if total_duration <= budget + 0.5:
        for _, local_path, _ in infos:
            if local_path and os.path.exists(local_path):
                os.remove(local_path)
        return audio_urls

    # 3. 总时长超限，逐个检查并截断
    log(f"  Total audio too long ({total_duration:.1f}s > {budget}s), trimming each to <={per_limit:.1f}s")
    result_urls = []
    for url, local_path, duration in infos:
        if local_path is None:
            result_urls.append(url)
            continue

        if duration <= per_limit + 0.3:
            # 不需要截断
            os.remove(local_path)
            result_urls.append(url)
        else:
            # 需要截断
            log(f"  Trimming audio ({duration:.1f}s -> {per_limit:.1f}s): {url[:60]}...")
            trimmed_url = _trim_and_upload(local_path, per_limit)
            result_urls.append(trimmed_url if trimmed_url else url)

    return result_urls


# ── Video Task Creation & Polling（委托平台 API） ───────────────────────────

def create_video_task(prompt: str, image_urls: list, audio_urls: list,
                      ratio: str = "9:16", duration: int = -1,
                      audio_cache: dict = None) -> str:
    """创建视频生成任务并轮询至完成，返回 video_url。

    audio_cache: optional {原URL: 裁剪后URL} 缓存，已预处理的音频直接替换，跳过 enforce_audio_budget。
    """

    # 截取过长的音频（Seedance 2.0 要求所有音频总时长 <= 15.2s）
    if audio_urls:
        if audio_cache:
            audio_urls = [audio_cache.get(u, u) for u in audio_urls]
        else:
            audio_urls = enforce_audio_budget(audio_urls, budget=15.0)

    # 通过平台 API 提交任务并轮询（platform_video_create 内部处理重试和轮询）
    video_url = platform_video_create(
        prompt=prompt,
        duration=int(duration),
        ratio=ratio,
        image_urls=image_urls or None,
        audio_urls=audio_urls or None,
        model=VIDEO_MODEL or None,
    )
    return video_url
