#!/usr/bin/env python3
"""
更新单个资产 — 重新生成其提示词和/或结果。

用法：
    # 使用修改建议让 LLM 基于原始提示词重新生成（推荐）
    python3 update_asset.py --asset-file <asset.json> --blueprint <蓝图.json> \
        --name "末日方舟" --feedback "不要立式的飞船，要躺着的"

    # 使用新提示词直接替换
    python3 update_asset.py --asset-file <asset.json> --blueprint <蓝图.json> \
        --name "小王" --new-prompt "A young man wearing ..."

    # 使用现有提示词重试
    python3 update_asset.py --asset-file <asset.json> --blueprint <蓝图.json> \
        --name "小王" --retry

asset-file 格式（pipeline 合一格式）：
    {
      "tasks": {
        "characters": { "角色名": { "prompt_task": {..., "image_prompt": "..."}, "asset_task": {..., "image_url": "..."} } },
        "scenes":     { ... },
        "props":      { ... },
        "voices":     { ... }
      }
    }

生成后：
    - 更新 asset-file 中对应条目的 prompt_task.image_prompt 和 asset_task.image_url
    - 回写蓝图 JSON 中对应资产的 reference_image / voice_id
    - 同步更新蓝图中最新一条 generated_videos state_file 里对应资产的 URL
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_llm_chat

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from run_assets import (
    safe_json_load,
    generate_image, generate_voice,
    MAX_RETRY,
)

# ── 日志基础设施 ─────────────────────────────────────────────────────────────

_run_id = ""
_project_dir = ""
_log_file = None


def _sanitize_filename(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in s)


def init_log_file(project_dir: str):
    """在项目目录中初始化纯文本日志文件。"""
    global _log_file
    if not project_dir:
        return
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"update_asset_{ts}.log")
    _log_file = open(log_path, "w", encoding="utf-8")


def _save_ai_log(step: str, call_type: str, input_data: dict, output_data: dict,
                 duration_ms: int, status: str, asset_name: str = None, model: str = None):
    """保存一条 AI 调用的结构化日志到 {project_dir}/logs/ 目录。"""
    try:
        if not _project_dir:
            return
        log_dir = os.path.join(_project_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)

        run_id = _run_id or "update_asset_unknown"
        safe_asset = _sanitize_filename(asset_name) if asset_name else ""
        safe_step = _sanitize_filename(step)

        filename = f"{run_id}_{safe_step}_{call_type}.json"
        filepath = os.path.join(log_dir, filename)

        entry = {
            "run_id": run_id,
            "skill": "update-asset",
            "step": step,
            "asset_name": asset_name or "",
            "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "model": model or "",
            "call_type": call_type,
            "input": input_data,
            "output": output_data,
            "duration_ms": duration_ms,
            "status": status,
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(entry, f, ensure_ascii=False, indent=2)

        log(f"  [AI-LOG] {call_type} 日志已保存: {os.path.basename(filepath)}")
    except Exception as e:
        log(f"  [AI-LOG] 警告：保存日志失败: {e}")


def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] [update_asset] {msg}"
    print(line, file=sys.stderr, flush=True)
    if _log_file:
        _log_file.write(line + "\n")
        _log_file.flush()


# ── LLM ──────────────────────────────────────────────────────────────────────

LLM_MODEL = os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", ""))


def call_llm(system_prompt: str, user_prompt: str, log_step: str = "llm", log_asset_name: str = None) -> str:
    """调用 LLM API（通过平台接管），并记录结构化日志。"""
    t0 = time.time()
    try:
        result = platform_llm_chat(
            system_prompt, user_prompt,
            model=LLM_MODEL or None,
            temperature=0.7,
            max_tokens=64000,
            max_retries=3,
        )
        dur = int((time.time() - t0) * 1000)
        _save_ai_log(
            step=log_step, call_type="llm",
            input_data={"system_prompt": system_prompt, "user_prompt": user_prompt},
            output_data={"raw": result},
            duration_ms=dur, status="success", asset_name=log_asset_name, model=LLM_MODEL,
        )
        return result
    except Exception as e:
        dur = int((time.time() - t0) * 1000)
        _save_ai_log(
            step=log_step, call_type="llm",
            input_data={"system_prompt": system_prompt, "user_prompt": user_prompt},
            output_data={"error": str(e)},
            duration_ms=dur, status="failed", asset_name=log_asset_name, model=LLM_MODEL,
        )
        raise


def revise_prompt_with_feedback(original_prompt: str, feedback: str, category: str, asset_name: str) -> str:
    """LLM 根据原始提示词 + 修改建议生成新提示词。"""
    if category == "voices":
        label = "音色描述"
    else:
        label = "图片生成提示词"

    system_prompt = f"""你是一个专业的 AI 资产提示词工程师。根据原始{label}和修改建议，生成新的{label}。

