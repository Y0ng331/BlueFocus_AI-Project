"""
平台 API 调用适配层

将脚本中的直连 HTTP 调用替换为 call_tool() 平台接管模式。
call_tool() 是沙箱运行时自动注入的内置函数，不需要 import。

返回值格式:
  成功: {"code": 0, "data": <API 原始响应或 response_data_path 提取值>}
  失败: {"error": "错误信息"}
"""
import time
import json
import sys
import os

# ── 日志 ──
def _log(msg):
    print(msg, file=sys.stderr)


# ── 通用重试封装 ──
def _call_with_retry(api_code, body, max_retries=3, retry_wait=3, **kwargs):
    """调用 call_tool 并在失败时重试。返回 call_tool 的原始 result。"""
    for attempt in range(1, max_retries + 1):
        try:
            result = call_tool(api_code, body=body, **kwargs)
            if isinstance(result, dict) and "error" in result:
                raise RuntimeError(result["error"])
            return result
        except Exception as e:
            _log(f"  [{api_code}] 第 {attempt}/{max_retries} 次调用失败: {e}")
            if attempt < max_retries:
                time.sleep(retry_wait * attempt)
    raise RuntimeError(f"[{api_code}] 调用失败，已用尽 {max_retries} 次重试")


# ── LLM 对话 ──
def platform_llm_chat(system_prompt, user_prompt, model=None, temperature=0.7,
                      max_tokens=64000, response_format=None, max_retries=5):
    """调用 svad_llm_chat，返回 LLM 文本回复。"""
    body = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if model:
        body["model"] = model
    if response_format:
        body["response_format"] = response_format

    result = _call_with_retry("svad_llm_chat", body, max_retries=max_retries)
    # result = {"code": 0, "data": {"choices": [{"message": {"content": "..."}}]}}
    data = result.get("data", result) if isinstance(result, dict) else result
    if isinstance(data, dict) and "choices" in data:
        return data["choices"][0]["message"]["content"]
    # response_data_path 可能已经提取了 content
    if isinstance(data, str):
        return data
    raise RuntimeError(f"[svad_llm_chat] 意外的返回格式: {str(result)[:200]}")


# ── 视觉 LLM ──
def platform_llm_vision(image_url, prompt, model=None, max_tokens=64000, max_retries=3):
    """调用 svad_llm_vision，返回图片理解文本。"""
    body = {
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]}],
        "max_tokens": max_tokens,
    }
    if model:
        body["model"] = model

    result = _call_with_retry("svad_llm_vision", body, max_retries=max_retries)
    data = result.get("data", result) if isinstance(result, dict) else result
    if isinstance(data, dict) and "choices" in data:
        return data["choices"][0]["message"]["content"]
    if isinstance(data, str):
        return data
    raise RuntimeError(f"[svad_llm_vision] 意外的返回格式: {str(result)[:200]}")


# ── 图片生成（提交 + 轮询） ──
def platform_image_create(prompt, aspect="9:16", ref_images=None,
                          project_id=None, model=None,
                          poll_interval=5, poll_timeout=900, extended_timeout=2700):
    """调用 svad_image_create 提交 + svad_image_query 轮询，返回图片 URL 或空字符串。"""
    body = {
        "action": "diffusion",
        "aspect": aspect,
        "image_generation_numbers": 1,
        "prompt": prompt,
        "resolution_size": "1k",
        "watermark": False,
    }
    if project_id:
        body["project_id"] = project_id
    if model:
        body["model"] = model
    if ref_images:
        body["material_url_list"] = ref_images[:14]

    # 提交任务
    result = _call_with_retry("svad_image_create", body, max_retries=3)
    data = result.get("data", result) if isinstance(result, dict) else result
    # data 可能是 task_id（response_data_path 提取）或完整响应
    if isinstance(data, dict):
        task_id = str(data.get("base_task_id", data.get("data", {}).get("base_task_id", "")))
    else:
        task_id = str(data)
    if not task_id:
        _log(f"  图片任务创建失败: {result}")
        return ""
    _log(f"    图片任务已创建: {task_id}")

    # 轮询
    start = time.time()
    poll_count = 0
    query_body = {"task_ids": [int(task_id)]}
    if project_id:
        query_body["project_id"] = project_id

    while time.time() - start < poll_timeout:
        try:
            r = call_tool("svad_image_query", body=query_body)
            if isinstance(r, dict) and "error" in r:
                raise RuntimeError(r["error"])
        except Exception as e:
            _log(f"    [{task_id}] 轮询错误: {e}")
            time.sleep(poll_interval * 2)
            continue

        url = _extract_image_url(r, task_id)
        if url == "FAILED":
            return ""
        if url:
            return url

        poll_count += 1
        if poll_count % 12 == 0:
            _log(f"    [Poll] #{poll_count} task={task_id} ({int(time.time()-start)}s)")
        time.sleep(poll_interval)

    # 延长轮询
    _log(f"    任务 {task_id} 常规轮询超时，进入延长等待...")
    while time.time() - start < extended_timeout:
        time.sleep(30)
        try:
            r = call_tool("svad_image_query", body=query_body)
        except Exception:
            continue
        url = _extract_image_url(r, task_id)
        if url == "FAILED":
            return ""
        if url:
            return url

    _log(f"    任务 {task_id} 彻底超时")
    return ""


