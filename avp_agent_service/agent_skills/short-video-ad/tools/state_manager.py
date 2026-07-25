#!/usr/bin/env python3
"""
state_manager.py -- Shared state, logging, and blueprint backfill.

This module owns all mutable global state (_state, _state_path, _project_dir)
and the thread-safe helpers that read / write it.

Other modules that need the *current* value of a mutable global should do:

    import state_manager
    state_manager._project_dir   # always reflects the latest value

rather than ``from state_manager import _project_dir`` (which snapshots at
import time).
"""

import json
import os
import sys
import threading
from datetime import datetime

# ── Constants ────────────────────────────────────────────────────────────────

MAX_RETRY = 2          # auto-retry count (total attempts = 1 + MAX_RETRY = 3)

# ── Global State (thread-safe) ──────────────────────────────────────────────

_state_lock = threading.Lock()
_state = {}
_state_path = ""
_project_dir = ""  # project directory (parent of blueprint)
_run_id = ""       # unified run identifier, set by init_state()


def init_state(storyboard_path: str, blueprint_path: str, product_name: str,
               scene_names: dict, based_on_path: str = None,
               rerun_scene_keys: set = None) -> str:
    """Initialize the state file. Returns the state file path.

    If based_on_path is provided, copies completed scenes from previous run
    and resets scenes in rerun_scene_keys to pending.
    """
    global _state, _state_path, _project_dir, _run_id

    # Save to the project directory (parent of blueprint)
    _project_dir = os.path.dirname(os.path.abspath(blueprint_path))
    os.makedirs(_project_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _run_id = f"video_{ts}"
    _state_path = os.path.join(_project_dir, f"{product_name}_video_{ts}.json")

    _state.clear()
    _state.update({
        "run_id": _run_id,
        "storyboard_source": os.path.abspath(storyboard_path),
        "blueprint_source": os.path.abspath(blueprint_path),
        "product_name": product_name,
        "based_on": os.path.abspath(based_on_path) if based_on_path else None,
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "finished_at": "",
        "total_tasks": 0,
        "completed_tasks": 0,
        "status": "running",
        "scenes": {},
        "log_files": [],
    })

    if based_on_path:
        # Load previous state and carry over all scenes
        with open(based_on_path, "r", encoding="utf-8") as f:
            prev_state = json.load(f)

        for sk, sv in prev_state.get("scenes", {}).items():
            if rerun_scene_keys and sk in rerun_scene_keys:
                # Reset: keep metadata, clear tasks
                _state["scenes"][sk] = {
                    "scene_number": sv.get("scene_number"),
                    "scene_topic": sv.get("scene_topic", sv.get("scene_theme", "")),
                    "reference_assets": sv.get("reference_assets", []),
                    "prompt_task": {},
                    "video_task": {},
                }
            else:
                # Carry over as-is (completed)
                _state["scenes"][sk] = sv

    # total_tasks = all scenes * 2
    _state["total_tasks"] = len(_state["scenes"]) * 2 if _state["scenes"] else len(scene_names) * 2

    # Count already-completed tasks from carried-over scenes
    completed = 0
    for _, item in _state["scenes"].items():
        for p in ("prompt_task", "video_task"):
            if item.get(p, {}).get("status") in ("success", "failed"):
                completed += 1
    _state["completed_tasks"] = completed

    flush_state()
    return _state_path


def flush_state():
    """Write current state to disk (thread-safe)."""
    with _state_lock:
        with open(_state_path, "w", encoding="utf-8") as f:
            json.dump(_state, f, ensure_ascii=False, indent=2)


def update_task(scene_key: str, phase: str, data: dict):
    """Update a task entry and flush to disk.

    scene_key: 'scene_1' etc.
    phase: 'prompt_task' | 'video_task'
    data: dict to merge into the phase entry
    """
    with _state_lock:
        if scene_key not in _state["scenes"]:
            _state["scenes"][scene_key] = {}
        entry = _state["scenes"][scene_key]

        if phase not in entry:
            entry[phase] = {}
        entry[phase].update(data)

        # Recount completed tasks
        completed = 0
        for _, item in _state["scenes"].items():
            for p in ("prompt_task", "video_task"):
                if item.get(p, {}).get("status") in ("success", "failed"):
                    completed += 1
        _state["completed_tasks"] = completed

    flush_state()


def register_log_file(filename: str):
    """Register a log file in state['log_files'] (thread-safe) and flush."""
    with _state_lock:
        if "log_files" not in _state:
            _state["log_files"] = []
        _state["log_files"].append(filename)
    flush_state()


# ── Logging ──────────────────────────────────────────────────────────────────

_log_lock = threading.Lock()
_log_file = None


def init_log_file(project_dir: str):
    """Initialize log file in project_dir/logs/."""
    global _log_file
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"video_{ts}.log")
    _log_file = open(log_path, "w", encoding="utf-8")


def log(msg: str):
    with _log_lock:
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        print(line, file=sys.stderr, flush=True)
        if _log_file:
            _log_file.write(line + "\n")
            _log_file.flush()


# ── Blueprint Backfill ───────────────────────────────────────────────────────

def backfill_blueprint(blueprint_path: str):
    """将结果文件路径回填到蓝图 JSON 的 generated_videos 列表中。"""
    log("Backfilling blueprint...")

    with open(blueprint_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    bp = raw.get("blueprint", raw)
    is_wrapped = "blueprint" in raw

    # Append a minimal record (details live in the state file)
    if not isinstance(bp.get("generated_videos"), list):
        bp["generated_videos"] = []

    bp["generated_videos"].append({
        "state_file": _state_path,
        "created_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00"),
    })

    if is_wrapped:
        raw["blueprint"] = bp
    else:
        raw = bp

    with open(blueprint_path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    log(f"Blueprint backfilled: {blueprint_path}")


# ── Blueprint Path Resolution ────────────────────────────────────────────────

def resolve_blueprint_path(meta: dict, arg_blueprint: str) -> str:
    """Resolve blueprint path from arg or storyboard video_overview."""
    if arg_blueprint:
        if os.path.exists(arg_blueprint):
            return arg_blueprint
        raise FileNotFoundError(f"指定的蓝图文件不存在: {arg_blueprint}")

    blueprint_source = meta.get("blueprint_source", "")
    if not blueprint_source:
        raise FileNotFoundError("分镜脚本 video_overview 中没有 blueprint_source 字段")

    candidates = [
        blueprint_source,
        blueprint_source.replace("/root/.openclaw", os.path.expanduser(os.environ.get("MEDIA_PROJECT_DIR", "~/.openclaw/media/project")).rsplit("/media/project", 1)[0]),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c

    raise FileNotFoundError(
        f"蓝图文件不存在。尝试过: {candidates}。请用 --blueprint 参数指定路径"
    )
