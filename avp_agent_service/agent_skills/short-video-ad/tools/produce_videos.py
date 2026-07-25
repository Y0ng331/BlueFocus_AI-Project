#!/usr/bin/env python3
"""
短视频广告视频生产脚本

根据分镜脚本 + 蓝图，并发为每个 scene 生成 AI 视频：
1. 从蓝图提取参考资产 URL
2. 调用 LLM 为每个 scene 生成视频提示词（prompt_task）
3. 调用即梦/Seedance 2.0 API 生成视频（video_task）
4. 回填蓝图并保存结果

用法：
  python3 produce_videos.py --storyboard <storyboard.json> [--blueprint <blueprint.json>] [--scenes 1,3,5]
"""

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

# Ensure sibling modules are importable when running as a script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from state_manager import (
    log, init_state, flush_state, update_task, init_log_file,
    backfill_blueprint, resolve_blueprint_path,
    _state, _state_lock, _state_path,
)
import state_manager  # for state_manager._project_dir access
from video_api import create_video_task, VIDEO_MODEL
from asset_collector import extract_assets_from_blueprint, collect_scene_assets
from llm_prompt import (
    call_llm, _save_llm_interaction_log,
    PROMPT_SYSTEM, build_user_prompt_for_scene,
)

# md_exporter — 生成视频结果 MD 文档
_PIPELINE_SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "short-video-ad-e2e-pipeline", "scripts")
sys.path.insert(0, _PIPELINE_SCRIPTS)

# ── Constants ────────────────────────────────────────────────────────────────

THREAD_WORKERS = 5     # max concurrent scene processing threads


# ── Video Gen Log ───────────────────────────────────────────────────────────

def _save_video_gen_log(scene_number: int, video_prompt: str,
                        image_urls: list, audio_urls: list,
                        ratio: str, duration: int,
                        task_id: str = "", video_url: str = "",
                        error: str = "", poll_count: int = 0,
                        duration_ms: int = 0, status: str = "success"):
    """Save video generation API call log using unified AI call log schema."""
    try:
        log_dir = os.path.join(state_manager._project_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        run_id = state_manager._run_id
        step = f"scene{scene_number}_video_gen"
        filename = f"{run_id}_{step}.json"
        log_path = os.path.join(log_dir, filename)
        log_data = {
            "run_id": run_id,
            "skill": "video-producer",
            "step": step,
            "scene_number": scene_number,
            "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "model": VIDEO_MODEL,
            "call_type": "video_gen",
            "input": {
                "prompt": video_prompt,
                "image_urls": image_urls or [],
                "audio_urls": audio_urls or [],
                "ratio": ratio,
                "duration": duration,
            },
            "output": {
                "task_id": task_id,
                "video_url": video_url,
                "error": error,
                "poll_count": poll_count,
            },
            "duration_ms": duration_ms,
            "status": status,
        }
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2)
        state_manager.register_log_file(filename)
        log(f"[scene/{scene_number}] Video gen log saved: {filename}")
    except Exception as e:
        log(f"[scene/{scene_number}] Warning: failed to save video gen log: {e}")


# ── Config Check ─────────────────────────────────────────────────────────────

def check_config():
    """平台模式下凭证由 cc_agent_api_registry 管理，此处仅做基本检查。"""
    pass


# ── LLM JSON Output Parsing ──────────────────────────────────────────────────

def _parse_llm_json(text: str) -> dict | None:
    """从 LLM 返回文本中解析 JSON，提取 video_prompt / used_images / used_audios。

    Returns dict with keys video_prompt, used_images, used_audios, or None if parsing fails.
    """
    import re
    raw = text.strip()
    for attempt_text in [raw, None]:
        if attempt_text is None:
            # fallback: 尝试从 markdown 代码块中提取
            m = re.search(r'```(?:json)?\s*\n?(.*?)\n?\s*```', raw, re.DOTALL)
            if not m:
                break
            attempt_text = m.group(1).strip()
        try:
            obj = json.loads(attempt_text)
            if isinstance(obj, dict) and "video_prompt" in obj:
                return {
                    "video_prompt": str(obj["video_prompt"]),
                    "used_images": [int(x) for x in obj.get("used_images", [])],
                    "used_audios": [int(x) for x in obj.get("used_audios", [])],
                }
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    return None


