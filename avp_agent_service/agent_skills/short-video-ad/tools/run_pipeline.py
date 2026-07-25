#!/usr/bin/env python3
"""
短视频广告端到端流水线

串联 Blueprint → Asset → Storyboard → Video → FFmpeg Concat → TOS Upload，一键出片。

用法：
  echo '<input_json>' | python3 run_pipeline.py [--product-image URL]
  python3 run_pipeline.py --skip-to assets --blueprint <path>
  python3 run_pipeline.py --skip-to storyboard --blueprint <path>
  python3 run_pipeline.py --skip-to video --blueprint <path> --storyboard <path>
  python3 run_pipeline.py --skip-to concat --video-result <path> [--blueprint <path>]
  python3 run_pipeline.py --skip-to concat --video-result <path> [--blueprint <path>]
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime

# ── Paths ────────────────────────────────────────────────────────────────────

SKILL_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(SKILL_BASE, "tools")

BLUEPRINT_SCRIPT = os.path.join(TOOLS_DIR, "generate_blueprint.py")
ASSET_SCRIPT = os.path.join(TOOLS_DIR, "run_assets.py")
STORYBOARD_SCRIPT = os.path.join(TOOLS_DIR, "generate_storyboard.py")
VIDEO_SCRIPT = os.path.join(TOOLS_DIR, "produce_videos.py")
CONCAT_UPLOAD_SCRIPT = os.path.join(TOOLS_DIR, "concat_upload.py")

PROJECT_BASE_DIR = os.path.expanduser(os.environ.get("MEDIA_PROJECT_DIR", "~/.openclaw/media/project"))

STEPS = ["blueprint", "assets", "storyboard", "video", "concat"]

# ── Global project dir ───────────────────────────────────────────────────────

_project_dir = ""  # set when blueprint is created or loaded
_log_file = None
_step_timings = []  # list of {name, started_at, finished_at, duration_s, status}

# ── Logging ──────────────────────────────────────────────────────────────────

def init_log_file(project_dir: str):
    """Initialize log file in project_dir/logs/."""
    global _log_file
    if not project_dir:
        return
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"e2e_pipeline_{ts}.log")
    _log_file = open(log_path, "w", encoding="utf-8")

def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, file=sys.stderr, flush=True)
    if _log_file:
        _log_file.write(line + "\n")
        _log_file.flush()


def log_banner(step_num: int, title: str):
    log("")
    log(f"{'='*60}")
    log(f"  STEP {step_num}/{len(STEPS)}: {title}")
    log(f"{'='*60}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def derive_project_dir_from_file(file_path: str) -> str:
    """Derive project directory from any project file path.

    Project files live directly inside the project dir:
      media/project/{产品名}_{ts}/{产品名}_video_{ts}.json
    So parent dir = project dir.
    """
    return os.path.dirname(os.path.abspath(file_path))


def find_blueprint_in_project_dir(project_dir: str) -> str:
    """Find blueprint JSON file in a project directory. Returns path or empty string."""
    if not project_dir or not os.path.isdir(project_dir):
        return ""
    for fname in sorted(os.listdir(project_dir)):
        if "_blueprint_" in fname and fname.endswith(".json"):
            return os.path.join(project_dir, fname)
    return ""


# ── Subprocess Runner ────────────────────────────────────────────────────────

def check_status_file(path: str, step_name: str) -> str:
    """Read a status JSON file and log summary. Returns status string.
    Raises RuntimeError on 'failed'. Logs warning on 'partial_failed'."""
    if not os.path.exists(path):
        return "unknown"
    with open(path, "r", encoding="utf-8") as f:
        state = json.load(f)
    status = state.get("status", "unknown")
    completed = state.get("completed_tasks", 0)
    total = state.get("total_tasks", 0)
    log(f"  {step_name}: {completed}/{total} tasks — {status}")
    if status == "failed":
        raise RuntimeError(f"{step_name} completely failed")
    if status == "partial_failed":
        log(f"  WARNING: {step_name} partial_failed, some tasks did not succeed")
    return status


def run_script(cmd: list, stdin_data: str = None, timeout: int = 2700) -> str:
    """Run a subprocess, stream stderr to our stderr, capture stdout.
    Returns stdout as string. Raises on non-zero exit."""
    import threading

    log(f"  CMD: {' '.join(cmd[:3])}...")

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if stdin_data else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Collect stdout in a thread to avoid pipe deadlock
    stdout_chunks = []

    def read_stdout():
        try:
            for line in proc.stdout:
                stdout_chunks.append(line)
        except Exception:
            pass

    def stream_stderr():
        try:
            for line in proc.stderr:
                sys.stderr.buffer.write(line)
                sys.stderr.buffer.flush()
                # Also capture to pipeline log file
                if _log_file:
                    try:
                        _log_file.write(line.decode("utf-8", errors="replace"))
                        _log_file.flush()
                    except Exception:
                        pass
        except Exception:
            pass

    t_out = threading.Thread(target=read_stdout, daemon=True)
    t_err = threading.Thread(target=stream_stderr, daemon=True)
    t_out.start()
    t_err.start()

    # Write stdin if provided, then close
    if stdin_data:
        try:
            proc.stdin.write(stdin_data.encode("utf-8"))
            proc.stdin.close()
        except Exception as e:
            log(f"  stdin write error: {e}")

    # Wait for process to finish
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise RuntimeError(f"Script timed out after {timeout}s")

    t_out.join(timeout=10)
    t_err.join(timeout=5)

    if proc.returncode != 0:
        raise RuntimeError(f"Script exited with code {proc.returncode}")

    return b"".join(stdout_chunks).decode("utf-8").strip()


# ── Step 1: Blueprint ────────────────────────────────────────────────────────

def step_blueprint(input_json: str, product_image: str = None) -> str:
    """Generate blueprint from user requirements. Returns blueprint JSON path."""
    log_banner(1, "生成创作蓝图 (Blueprint Builder)")

    if not os.path.exists(BLUEPRINT_SCRIPT):
        raise FileNotFoundError(f"Blueprint script not found: {BLUEPRINT_SCRIPT}")

    # Run blueprint builder (stdin → stdout JSON)
    stdout = run_script(
        ["python3", BLUEPRINT_SCRIPT],
        stdin_data=input_json,
        timeout=300,
    )

    # Parse output JSON to get product name and project_dir
    try:
        bp_data = json.loads(stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"Blueprint output is not valid JSON: {stdout[:200]}")

    bp = bp_data.get("blueprint", bp_data)
    product_name = bp.get("product", {}).get("name", "unknown")

    # Inject product image if provided
    if product_image:
        assets = bp.setdefault("assets", {})
        product_images = assets.setdefault("product_images", [])
        existing_urls = [img.get("reference_image", "") for img in product_images]
        if product_image not in existing_urls:
            user_count = sum(1 for img in product_images if img.get("source") != "AI生成")
            product_images.append({
                "name": f"{product_name}-图{user_count+1}",
                "description": "",
                "type": "",
                "reference_image": product_image,
                "image_prompt": "",
                "source": "用户提供",
            })
            if "blueprint" in bp_data:
                bp_data["blueprint"] = bp
            log(f"  Injected product image: {product_image[:60]}...")

    # Reuse project dir created by blueprint script
    global _project_dir
    _project_dir = bp_data.get("project_dir", "")
    if not _project_dir or not os.path.isdir(_project_dir):
        raise RuntimeError(f"Blueprint 未返回有效的 project_dir: {_project_dir}")

    # Init log file in project directory
    init_log_file(_project_dir)

    # Find the blueprint file saved by the blueprint script
    bp_path = find_blueprint_in_project_dir(_project_dir)
    if not bp_path:
        raise RuntimeError(f"Blueprint 脚本未在项目目录中保存蓝图: {_project_dir}")

    # If product image was injected, update the saved blueprint file
    if product_image:
        with open(bp_path, "w", encoding="utf-8") as f:
            json.dump(bp_data, f, ensure_ascii=False, indent=2)

    log(f"  Blueprint saved: {bp_path}")
    log(f"  Product: {product_name}")
    return bp_path


# ── Step 2: Assets ───────────────────────────────────────────────────────────

def step_assets(blueprint_path: str) -> str:
    """Generate assets (images + voices). Returns asset state file path."""
    log_banner(2, "生成参考资产 (Asset Generator)")

    if not os.path.exists(ASSET_SCRIPT):
        raise FileNotFoundError(f"Asset script not found: {ASSET_SCRIPT}")

    stdout = run_script(
        ["python3", ASSET_SCRIPT, "--blueprint", blueprint_path],
        timeout=2700,
    )

    # stdout = state file path
    state_path = stdout.strip().split("\n")[-1]  # last line
    log(f"  Asset state: {state_path}")

    check_status_file(state_path, "Asset generation")

    return state_path


# ── Step 3: Storyboard ───────────────────────────────────────────────────────

def step_storyboard(blueprint_path: str) -> str:
    """Generate storyboard. Returns storyboard JSON path."""
    log_banner(3, "生成分镜脚本 (Storyboard Creator)")

    if not os.path.exists(STORYBOARD_SCRIPT):
        raise FileNotFoundError(f"Storyboard script not found: {STORYBOARD_SCRIPT}")

    # Determine product name for filename
    with open(blueprint_path, "r", encoding="utf-8") as f:
        bp_data = json.load(f)
    bp = bp_data.get("blueprint", bp_data)
    product_name = bp.get("product", {}).get("name", "unknown")

    # Save storyboard to project directory (same as blueprint parent dir)
    project_dir = os.path.dirname(os.path.abspath(blueprint_path))
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = os.path.join(project_dir, f"{product_name}_storyboard_{ts}.json")

    stdout = run_script(
        ["python3", STORYBOARD_SCRIPT, "--blueprint", blueprint_path, "--save-as", save_path],
        timeout=300,
    )

    log(f"  Storyboard saved: {save_path}")

    # Parse to show summary
    if os.path.exists(save_path):
        with open(save_path, "r", encoding="utf-8") as f:
            sb = json.load(f)
        # Unwrap nested storyboard if needed
        if "storyboard" in sb and isinstance(sb["storyboard"], dict):
            sb = sb["storyboard"]
        scenes = sb.get("scenes", [])
        total_dur = sum(
            sum(sh.get("duration_seconds", 0) for sh in s.get("shots", []))
            for s in scenes
        )
        log(f"  Scenes: {len(scenes)}, Total duration: {total_dur}s")

    return save_path


# ── Step 4: Video ────────────────────────────────────────────────────────────

# Default prompt feedback for content safety retries
MAX_VIDEO_RETRIES = 2  # auto-retry failed scenes up to N times


def _get_failed_scenes(result_path: str) -> list:
    """Extract failed scene numbers and their error messages from result JSON."""
    with open(result_path, "r", encoding="utf-8") as f:
        state = json.load(f)
    failed = []
    for sk, sv in state.get("scenes", {}).items():
        vt = sv.get("video_task", {})
        if vt.get("status") == "failed":
            num = sk.split("_")[1]
            error = vt.get("error", "unknown")
            failed.append((num, error))
    return failed


def _is_content_safety_error(error: str) -> bool:
    """Check if error is a content safety rejection."""
    keywords = ["sensitive information", "sensitive content", "sensitivecontentdetected",
                "content moderation", "prohibited", "safety", "违规", "敏感"]
    return any(kw in error.lower() for kw in keywords)


def _is_copyright_error(error: str) -> bool:
    """Check if error is a copyright restriction."""
    keywords = ["copyright", "版权", "侵权", "intellectual property"]
    return any(kw in error.lower() for kw in keywords)


def step_video(storyboard_path: str, blueprint_path: str = None) -> str:
    """Generate video for each scene with auto-retry for failed scenes.
    Returns video result JSON path."""
    log_banner(4, "生成视频片段 (Video Producer)")

    if not os.path.exists(VIDEO_SCRIPT):
        raise FileNotFoundError(f"Video script not found: {VIDEO_SCRIPT}")

    # ── First run: all scenes ──
    cmd = ["python3", VIDEO_SCRIPT, "--storyboard", storyboard_path]
    if blueprint_path:
        cmd.extend(["--blueprint", blueprint_path])

    stdout = run_script(cmd, timeout=2700)  # 45 minutes
    result_path = stdout.strip().split("\n")[-1]
    log(f"  Video result: {result_path}")

    if not os.path.exists(result_path):
        raise RuntimeError(f"Video result file not found: {result_path}")

    # ── Check & auto-retry loop ──
    for retry in range(MAX_VIDEO_RETRIES):
        status = check_status_file(result_path, "Video generation")

        if status == "completed":
            return result_path

        # Identify failed scenes
        failed = _get_failed_scenes(result_path)
        if not failed:
            return result_path  # no failures found, treat as success

        failed_nums = [num for num, _ in failed]
        failed_errors = [err for _, err in failed]
        log(f"  Failed scenes: {','.join(failed_nums)}")
        for num, err in failed:
            log(f"    scene_{num}: {err[:120]}")

        # Determine prompt feedback based on error type
        has_safety = any(_is_content_safety_error(e) for e in failed_errors)
        has_copyright = any(_is_copyright_error(e) for e in failed_errors)

        log(f"  Auto-retry {retry + 1}/{MAX_VIDEO_RETRIES} for scenes: {','.join(failed_nums)}")
        if has_safety:
            log(f"  Content safety error detected → will let LLM regenerate prompt")
        if has_copyright:
            log(f"  Copyright error detected → retrying as-is (asset-level fix needed if persists)")

        # Build scene-overrides JSON for retry
        # - Normal failure / Copyright failure: reuse original prompt + duration (retry video generation)
        # - Content safety failure: only pass duration (let LLM regenerate a safe prompt)
        # Note: copyright errors require asset-level fixes (e.g. regenerating character images)
        # which this script cannot do automatically. If copyright errors persist after retries,
        # the error message will guide the user to use update_asset.py + scene-overrides manually.
        with open(result_path, "r", encoding="utf-8") as f:
            prev_state = json.load(f)
        overrides = {}
        for num in failed_nums:
            scene_key = f"scene_{num}"
            prev_scene = prev_state.get("scenes", {}).get(scene_key, {})
            prev_prompt = prev_scene.get("prompt_task", {}).get("prompt", "")
            prev_duration = prev_scene.get("video_task", {}).get("duration", None)
            prev_error = prev_scene.get("video_task", {}).get("error", "")

            ov = {}
            if prev_duration:
                ov["duration"] = prev_duration

            if _is_content_safety_error(prev_error):
                # Content safety: let LLM regenerate prompt (no prompt in override)
                pass
            else:
                # Normal failure or copyright: reuse original prompt
                if prev_prompt:
                    ov["prompt"] = prev_prompt

            overrides[num] = ov

        # Write overrides to temp file
        overrides_path = os.path.join(os.path.dirname(result_path), f"_retry_overrides_{retry + 1}.json")
        with open(overrides_path, "w", encoding="utf-8") as f:
            json.dump(overrides, f, ensure_ascii=False, indent=2)

        # Build retry command using --scene-overrides + --based-on
        retry_cmd = [
            "python3", VIDEO_SCRIPT,
            "--storyboard", storyboard_path,
            "--scene-overrides", overrides_path,
            "--based-on", result_path,
        ]
        if blueprint_path:
            retry_cmd.extend(["--blueprint", blueprint_path])

        stdout = run_script(retry_cmd, timeout=2700)
        result_path = stdout.strip().split("\n")[-1]
        log(f"  Retry result: {result_path}")

    # Final check after all retries
    status = check_status_file(result_path, "Video generation (final)")

    if status != "completed":
        failed = _get_failed_scenes(result_path)
        failed_nums = [num for num, _ in failed]
        raise RuntimeError(
            f"Video generation {status} after {MAX_VIDEO_RETRIES} retries. "
            f"Still failed scenes: {','.join(failed_nums)}. "
            f"Use --scene-overrides to manually retry."
        )

    return result_path


# ── Step 5+6: Concat + Upload (delegated to concat-upload skill) ─────────────

def step_concat_and_upload(video_result_path: str, blueprint_path: str = None) -> str:
    """Delegate concat + TOS upload + blueprint update to concat-upload skill.
    Returns TOS CDN URL (or local path on upload failure)."""
    log_banner(5, "拼接 + 上传 (Concat-Upload)")

    if not os.path.exists(CONCAT_UPLOAD_SCRIPT):
        raise FileNotFoundError(f"Concat-upload script not found: {CONCAT_UPLOAD_SCRIPT}")

    cmd = ["python3", CONCAT_UPLOAD_SCRIPT, "--video-result", video_result_path]
    if blueprint_path:
        cmd.extend(["--blueprint", blueprint_path])

    stdout = run_script(cmd, timeout=600)

    # stdout first line = TOS URL (or local path), second line = markdown link
    result_lines = stdout.strip().split("\n")
    result_url = result_lines[0].strip() if result_lines else ""

    if not result_url:
        raise RuntimeError("concat-upload returned empty result")

    log(f"  Result: {result_url}")
    return result_url


# ── Pipeline Summary ────────────────────────────────────────────────────────

def _write_pipeline_summary(start_time, total_elapsed_s, status, result_url="",
                            blueprint_path="", storyboard_path="", video_result_path=""):
    """Write a structured pipeline_summary.json to {project_dir}/logs/."""
    if not _project_dir:
        return
    try:
        # Derive product name from blueprint
        product_name = "unknown"
        if blueprint_path and os.path.isfile(blueprint_path):
            with open(blueprint_path, "r", encoding="utf-8") as f:
                bp_data = json.load(f)
            bp = bp_data.get("blueprint", bp_data)
            product_name = bp.get("product", {}).get("name", "unknown")

        summary = {
            "run_id": f"e2e_{start_time.strftime('%Y%m%d_%H%M%S')}",
            "product": product_name,
            "status": status,
            "started_at": start_time.strftime("%Y-%m-%dT%H:%M:%S"),
            "finished_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "total_duration_s": round(total_elapsed_s, 1),
            "total_duration_min": round(total_elapsed_s / 60, 1),
            "steps": _step_timings,
            "result_video_url": result_url or "",
            "files": {
                "blueprint": blueprint_path or "",
                "storyboard": storyboard_path or "",
                "video_result": video_result_path or "",
                "project_dir": _project_dir,
            },
        }

        log_dir = os.path.join(_project_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        ts = start_time.strftime("%Y%m%d_%H%M%S")
        summary_path = os.path.join(log_dir, f"pipeline_summary_{ts}.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        log(f"  Pipeline summary: {summary_path}")
    except Exception as e:
        log(f"  WARNING: Failed to write pipeline summary: {e}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="短视频广告端到端流水线")
    parser.add_argument("--product-image", dest="product_image", default=None,
                        help="产品图 URL（写入蓝图 assets.product_images）")
    parser.add_argument("--skip-to", dest="skip_to", default=None,
                        choices=["assets", "storyboard", "video", "concat"],
                        help="跳到指定步骤开始执行")
    parser.add_argument("--blueprint", default=None,
                        help="已有蓝图 JSON 路径（配合 --skip-to）")
    parser.add_argument("--storyboard", default=None,
                        help="已有分镜脚本 JSON 路径（配合 --skip-to video）")
    parser.add_argument("--video-result", dest="video_result", default=None,
                        help="已有视频结果 JSON 路径（配合 --skip-to concat）")
    args = parser.parse_args()

    start_time = datetime.now()
    log("=" * 60)
    log("  短视频广告端到端流水线 🎬")
    log("=" * 60)

    # Determine starting step
    start_step = 0
    if args.skip_to:
        start_step = STEPS.index(args.skip_to)
        log(f"Skipping to step: {args.skip_to} (step {start_step + 1})")

    blueprint_path = args.blueprint
    storyboard_path = args.storyboard
    video_result_path = args.video_result

    # Validate skip-to requirements
    if start_step >= 1 and start_step <= 3 and not blueprint_path:
        log("ERROR: --skip-to assets/storyboard/video requires --blueprint")
        sys.exit(1)
    if start_step == 3 and not storyboard_path:
        log("ERROR: --skip-to video requires --storyboard")
        sys.exit(1)
    if start_step == 4 and not video_result_path:
        log("ERROR: --skip-to concat requires --video-result")
        sys.exit(1)

    try:
        global _project_dir

        # ── Step 1: Blueprint ──
        if start_step <= 0:
            input_json = sys.stdin.read().strip()
            if not input_json:
                log("ERROR: No input JSON from stdin")
                sys.exit(1)
            _t0 = time.time()
            _ts0 = datetime.now().strftime("%H:%M:%S")
            blueprint_path = step_blueprint(input_json, args.product_image)
            _dur = time.time() - _t0
            log(f"  [Timer] Blueprint: {_dur:.0f}s")
            _step_timings.append({"name": "blueprint", "started_at": _ts0, "finished_at": datetime.now().strftime("%H:%M:%S"), "duration_s": round(_dur, 1), "status": "success"})
        else:
            # When skipping, derive project dir from the most specific file available
            ref_file = (video_result_path or storyboard_path
                        or blueprint_path)
            if ref_file:
                _project_dir = derive_project_dir_from_file(ref_file)
                init_log_file(_project_dir)
                log(f"  Project dir (derived): {_project_dir}")

            # Auto-discover blueprint if not explicitly provided
            if not blueprint_path and _project_dir:
                blueprint_path = find_blueprint_in_project_dir(_project_dir)
                if blueprint_path:
                    log(f"  Blueprint auto-discovered: {blueprint_path}")

        # ── Step 2: Assets ──
        if start_step <= 1:
            _t0 = time.time()
            _ts0 = datetime.now().strftime("%H:%M:%S")
            step_assets(blueprint_path)
            _dur = time.time() - _t0
            log(f"  [Timer] Assets: {_dur:.0f}s ({_dur/60:.1f}min)")
            _step_timings.append({"name": "assets", "started_at": _ts0, "finished_at": datetime.now().strftime("%H:%M:%S"), "duration_s": round(_dur, 1), "status": "success"})

        # ── Step 3: Storyboard ──
        if start_step <= 2:
            _t0 = time.time()
            _ts0 = datetime.now().strftime("%H:%M:%S")
            storyboard_path = step_storyboard(blueprint_path)
            _dur = time.time() - _t0
            log(f"  [Timer] Storyboard: {_dur:.0f}s")
            _step_timings.append({"name": "storyboard", "started_at": _ts0, "finished_at": datetime.now().strftime("%H:%M:%S"), "duration_s": round(_dur, 1), "status": "success"})

        # ── Step 4: Video ──
        if start_step <= 3:
            _t0 = time.time()
            _ts0 = datetime.now().strftime("%H:%M:%S")
            video_result_path = step_video(storyboard_path, blueprint_path)
            _dur = time.time() - _t0
            log(f"  [Timer] Video: {_dur:.0f}s ({_dur/60:.1f}min)")
            _step_timings.append({"name": "video", "started_at": _ts0, "finished_at": datetime.now().strftime("%H:%M:%S"), "duration_s": round(_dur, 1), "status": "success"})

        # ── Step 5: Concat + Upload ──
        if start_step <= 4:
            _t0 = time.time()
            _ts0 = datetime.now().strftime("%H:%M:%S")
            result_url = step_concat_and_upload(video_result_path, blueprint_path)
            _dur = time.time() - _t0
            log(f"  [Timer] Concat+Upload: {_dur:.0f}s")
            _step_timings.append({"name": "concat", "started_at": _ts0, "finished_at": datetime.now().strftime("%H:%M:%S"), "duration_s": round(_dur, 1), "status": "success"})
        else:
            result_url = video_result_path

        # ── Done ──
        elapsed = (datetime.now() - start_time).total_seconds()
        log("")
        log("=" * 60)
        log(f"  ✅ 流水线完成！总耗时: {elapsed/60:.1f} 分钟")
        if result_url.startswith("http"):
            log(f"  最终视频 (TOS): {result_url}")
        else:
            log(f"  最终视频 (本地): {result_url}")
        log("=" * 60)

        # Write pipeline_summary.json
        _write_pipeline_summary(start_time, elapsed, "completed", result_url, blueprint_path, storyboard_path, video_result_path)

        # stdout: final result (TOS URL or local path)
        print(result_url)

    except Exception as e:
        elapsed = (datetime.now() - start_time).total_seconds()
        log("")
        log("=" * 60)
        log(f"  ❌ 流水线失败 ({elapsed/60:.1f} 分钟)")
        log(f"  错误: {e}")
        log("=" * 60)

        # Print intermediate paths for manual recovery
        if blueprint_path:
            log(f"  蓝图: {blueprint_path}")
        if storyboard_path:
            log(f"  分镜: {storyboard_path}")
        if video_result_path:
            log(f"  视频结果: {video_result_path}")
        log("  可用 --skip-to 从失败步骤继续")

        # Write pipeline_summary.json even on failure
        _write_pipeline_summary(start_time, elapsed, f"failed: {e}", "", blueprint_path, storyboard_path, video_result_path)

        sys.exit(1)


if __name__ == "__main__":
    main()