def _extract_image_url(result, task_id):
    """从图片查询结果中提取 URL。返回 URL / "FAILED" / None(继续轮询)。"""
    data = result.get("data", result) if isinstance(result, dict) else result
    # data 可能是列表（response_data_path = "data"）或完整响应
    items = data if isinstance(data, list) else [data] if isinstance(data, dict) else []

    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status", "")).upper()
        if status in ("FAIL", "FAILED", "ERROR"):
            err = item.get("err_msg", "unknown")
            _log(f"    任务 {task_id} 失败: {err}")
            return "FAILED"
        result_data = item.get("result", {})
        if isinstance(result_data, dict):
            images = result_data.get("images", [])
            if images:
                url = images[0].get("vlc_url") or images[0].get("url", "")
                if url:
                    return url
    return None


# ── MiniMax 中文语音 ──
def platform_tts_minimax(voice_desc, sample_text="", max_retries=3):
    """调用 svad_tts_minimax，返回 {"voice_id": ..., "audio_bytes": bytes} 或空 dict。"""
    if not sample_text or len(sample_text) < 10:
        sample_text = (
            "你好，我是一个角色配音演员。今天天气真好，阳光明媚，让我们一起来录制一段精彩的广告配音吧！"
            "这段文字需要足够长才能让语音生成系统正确分析我的声音特征和说话风格。"
            "希望这段配音能够完美地展现角色的性格、情感和独特的魅力，给观众留下深刻的印象。"
        )
    body = {
        "prompt": voice_desc[:500],
        "preview_text": sample_text[:500],
    }
    try:
        result = _call_with_retry("svad_tts_minimax", body, max_retries=max_retries)
    except Exception as e:
        _log(f"    MiniMax 调用失败: {e}")
        return {}

    data = result.get("data", result) if isinstance(result, dict) else result
    if not isinstance(data, dict):
        return {}

    base_resp = data.get("base_resp", {})
    if base_resp.get("status_code", 0) != 0:
        _log(f"    MiniMax 错误: {base_resp.get('status_msg', '')}")
        return {}

    voice_id = data.get("voice_id", "")
    trial_audio_hex = data.get("trial_audio", "")
    if not trial_audio_hex:
        return {}

    return {"voice_id": voice_id, "audio_bytes": bytes.fromhex(trial_audio_hex)}


# ── ElevenLabs 多语种语音 ──
def platform_tts_elevenlabs(voice_desc, sample_text="", max_retries=3):
    """调用 svad_tts_elevenlabs，返回 {"voice_id": ..., "audio_bytes": bytes} 或空 dict。"""
    if not sample_text or len(sample_text) < 100:
        sample_text = (
            "Hello, I am a professional voice actor for advertisements. "
            "Today is a beautiful day with bright sunshine. Let us record an amazing voice-over together! "
            "This text needs to be long enough for the voice generation system to properly analyze "
            "the voice characteristics, speaking style, and emotional range of the character."
        )
    body = {
        "voice_description": voice_desc[:500],
        "text": sample_text,
    }
    try:
        result = _call_with_retry("svad_tts_elevenlabs", body, max_retries=max_retries)
    except Exception as e:
        _log(f"    ElevenLabs 调用失败: {e}")
        return {}

    data = result.get("data", result) if isinstance(result, dict) else result
    if not isinstance(data, dict):
        return {}

    # data 可能是完整响应 {"previews": [...]} 或已提取的 previews[0]
    previews = data.get("previews", [data]) if "previews" in data or "generated_voice_id" in data else []
    if isinstance(previews, list) and previews:
        best = previews[0]
    elif "generated_voice_id" in data:
        best = data
    else:
        return {}

    import base64
    voice_id = best.get("generated_voice_id", "")
    audio_b64 = best.get("audio_base_64", "")
    if not audio_b64:
        return {}

    return {"voice_id": voice_id, "audio_bytes": base64.b64decode(audio_b64)}