规则：
1. 保留原始提示词中好的部分
2. 根据修改建议进行针对性调整
3. 只输出新的{label}文本，不要解释
4. 保持与原始提示词相同的语言"""

    user_prompt = f"""## 资产名称
{asset_name}

## 资产类别
{category}

## 原始{label}
{original_prompt}

## 修改建议
{feedback}

请生成新的{label}："""

    log(f"正在调用 LLM 根据修改建议生成新提示词...")
    new_prompt = call_llm(system_prompt, user_prompt,
                          log_step=f"revise_prompt_{asset_name}",
                          log_asset_name=asset_name)
    new_prompt = new_prompt.strip()
    if new_prompt.startswith("```"):
        lines = new_prompt.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        new_prompt = "\n".join(lines).strip()
    log(f"新提示词 ({len(new_prompt)} chars): {new_prompt[:200]}...")
    return new_prompt


# ── 查找资产 ──────────────────────────────────────────────────────────────────

def find_asset_in_tasks(data: dict, name: str):
    """在 pipeline 合一格式中查找资产。返回 (category, key, entry) 或 None。"""
    tasks = data.get("tasks", {})
    for cat in ("characters", "scenes", "props", "voices"):
        entries = tasks.get(cat, {})
        if name in entries:
            return cat, name, entries[name]
        for key, entry in entries.items():
            pt = entry.get("prompt_task", {})
            if pt.get("character") == name or pt.get("name") == name:
                return cat, key, entry
    return None


# ── 重新生成资产 ──────────────────────────────────────────────────────────────

def regenerate_asset(entry: dict, category: str, new_prompt: str = None) -> dict:
    """重新生成单个资产。更新 prompt_task 和 asset_task。"""
    pt = entry.get("prompt_task", {})
    at = entry.setdefault("asset_task", {})
    name = pt.get("name", pt.get("character", category))

    # 更新 prompt
    if new_prompt:
        if category == "voices":
            pt["voice_description"] = new_prompt
        else:
            pt["image_prompt"] = new_prompt
        pt["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log(f"提示词已更新: '{name}'")

    # 生成资产（含重试）
    for attempt in range(1, MAX_RETRY + 1):
        log(f"正在生成 '{name}'（第 {attempt}/{MAX_RETRY} 次）...")

        if category in ("characters", "props"):
            prompt = pt.get("image_prompt", "")
            t0 = time.time()
            url = generate_image(prompt, aspect="16:9")
            dur = int((time.time() - t0) * 1000)
            _save_ai_log(
                step=f"regenerate_{name}", call_type="image_gen",
                input_data={"prompt": prompt, "params": {"aspect": "16:9"}},
                output_data={"result_url": url} if url else {"error": "image generation returned empty"},
                duration_ms=dur, status="success" if url else "failed", asset_name=name,
            )
            if url:
                at["status"] = "success"
                at["image_url"] = url
                at["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                log(f"✅ {name}: {url}")
                return entry

        elif category == "scenes":
            prompt = pt.get("image_prompt", "")
            t0 = time.time()
            url = generate_image(prompt, aspect="9:16")
            dur = int((time.time() - t0) * 1000)
            _save_ai_log(
                step=f"regenerate_{name}", call_type="image_gen",
                input_data={"prompt": prompt, "params": {"aspect": "9:16"}},
                output_data={"result_url": url} if url else {"error": "image generation returned empty"},
                duration_ms=dur, status="success" if url else "failed", asset_name=name,
            )
            if url:
                at["status"] = "success"
                at["image_url"] = url
                at["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                log(f"✅ {name}: {url}")
                return entry

        elif category == "voices":
            desc = pt.get("voice_description", "")
            vname = pt.get("voice_name", name)
            t0 = time.time()
            result = generate_voice(desc, vname)
            dur = int((time.time() - t0) * 1000)
            _save_ai_log(
                step=f"regenerate_{name}", call_type="voice_gen",
                input_data={"voice_description": desc, "voice_name": vname},
                output_data={"voice_id": result.get("voice_id", ""), "preview_url": result.get("preview_url", "")} if result.get("voice_id") else {"error": "voice generation returned empty"},
                duration_ms=dur, status="success" if result.get("voice_id") else "failed", asset_name=name,
            )
            if result.get("voice_id"):
                at["status"] = "success"
                at["voice_id"] = result["voice_id"]
                at["preview_url"] = result.get("preview_url", "")
                at["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                log(f"✅ {name}: voice_id={result['voice_id']}")
                return entry

        log(f"  第 {attempt} 次失败，{'正在重试...' if attempt < MAX_RETRY else '放弃'}")
        if attempt < MAX_RETRY:
            time.sleep(5)

    at["status"] = "failed"
    at["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log(f"❌ {name}: 全部 {MAX_RETRY} 次尝试均失败")
    return entry


# ── 回写蓝图 ──────────────────────────────────────────────────────────────────

def backfill_blueprint_single(blueprint_path: str, asset_name: str, category: str, entry: dict):
    """将单个成功资产的 URL 回写到蓝图 JSON 中。"""
    log(f"正在回写蓝图: {blueprint_path}")

    with open(blueprint_path, "r", encoding="utf-8") as f:
        raw = safe_json_load(f)
    bp = raw.get("blueprint", raw)
    is_wrapped = "blueprint" in raw
    assets = bp.get("assets", {})

    at = entry.get("asset_task", {})

    if category == "characters":
        for char in assets.get("characters", []):
            if char.get("name") == asset_name:
                char["reference_image"] = at.get("image_url", "")
                if at.get("original_image_url"):
                    char["original_image_url"] = at["original_image_url"]
                char["image_prompt"] = entry.get("prompt_task", {}).get("image_prompt", "")
                if "_has_human_face" in entry:
                    char["has_human_face"] = entry["_has_human_face"]
                log(f"  角色 '{asset_name}' → reference_image + image_prompt 已回写")

    elif category == "scenes":
        for scene in assets.get("scenes", []):
            if scene.get("name") == asset_name:
                scene["reference_image"] = at.get("image_url", "")
                if at.get("original_image_url"):
                    scene["original_image_url"] = at["original_image_url"]
                scene["image_prompt"] = entry.get("prompt_task", {}).get("image_prompt", "")
                if "_has_human_face" in entry:
                    scene["has_human_face"] = entry["_has_human_face"]
                log(f"  场景 '{asset_name}' → reference_image + image_prompt 已回写")

    elif category == "props":
        for prop in assets.get("props", []):
            if prop.get("name") == asset_name:
                prop["reference_image"] = at.get("image_url", "")
                if at.get("original_image_url"):
                    prop["original_image_url"] = at["original_image_url"]
                prop["image_prompt"] = entry.get("prompt_task", {}).get("image_prompt", "")
                if "_has_human_face" in entry:
                    prop["has_human_face"] = entry["_has_human_face"]
                log(f"  道具 '{asset_name}' → reference_image + image_prompt 已回写")

    elif category == "voices":
        for voice in assets.get("voices", []):
            if voice.get("character") == asset_name:
                voice["voice_id"] = at.get("voice_id", "")
                if at.get("preview_url"):
                    voice["preview_url"] = at["preview_url"]
                log(f"  音色 '{asset_name}' → voice_id 已回写")

    if is_wrapped:
        raw["blueprint"] = bp
    else:
        raw = bp

    with open(blueprint_path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    log(f"✅ 蓝图已更新: {blueprint_path}")


# ── 同步 generated_videos state_file ──────────────────────────────────────────

def sync_asset_to_latest_video_state(blueprint_path: str, asset_name: str, entry: dict):
    """同步更新蓝图中最新一条 generated_videos state_file 里同名资产的 URL。"""
    try:
        with open(blueprint_path, "r", encoding="utf-8") as f:
            raw = safe_json_load(f)
        bp = raw.get("blueprint", raw)
        generated_videos = bp.get("generated_videos", [])
        if not generated_videos:
            log("蓝图中无 generated_videos，跳过同步")
            return

        latest = generated_videos[-1]
        state_file = latest.get("state_file", "")
        if not state_file or not os.path.isfile(state_file):
            log(f"最新 generated_videos 的 state_file 不存在: {state_file}，跳过同步")
            return

        at = entry.get("asset_task", {})
        new_url = at.get("image_url") or at.get("preview_url") or ""
        if not new_url:
            log("更新后的资产没有可用 URL，跳过同步")
            return

        with open(state_file, "r", encoding="utf-8") as f:
            state_data = json.load(f)

        updated_count = 0
        for scene_key, scene_val in state_data.get("scenes", {}).items():
            for asset in scene_val.get("reference_assets", []):
                if asset.get("name") == asset_name:
                    asset["url"] = new_url
                    updated_count += 1
                    log(f"  {scene_key}: '{asset_name}' URL 已更新")

        if updated_count > 0:
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(state_data, f, ensure_ascii=False, indent=2)
            log(f"✅ state_file 已同步 ({updated_count} 处): {os.path.basename(state_file)}")
        else:
            log(f"state_file 中未找到名为 '{asset_name}' 的资产引用，跳过")

    except Exception as e:
        log(f"⚠️ 同步 state_file 时出错（不影响主流程）: {e}")


# ── 主入口 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="更新单个资产（重新生成提示词和/或结果）")
    parser.add_argument("--asset-file", required=True, help="资产 JSON 路径（pipeline 合一格式）")
    parser.add_argument("--blueprint", required=True, help="蓝图 JSON 路径")
    parser.add_argument("--name", required=True, help="要更新的资产名称")
    parser.add_argument("--new-prompt", default=None, help="新提示词文本（直接替换）")
    parser.add_argument("--feedback", default=None, help="修改建议（LLM 基于原始提示词 + 此建议生成新提示词）")
    parser.add_argument("--retry", action="store_true", help="使用现有提示词重试")
    args = parser.parse_args()

    if not args.new_prompt and not args.retry and not args.feedback:
        log("错误：必须指定 --new-prompt、--feedback 或 --retry")
        sys.exit(1)

    if args.new_prompt and args.feedback:
        log("错误：--new-prompt 和 --feedback 不能同时使用")
        sys.exit(1)

    asset_path = os.path.abspath(args.asset_file)
    bp_path = os.path.abspath(args.blueprint)

    for p, label in [(asset_path, "Asset file"), (bp_path, "Blueprint")]:
        if not os.path.isfile(p):
            log(f"错误：{label} 不存在: {p}")
            sys.exit(1)

    # 初始化日志
    global _run_id, _project_dir
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _run_id = f"update_asset_{ts}"
    _project_dir = os.path.dirname(bp_path)
    init_log_file(_project_dir)

    # 加载 asset file
    with open(asset_path, "r", encoding="utf-8") as f:
        asset_data = safe_json_load(f)

    # 查找资产
    found = find_asset_in_tasks(asset_data, args.name)
    if not found:
        log(f"错误：资产 '{args.name}' 未找到")
        sys.exit(1)

    cat, key, entry = found
    pt = entry.get("prompt_task", {})
    log(f"找到资产: {cat}/{key}")

    # 获取原始 prompt
    if cat == "voices":
        original_prompt = pt.get("voice_description", "")
    else:
        original_prompt = pt.get("image_prompt", "")

    # 如果有 feedback，调用 LLM 生成新 prompt
    effective_new_prompt = args.new_prompt
    if args.feedback:
        if not original_prompt:
            log(f"错误：资产 '{args.name}' 没有原始提示词，无法基于 feedback 修改")
            sys.exit(1)
        log(f"原始提示词 ({len(original_prompt)} chars): {original_prompt[:200]}...")
        log(f"修改建议: {args.feedback}")
        effective_new_prompt = revise_prompt_with_feedback(original_prompt, args.feedback, cat, args.name)

    # 重新生成
    updated_entry = regenerate_asset(entry, cat, effective_new_prompt)

    # 回写蓝图
    at = updated_entry.get("asset_task", {})
    if at.get("status") == "success":
        # ── 图片资产：识别 + 人脸入库 ──
        if cat != "voices":
            new_url = at.get("image_url", "")
            if new_url.startswith("http"):
                from run_assets import _identify_single_asset, _upload_single_face_asset, _is_valid_image_url
                temp_item = {"reference_image": new_url, "source": "AI设计"}
                product_name = ""
                try:
                    with open(bp_path, "r", encoding="utf-8") as f:
                        bp_raw = safe_json_load(f)
                    product_name = bp_raw.get("blueprint", bp_raw).get("product", {}).get("name", "")
                except Exception:
                    pass

                log(f"正在识别新图片...")
                identify_result = _identify_single_asset(temp_item, cat, product_name, args.name)
                has_face = identify_result.get("has_human_face", False)
                log(f"  has_human_face = {has_face}")
                updated_entry["_has_human_face"] = has_face

                if has_face:
                    log(f"检测到人脸，正在上传到火山资产库...")
                    upload_result = _upload_single_face_asset(
                        {"reference_image": new_url}, cat, args.name)
                    if upload_result:
                        asset_url = f"asset://{upload_result['vendor_asset_id']}"
                        # 保存原始图片 URL（入库前的 HTTP URL）
                        orig = at.get("image_url", new_url)
                        if _is_valid_image_url(orig):
                            at["original_image_url"] = orig
                        at["image_url"] = asset_url
                        log(f"✅ 入库成功: {asset_url}")
                    else:
                        log(f"⚠️ 入库失败，保留 HTTP URL")

        # 更新 asset file（入库后 URL 可能已变为 asset://）
        asset_data["tasks"][cat][key] = updated_entry
        asset_data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(asset_path, "w", encoding="utf-8") as f:
            json.dump(asset_data, f, ensure_ascii=False, indent=2)
        log(f"Asset file 已更新: {asset_path}")

        backfill_blueprint_single(bp_path, args.name, cat, updated_entry)
        sync_asset_to_latest_video_state(bp_path, args.name, updated_entry)

        # ── 更新资产 MD ──
        try:
            from md_exporter import export_assets_md
            export_assets_md(bp_path)
        except Exception as e:
            log(f"[Warn] 资产.md 更新失败: {e}")
    else:
        # 生成失败也要保存 asset file
        asset_data["tasks"][cat][key] = updated_entry
        asset_data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(asset_path, "w", encoding="utf-8") as f:
            json.dump(asset_data, f, ensure_ascii=False, indent=2)
        log(f"Asset file 已更新: {asset_path}")

    # 输出结果
    if at.get("status") == "success":
        log(f"\n✅ 资产 '{args.name}' 更新成功！")
        result_url = at.get("image_url") or at.get("voice_id") or ""
        print(result_url)
    else:
        log(f"\n❌ 资产 '{args.name}' 更新失败")
        sys.exit(1)


if __name__ == "__main__":
    main()