# ── Core: Process One Scene (prompt + video, chained) ────────────────────────

def process_scene(scene: dict, meta: dict, assets: dict, ratio: str,
                  forced_duration: int = None,
                  override_images: list = None,
                  override_audios: list = None,
                  total_scenes: int = 0,
                  custom_prompt: str = None,
                  based_on_assets: list = None,
                  audio_cache: dict = None):
    """Full pipeline for one scene: generate prompt -> generate video.

    Each scene = 2 sub-tasks (prompt_task + video_task).

    override_images: optional list of image URLs to replace collected images.
    override_audios: optional list of audio URLs to replace collected audios.
    custom_prompt: if provided, skip LLM and use this prompt directly (from --scene-overrides).
    based_on_assets: if provided, use these reference_assets directly instead of collecting from blueprint.
    audio_cache: optional {原URL: 裁剪后URL} dict for pre-processed audio trimming.
    """
    scene_number = scene.get("scene_number", 0)
    scene_theme = scene.get("scene_topic", "")
    scene_key = f"scene_{scene_number}"
    scene_start_time = time.time()

    # ── Collect reference assets ──
    if based_on_assets is not None:
        # Use pre-loaded reference_assets from based-on file (user may have edited them)
        reference_assets = based_on_assets
        image_urls = [a["url"] for a in reference_assets if a.get("type") == "image"]
        audio_urls = [a["url"] for a in reference_assets if a.get("type") == "audio"]
        asset_desc = []
        for i, a in enumerate(reference_assets):
            if a.get("type") == "image":
                asset_desc.append(f"图片{i+1}: {a.get('category', '?')}「{a.get('name', '?')}」的参考图")
            elif a.get("type") == "audio":
                asset_desc.append(f"音频{len([x for x in reference_assets[:i+1] if x.get('type')=='audio'])}: {a.get('category', '?')}「{a.get('name', '?')}」的参考音色")
        log(f"[scene/{scene_number}] Using reference_assets from based-on file ({len(image_urls)} images, {len(audio_urls)} audios)")
    else:
        image_urls, audio_urls, asset_desc, reference_assets = collect_scene_assets(scene, assets)

    # ── Apply asset overrides if provided ──
    if override_images is not None:
        image_urls = override_images
        # Rebuild reference_assets for images
        reference_assets = [a for a in reference_assets if a["type"] != "image"]
        for i, url in enumerate(override_images):
            reference_assets.insert(i, {"type": "image", "category": "override", "name": f"用户指定图片_{i+1}", "url": url})
        # Rebuild asset_desc for images
        asset_desc = [d for d in asset_desc if not d.startswith("图片")]
        for i, url in enumerate(override_images):
            asset_desc.insert(i, f"图片{i+1}: 用户指定图片_{i+1}")

    if override_audios is not None:
        audio_urls = override_audios
        reference_assets = [a for a in reference_assets if a["type"] != "audio"]
        for i, url in enumerate(override_audios):
            reference_assets.append({"type": "audio", "category": "override", "name": f"用户指定音频_{i+1}", "url": url})
        asset_desc = [d for d in asset_desc if not d.startswith("音频")]
        for i, url in enumerate(override_audios):
            asset_desc.append(f"音频{i+1}: 用户指定音频_{i+1}")

    # Initialize scene entry with metadata
    with _state_lock:
        _state["scenes"][scene_key] = {
            "scene_number": scene_number,
            "scene_topic": scene_theme,
            "reference_assets": reference_assets,
        }
    flush_state()

    log(f"[scene/{scene_number}] {scene_theme} | images: {len(image_urls)}, audios: {len(audio_urls)}")
    for desc in asset_desc:
        log(f"  {desc}")

    # ── Phase 1: prompt_task -- LLM 生成视频提示词 ──
    prompt_start = time.time()
    if custom_prompt:
        # 用户通过 --scene-overrides 直接提供了自定义 prompt，跳过 LLM
        prompt_text = custom_prompt
        update_task(scene_key, "prompt_task", {
            "status": "success",
            "prompt": prompt_text,
            "source": "custom_override",
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[scene/{scene_number}] Using custom prompt from --scene-overrides ({len(prompt_text)} chars)")
    else:
        # LLM 生成 prompt
        log(f"[scene/{scene_number}] Generating video prompt...")
        update_task(scene_key, "prompt_task", {
            "status": "running",
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

        try:
            user_prompt = build_user_prompt_for_scene(scene, meta, asset_desc, total_scenes)

            prompt_text = call_llm(PROMPT_SYSTEM, user_prompt)
            prompt_text = prompt_text.strip()
            llm_duration_ms = int((time.time() - prompt_start) * 1000)

            # 记录 LLM 交互日志（保存原始返回，含 JSON 结构）
            _save_llm_interaction_log(scene_number, PROMPT_SYSTEM, user_prompt, prompt_text,
                                     duration_ms=llm_duration_ms, status="success")

            # 解析 LLM 返回的 JSON，提取 video_prompt 和选中的资产
            parsed = _parse_llm_json(prompt_text)
            if not parsed:
                log(f"[scene/{scene_number}] LLM output not valid JSON, retrying once...")
                prompt_text = call_llm(PROMPT_SYSTEM, user_prompt)
                prompt_text = prompt_text.strip()
                llm_duration_ms = int((time.time() - prompt_start) * 1000)
                _save_llm_interaction_log(scene_number, PROMPT_SYSTEM, user_prompt, prompt_text,
                                         duration_ms=llm_duration_ms, status="retry")
                parsed = _parse_llm_json(prompt_text)

            if parsed:
                prompt_text = parsed["video_prompt"]

                # LLM 已用连续编号，直接按 used_images/used_audios 索引取 URL
                all_img = image_urls
                all_aud = audio_urls
                image_urls = [all_img[i - 1] for i in parsed["used_images"] if 1 <= i <= len(all_img)]
                audio_urls = [all_aud[i - 1] for i in parsed["used_audios"] if 1 <= i <= len(all_aud)]

                # 过滤 reference_assets（按原始索引提取，保持 used 顺序）
                img_assets = [a for a in reference_assets if a.get("type") == "image"]
                aud_assets = [a for a in reference_assets if a.get("type") == "audio"]
                reference_assets = (
                    [img_assets[i - 1] for i in parsed["used_images"] if 1 <= i <= len(img_assets)]
                    + [aud_assets[i - 1] for i in parsed["used_audios"] if 1 <= i <= len(aud_assets)]
                )

                log(f"[scene/{scene_number}] Asset selected by LLM: {len(image_urls)}/{len(all_img)} images, {len(audio_urls)}/{len(all_aud)} audios")
                with _state_lock:
                    _state["scenes"][scene_key]["reference_assets"] = reference_assets
                flush_state()
            else:
                log(f"[scene/{scene_number}] WARNING: LLM retry also failed, using all assets as fallback")

            update_task(scene_key, "prompt_task", {
                "status": "success",
                "prompt": prompt_text,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[scene/{scene_number}] Prompt ready ({len(prompt_text)} chars)")
        except Exception as e:
            llm_duration_ms = int((time.time() - prompt_start) * 1000)
            _save_llm_interaction_log(scene_number, PROMPT_SYSTEM, user_prompt, str(e),
                                     duration_ms=llm_duration_ms, status="failed")
            update_task(scene_key, "prompt_task", {
                "status": "failed",
                "error": str(e),
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            update_task(scene_key, "video_task", {
                "status": "failed",
                "error": "prompt generation failed",
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[scene/{scene_number}] Prompt FAILED: {e}")
            prompt_elapsed = time.time() - prompt_start
            log(f"[scene/{scene_number}] Done in {time.time() - scene_start_time:.0f}s (prompt: {prompt_elapsed:.0f}s, video: skipped)")
            return

    prompt_elapsed = time.time() - prompt_start

    # ── Phase 2: video_task -- 调用即梦 API 生成视频 ──
    # 硬拼接后缀约束
    PROMPT_SUFFIX = "\n无字幕，无背景音乐"
    video_prompt = prompt_text + PROMPT_SUFFIX
    # Calculate duration
    if forced_duration:
        raw_duration = forced_duration
        duration = max(4, min(raw_duration, 15))  # clamp to [4, 15]
        if duration != raw_duration:
            log(f"[scene/{scene_number}] WARNING: forced duration clamped: {raw_duration}s → {duration}s (API limit: 4-15s)")
    else:
        raw_duration = int(round(sum(shot.get("duration_seconds", 3) for shot in scene.get("shots", []))))
        duration = max(4, min(raw_duration, 15))  # clamp to [4, 15]
        if duration != raw_duration:
            log(f"[scene/{scene_number}] WARNING: duration clamped: {raw_duration}s → {duration}s (API limit: 4-15s)")

    log(f"[scene/{scene_number}] Creating video task ({duration}s, {ratio})...")
    update_task(scene_key, "video_task", {
        "status": "running",
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "duration": duration,
    })

    video_gen_start = time.time()
    task_id = ""
    try:
        video_url = create_video_task(
            prompt=video_prompt,
            image_urls=image_urls if image_urls else None,
            audio_urls=audio_urls if audio_urls else None,
            ratio=ratio,
            duration=duration,
            audio_cache=audio_cache,
        )
        log(f"[scene/{scene_number}] Video task completed")

        update_task(scene_key, "video_task", {"task_id": "platform_managed"})

        video_gen_duration_ms = int((time.time() - video_gen_start) * 1000)

        update_task(scene_key, "video_task", {
            "status": "success",
            "video_url": video_url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[scene/{scene_number}] Video ready: {video_url[:80]}")

        _save_video_gen_log(
            scene_number=scene_number, video_prompt=video_prompt,
            image_urls=image_urls, audio_urls=audio_urls,
            ratio=ratio, duration=duration,
            task_id=task_id, video_url=video_url,
            duration_ms=video_gen_duration_ms, status="success",
        )

    except Exception as e:
        video_gen_duration_ms = int((time.time() - video_gen_start) * 1000)
        update_task(scene_key, "video_task", {
            "status": "failed",
            "error": str(e),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[scene/{scene_number}] Video FAILED: {e}")

        _save_video_gen_log(
            scene_number=scene_number, video_prompt=video_prompt,
            image_urls=image_urls, audio_urls=audio_urls,
            ratio=ratio, duration=duration,
            task_id=task_id, error=str(e),
            duration_ms=video_gen_duration_ms, status="failed",
        )

    video_elapsed = time.time() - prompt_start - prompt_elapsed
    total_elapsed = time.time() - scene_start_time
    log(f"[scene/{scene_number}] Done in {total_elapsed:.0f}s (prompt: {prompt_elapsed:.0f}s, video: {video_elapsed:.0f}s)")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="短视频广告视频生产")
    parser.add_argument("--storyboard", required=True, help="分镜脚本 JSON 路径")
    parser.add_argument("--blueprint", default=None, help="蓝图 JSON 路径（默认从脚本 video_overview 读取）")
    parser.add_argument("--scenes", default=None, help="指定 scene 编号（逗号分隔，如 1,3,5）")
    parser.add_argument("--duration", type=int, default=None, help="视频时长（秒），默认根据 scene shots 计算")
    parser.add_argument("--ratio", default=None, help="宽高比（默认从蓝图读取）")

    parser.add_argument("--based-on", dest="based_on", default=None,
                        help="手动指定基准结果文件路径（配合 --scene-overrides 使用，默认自动取蓝图中最新的 state_file）")
    parser.add_argument("--override-images", dest="override_images", nargs="+", default=None,
                        help="覆盖参考图片 URL 列表（替换自动收集的参考图，配合 --scene-overrides 使用）")
    parser.add_argument("--override-audios", dest="override_audios", nargs="+", default=None,
                        help="覆盖参考音频 URL 列表（替换自动收集的参考音频，配合 --scene-overrides 使用）")
    parser.add_argument("--scene-overrides", dest="scene_overrides", default=None,
                        help="按 scene 指定自定义 prompt/duration 的 JSON 文件路径或内联 JSON 字符串。"
                             "格式: {\"2\": {\"prompt\": \"...\", \"duration\": 10}, \"3\": {\"duration\": 7}}。"
                             "指定了 prompt 的 scene 跳过 LLM 直接用；指定了 duration 的覆盖自动计算值。"
                             "未在 overrides 中出现的 scene 从最新 generated_videos state_file 中复制。")
    args = parser.parse_args()

    check_config()

    # 1. 读取分镜脚本
    if not os.path.exists(args.storyboard):
        log(f"ERROR: 分镜脚本不存在: {args.storyboard}")
        sys.exit(1)

    with open(args.storyboard, "r", encoding="utf-8") as f:
        storyboard = json.load(f)

    # Unwrap nested storyboard if needed
    if "storyboard" in storyboard and isinstance(storyboard["storyboard"], dict):
        storyboard = storyboard["storyboard"]

    meta = storyboard.get("video_overview", {})
    all_scenes = storyboard.get("scenes", [])
    product_name = meta.get("product_name", "unknown")

    # 2. 定位蓝图
    try:
        blueprint_path = resolve_blueprint_path(meta, args.blueprint)
    except FileNotFoundError as e:
        log(f"ERROR: {e}")
        sys.exit(1)

    with open(blueprint_path, "r", encoding="utf-8") as f:
        blueprint_data = json.load(f)

    # 3. 提取参考资产
    assets = extract_assets_from_blueprint(blueprint_data)

    # 4. 确定宽高比
    ratio = args.ratio
    if not ratio:
        bp = blueprint_data.get("blueprint", blueprint_data)
        ratio = bp.get("video_params", {}).get("aspect_ratio", "9:16")

    # 5. Parse --scene-overrides if provided
    scene_overrides = {}  # {scene_number(int): {"prompt": ..., "duration": ...}}
    if args.scene_overrides:
        so_raw = args.scene_overrides.strip()
        if os.path.isfile(so_raw):
            with open(so_raw, "r", encoding="utf-8") as f:
                scene_overrides = json.load(f)
        else:
            scene_overrides = json.loads(so_raw)
        # Normalize keys to int
        scene_overrides = {int(k): v for k, v in scene_overrides.items()}

    # 6. Determine run mode: scene-overrides vs full run
    is_scene_override_mode = bool(scene_overrides)

    if is_scene_override_mode:
        # ── Scene-overrides mode ──
        # Resolve based-on: prefer --based-on arg, fallback to blueprint's latest state_file
        based_on_path = args.based_on
        if based_on_path:
            if not os.path.exists(based_on_path):
                log(f"ERROR: --based-on 文件不存在: {based_on_path}")
                sys.exit(1)
        else:
            bp_inner = blueprint_data.get("blueprint", blueprint_data)
            gen_videos = bp_inner.get("generated_videos", [])
            if not gen_videos:
                log("ERROR: --scene-overrides 模式需要已有的 generated_videos 记录（或手动传 --based-on）")
                sys.exit(1)
            # Find latest existing state_file
            for entry in reversed(gen_videos):
                candidate = entry.get("state_file", "")
                if candidate and os.path.exists(candidate):
                    based_on_path = candidate
                    break
            if not based_on_path:
                log("ERROR: 蓝图 generated_videos 中没有可用的 state_file")
                sys.exit(1)

        rerun_scene_numbers = set(scene_overrides.keys())
        rerun_scene_keys = {f"scene_{n}" for n in rerun_scene_numbers}

        # Determine scenes to actually execute from storyboard
        scenes_to_run = [s for s in all_scenes if s.get("scene_number") in rerun_scene_numbers]
        if not scenes_to_run:
            log(f"ERROR: 分镜脚本中不存在 scene {rerun_scene_numbers}")
            sys.exit(1)

        # Init state: copy from previous, reset target scenes
        state_path = init_state(
            args.storyboard, blueprint_path, product_name,
            scene_names={},
            based_on_path=based_on_path,
            rerun_scene_keys=rerun_scene_keys,
        )

        log(f"Mode: SCENE-OVERRIDES (based on {os.path.basename(based_on_path)})")
        log(f"Override scenes: {sorted(rerun_scene_numbers)}")
        for sn, ov in sorted(scene_overrides.items()):
            has_prompt = "prompt" in ov
            has_dur = "duration" in ov
            log(f"  scene_{sn}: custom_prompt={'yes' if has_prompt else 'no'}, custom_duration={ov.get('duration', 'auto')}")
        carried = len(_state["scenes"]) - len(rerun_scene_keys)
        log(f"Carried over: {carried} scenes, Rerunning: {len(scenes_to_run)} scenes")

    else:
        # ── Full run mode ──
        target_scenes_filter = None
        if args.scenes:
            target_scenes_filter = set(int(s.strip()) for s in args.scenes.split(","))

        scenes_to_run = []
        for scene in all_scenes:
            sn = scene.get("scene_number", 0)
            if target_scenes_filter and sn not in target_scenes_filter:
                continue
            scenes_to_run.append(scene)

        if not scenes_to_run:
            log("No scenes to process. Check --scenes filter or storyboard content.")
            sys.exit(1)

        scene_names = {f"scene_{s['scene_number']}": s.get("scene_topic", "")
                       for s in scenes_to_run}
        state_path = init_state(args.storyboard, blueprint_path, product_name, scene_names)

        log(f"Mode: FULL RUN")

    # Init log file in project directory
    init_log_file(state_manager._project_dir)

    log(f"Product: {product_name}")
    log(f"Blueprint: {blueprint_path}")
    log(f"Storyboard: {args.storyboard}")
    log(f"Ratio: {ratio}")
    log(f"State file: {state_path}")
    log(f"Total tasks: {_state['total_tasks']} ({_state['completed_tasks']} already done)")
    log(f"Scenes to run: {len(scenes_to_run)}")
    log(f"Product images: {len(assets['product_images'])}")
    log(f"Character images: {list(assets['character_images'].keys())}")
    log(f"Scene images: {list(assets['scene_images'].keys())}")
    log(f"Voice audios: {list(assets['voice_audios'].keys())}")
    log("")

    # 7. Pre-load based-on data for scene-overrides mode (assets, prompt, duration)
    based_on_ref_assets = {}  # {scene_number(int): list of reference_assets}
    based_on_prompts = {}     # {scene_number(int): str}
    based_on_durations = {}   # {scene_number(int): int}
    if is_scene_override_mode and based_on_path:
        try:
            with open(based_on_path, "r", encoding="utf-8") as f:
                prev_data = json.load(f)
            for sk, sv in prev_data.get("scenes", {}).items():
                try:
                    sn = int(sk.split("_")[1])
                except (IndexError, ValueError):
                    continue
                ref = sv.get("reference_assets", [])
                if ref:
                    based_on_ref_assets[sn] = ref
                prev_prompt = sv.get("prompt_task", {}).get("prompt")
                if prev_prompt:
                    based_on_prompts[sn] = prev_prompt
                prev_dur = sv.get("video_task", {}).get("duration")
                if prev_dur is not None:
                    based_on_durations[sn] = int(prev_dur)
            if based_on_ref_assets:
                log(f"Loaded based-on data for scenes: {sorted(based_on_ref_assets.keys())} (assets/prompt/duration)")
        except Exception as e:
            log(f"WARNING: Failed to load based-on data: {e}")

    # 8. Pre-process audio: deduplicate trim across all scenes
    from video_api import enforce_audio_budget
    all_audio_urls = set()
    for v in assets.get("voice_audios", {}).values():
        if v:
            all_audio_urls.add(v)
    audio_cache = {}  # {原URL: 裁剪后URL}
    if all_audio_urls:
        log(f"Pre-processing {len(all_audio_urls)} unique audio(s)...")
        unique_list = list(all_audio_urls)
        trimmed_list = enforce_audio_budget(unique_list, budget=15.0)
        for orig, trimmed in zip(unique_list, trimmed_list):
            if orig != trimmed:
                audio_cache[orig] = trimmed
        if audio_cache:
            log(f"Audio cache built: {len(audio_cache)} audio(s) trimmed")
        else:
            log(f"Audio cache: no trimming needed")

    # 9. Execute concurrently (only scenes_to_run)
    run_start_time = time.time()
    futures = []
    with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as pool:
        for scene in scenes_to_run:
            sn = scene.get("scene_number", 0)
            # Per-scene overrides from --scene-overrides
            per_scene_ov = scene_overrides.get(sn, {})
            custom_prompt = per_scene_ov.get("prompt", None)
            per_scene_duration = per_scene_ov.get("duration", None)

            # In scene-overrides mode: fallback to based-on file values
            if is_scene_override_mode:
                if custom_prompt is None and sn in based_on_prompts:
                    custom_prompt = based_on_prompts[sn]
                if per_scene_duration is None and sn in based_on_durations:
                    per_scene_duration = based_on_durations[sn]

            # forced_duration: per-scene override / based-on > global --duration > None
            effective_duration = per_scene_duration if per_scene_duration is not None else args.duration

            # In scene-overrides mode: overrides 中的 reference_assets 优先，否则用 based-on 文件中的
            override_ref_assets = per_scene_ov.get("reference_assets", None)
            if override_ref_assets is not None:
                scene_based_on_assets = override_ref_assets
            else:
                scene_based_on_assets = based_on_ref_assets.get(sn) if is_scene_override_mode else None

            futures.append(pool.submit(
                process_scene, scene, meta, assets, ratio, effective_duration,
                override_images=args.override_images,
                override_audios=args.override_audios,
                total_scenes=len(all_scenes),
                custom_prompt=custom_prompt,
                based_on_assets=scene_based_on_assets,
                audio_cache=audio_cache,
            ))

        for f in as_completed(futures):
            try:
                f.result()
            except Exception as e:
                log(f"Unexpected error in worker: {e}")

    # 9. Finalize state
    with _state_lock:
        _state["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Check ALL scenes (including carried-over) for final status
        all_statuses = []
        for _, item in _state["scenes"].items():
            for phase in ("prompt_task", "video_task"):
                s = item.get(phase, {}).get("status", "unknown")
                all_statuses.append(s)

        if all(s == "success" for s in all_statuses):
            _state["status"] = "completed"
        elif any(s == "success" for s in all_statuses):
            _state["status"] = "partial_failed"
        else:
            _state["status"] = "failed"
    flush_state()

    # 9. Summary
    log("")
    log(f"{'='*60}")
    total_elapsed = time.time() - run_start_time
    log(f"RESULT: {_state['completed_tasks']}/{_state['total_tasks']} tasks done — {_state['status']} ({total_elapsed:.0f}s)")
    log(f"{'='*60}")

    # 10. Backfill blueprint (only when ALL scenes succeed)
    if _state["status"] == "completed":
        backfill_blueprint(blueprint_path)
    elif _state["status"] == "partial_failed":
        log("Skipping blueprint backfill — not all scenes succeeded. Use --scene-overrides to retry failed scenes.")

    # ── 生成视频结果 MD ──
    if _state["status"] in ("completed", "partial_failed"):
        try:
            from md_exporter import export_video_result_md
            export_video_result_md(state_path)
        except Exception as e:
            log(f"[Warn] 视频结果.md 生成失败: {e}")

    # stdout: print state file path
    print(state_path)

    if _state["status"] == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