# ── 即梦视频生成（提交 + 轮询） ──
def platform_video_create(prompt, duration, ratio, image_urls=None, audio_urls=None,
                          model=None, poll_interval=30, poll_timeout=2400):
    """调用 svad_video_create + svad_video_query，返回 video_url 或抛异常。"""
    body = {
        "prompt": prompt,
        "duration": str(duration),
        "resolution": "720p",
        "ratio": ratio,
        "framepersecond": "24",
        "watermark": False,
        "generate_audio": True,
        "tools_type": "",
        "return_last_frame": False,
    }
    if model:
        body["model_id"] = model
    if image_urls:
        body["image_urls"] = image_urls
    if audio_urls:
        body["audio_urls"] = audio_urls

    result = _call_with_retry("svad_video_create", body, max_retries=2)
    data = result.get("data", result) if isinstance(result, dict) else result
    task_id = data if isinstance(data, str) else (data.get("task_id", "") if isinstance(data, dict) else "")
    if not task_id:
        raise RuntimeError(f"视频任务创建失败: {result}")

    # 轮询
    start = time.time()
    while time.time() - start < poll_timeout:
        time.sleep(poll_interval)
        try:
            r = call_tool("svad_video_query", body={"task_id": task_id})
            if isinstance(r, dict) and "error" in r:
                raise RuntimeError(r["error"])
        except Exception as e:
            _log(f"    [{task_id}] 轮询错误: {e}")
            continue

        d = r.get("data", r) if isinstance(r, dict) else r
        if isinstance(d, dict):
            status = d.get("status", "")
            video_url = d.get("video_url", "")
            if status == "succeeded" and video_url:
                return video_url
            if status in ("failed", "error"):
                msg = d.get("msg", "unknown")
                raise RuntimeError(f"视频生成失败 [{task_id}]: {status} - {msg}")

    raise RuntimeError(f"视频生成超时 [{task_id}]: {poll_timeout}s")


# ── 火山人脸资产库 ──
def platform_face_group_create(name, group_type="AIGC"):
    """创建资产组，返回 group_id。"""
    body = {"vendor": "volcengine_visual", "name": name, "group_type": group_type}
    result = _call_with_retry("svad_face_group_create", body, max_retries=2)
    data = result.get("data", result) if isinstance(result, dict) else result
    group_id = data if isinstance(data, str) else (data.get("group_id", "") if isinstance(data, dict) else "")
    if not group_id:
        raise RuntimeError(f"创建资产组失败: {result}")
    return group_id


def platform_face_asset_upload(vendor_group_id, image_url, poll_interval=5, poll_timeout=300):
    """上传图片并轮询至 Active，返回 vendor_asset_id。"""
    body = {"vendor": "volcengine_visual", "vendor_group_id": vendor_group_id, "image_url": image_url}
    result = _call_with_retry("svad_face_asset_upload", body, max_retries=2)
    data = result.get("data", result) if isinstance(result, dict) else result
    vendor_asset_id = data if isinstance(data, str) else (data.get("vendor_asset_id", "") if isinstance(data, dict) else "")
    if not vendor_asset_id:
        raise RuntimeError(f"上传资产失败: {result}")

    # 轮询
    start = time.time()
    while time.time() - start < poll_timeout:
        time.sleep(poll_interval)
        try:
            r = call_tool("svad_face_asset_query", body={
                "vendor_asset_id": vendor_asset_id,
                "vendor": "volcengine_visual",
            })
            if isinstance(r, dict) and "error" in r:
                raise RuntimeError(r["error"])
        except Exception as e:
            _log(f"    [{vendor_asset_id}] 轮询错误: {e}")
            continue

        d = r.get("data", r) if isinstance(r, dict) else r
        status = d if isinstance(d, str) else (d.get("status", "") if isinstance(d, dict) else "")
        if status == "Active":
            return vendor_asset_id
        if status == "Failed":
            raise RuntimeError(f"资产处理失败: {vendor_asset_id}")

    raise RuntimeError(f"资产处理超时 [{vendor_asset_id}]: {poll_timeout}s")


# ══════════════════════════════════════════════════════════════════════════════
# 异步提交变体 — 仅提交任务并返回 task_id，不做轮询
# LLM Agent 拿到 task_id 后自行调用 MCP register_async_poll 注册后台轮询
# ══════════════════════════════════════════════════════════════════════════════

def platform_image_submit(prompt, aspect="9:16", ref_images=None,
                          project_id=None, model=None):
    """提交图片生成任务，立即返回 task_id。不做轮询。

    返回: {"task_id": "...", "query_api_code": "svad_image_query",
           "query_params": {...}, "completion_config": {...}}
    LLM 拿到后自行调用 register_async_poll 注册轮询。
    """
    body = {
        "action": "diffusion",
        "aspect": aspect,
        "image_generation_numbers": 1,
        "prompt": prompt,
        "resolution_size": "1k",
        "watermark": False,
    }
    if project_id:
        body["project_id"] = project_id
    if model:
        body["model"] = model
    if ref_images:
        body["material_url_list"] = ref_images[:14]

    result = _call_with_retry("svad_image_create", body, max_retries=3)
    data = result.get("data", result) if isinstance(result, dict) else result
    if isinstance(data, dict):
        task_id = str(data.get("base_task_id", data.get("data", {}).get("base_task_id", "")))
    else:
        task_id = str(data)
    if not task_id:
        raise RuntimeError(f"图片任务创建失败: {result}")
    _log(f"    图片任务已创建: {task_id}")

    query_params = {"task_ids": [int(task_id)]}
    if project_id:
        query_params["project_id"] = project_id

    return {
        "task_id": task_id,
        "query_api_code": "svad_image_query",
        "query_params": query_params,
        "completion_config": {"field": "data[0].status", "op": "in", "value": ["SUCCESS"]},
    }


def platform_video_submit(prompt, duration, ratio, image_urls=None, audio_urls=None,
                          model=None):
    """提交视频生成任务，立即返回 task_id。不做轮询。

    返回: {"task_id": "...", "query_api_code": "svad_video_query",
           "query_params": {...}, "completion_config": {...}}
    """
    body = {
        "prompt": prompt,
        "duration": str(duration),
        "resolution": "720p",
        "ratio": ratio,
        "framepersecond": "24",
        "watermark": False,
        "generate_audio": True,
        "tools_type": "",
        "return_last_frame": False,
    }
    if model:
        body["model_id"] = model
    if image_urls:
        body["image_urls"] = image_urls
    if audio_urls:
        body["audio_urls"] = audio_urls

    result = _call_with_retry("svad_video_create", body, max_retries=2)
    data = result.get("data", result) if isinstance(result, dict) else result
    task_id = data if isinstance(data, str) else (data.get("task_id", "") if isinstance(data, dict) else "")
    if not task_id:
        raise RuntimeError(f"视频任务创建失败: {result}")
    _log(f"    视频任务已创建: {task_id}")

    return {
        "task_id": task_id,
        "query_api_code": "svad_video_query",
        "query_params": {"task_id": task_id},
        "completion_config": {"field": "status", "op": "eq", "value": "succeeded"},
    }


def platform_face_asset_submit(vendor_group_id, image_url):
    """上传人脸资产，立即返回 vendor_asset_id。不做轮询。

    返回: {"vendor_asset_id": "...", "query_api_code": "svad_face_asset_query",
           "query_params": {...}, "completion_config": {...}}
    """
    body = {"vendor": "volcengine_visual", "vendor_group_id": vendor_group_id, "image_url": image_url}
    result = _call_with_retry("svad_face_asset_upload", body, max_retries=2)
    data = result.get("data", result) if isinstance(result, dict) else result
    vendor_asset_id = data if isinstance(data, str) else (data.get("vendor_asset_id", "") if isinstance(data, dict) else "")
    if not vendor_asset_id:
        raise RuntimeError(f"上传资产失败: {result}")
    _log(f"    资产已上传: {vendor_asset_id}")

    return {
        "vendor_asset_id": vendor_asset_id,
        "query_api_code": "svad_face_asset_query",
        "query_params": {"vendor_asset_id": vendor_asset_id, "vendor": "volcengine_visual"},
        "completion_config": {"field": "status", "op": "eq", "value": "Active"},
    }


# ── TOS 文件上传 ──
def platform_tos_upload(local_path, tos_key, max_retries=3):
    """调用 svad_tos_upload，返回 CDN URL 或空字符串。"""
    body = {"tos_key": tos_key, "local_path": local_path}
    try:
        result = _call_with_retry("svad_tos_upload", body, max_retries=max_retries)
        data = result.get("data", result) if isinstance(result, dict) else result
        if isinstance(data, dict):
            return data.get("cdn_url") or data.get("tos_url", "")
        return str(data) if data else ""
    except Exception as e:
        _log(f"    TOS 上传失败: {e}")
        return ""
