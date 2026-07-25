#!/usr/bin/env python3
"""
统一资产生成流水线。

将提示词生成（步骤1）和资产创建（步骤2）合并为一个脚本，
支持实时状态跟踪、并发执行和蓝图自动回写。

用法：
    # 完整运行 — 生成所有资产
    python3 run_assets.py --blueprint <蓝图.json>

    # 部分运行 — 仅重新生成指定资产
    python3 run_assets.py --blueprint <蓝图.json> \
        --only characters/小王,scenes/破旧宿舍,voices/老李

输出：
    <蓝图名>_asset_YYYYMMDD_HHMMSS.json（与蓝图同目录）
"""

import argparse
import json
import os
import re
import sys
import time
import threading

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import (
    platform_llm_chat, platform_llm_vision,
    platform_image_create, platform_tts_minimax, platform_tts_elevenlabs,
    platform_tos_upload,
    platform_face_group_create, platform_face_asset_upload,
)

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

# ── 常量 ────────────────────────────────────────────────────────────────

MAX_RETRY = 2          # auto-retry count (total attempts = 1 + MAX_RETRY = 3)
POLL_INTERVAL = 5      # seconds between image task polls
TASK_TIMEOUT = 900     # 15 minutes — primary poll window
TASK_TIMEOUT_EXTENDED = 2700  # 45 minutes — extended poll (check every 30s after primary timeout)
THREAD_WORKERS = 6     # max concurrent threads

# ── 中文检测（语音路由：中文→MiniMax，非中文→ElevenLabs）────────────────

CHINESE_KEYWORDS = {"中文", "普通话", "北京话", "东北话", "四川话", "广东话", "粤语",
                     "上海话", "台湾腔", "闽南语", "客家话", "湖南话", "河南话",
                     "chinese", "mandarin", "cantonese"}


def is_chinese_voice(description: str) -> bool:
    """判断语音描述是否为中文（决定路由 MiniMax / ElevenLabs）。"""
    desc_lower = description.lower()
    for kw in CHINESE_KEYWORDS:
        if kw in desc_lower:
            return True
    return False

# ── 全局状态 ─────────────────────────────────────────────────────────────

_state_lock = threading.Lock()
_state = {}            # the asset tracking JSON, written to disk on each update
_state_path = ""       # path to the asset JSON file
_run_id = ""           # AI call log run ID, e.g. "asset_20260409_140100"


def get_project_dir(blueprint_path: str) -> str:
    """获取项目目录（蓝图文件的父目录）。"""
    return os.path.dirname(os.path.abspath(blueprint_path))


def get_product_name_from_blueprint(blueprint_path: str) -> str:
    """从蓝图 JSON 中提取产品名称。"""
    try:
        with open(blueprint_path, "r", encoding="utf-8") as f:
            data = safe_json_load(f)
        bp = data.get("blueprint", data)
        return bp.get("product", {}).get("name", "unknown")
    except Exception:
        return "unknown"


def init_state(blueprint_path: str, tasks: dict) -> str:
    """初始化状态文件。返回状态文件路径。"""
    global _state, _state_path

    project_dir = get_project_dir(blueprint_path)
    product_name = get_product_name_from_blueprint(blueprint_path)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _state_path = os.path.join(project_dir, f"{product_name}_asset_{ts}.json")

    total = sum(
        len(items) * 2  # prompt_task + asset_task per item
        for items in tasks.values()
    )

    _state = {
        "blueprint_source": os.path.abspath(blueprint_path),
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "finished_at": "",
        "total_tasks": total,
        "completed_tasks": 0,
        "status": "running",
        "tasks": {},
    }
    # 从任务字典初始化所有类别
    for cat, items in tasks.items():
        _state["tasks"][cat] = {}
    flush_state()
    return _state_path


def flush_state():
    """将当前状态写入磁盘（线程安全）。"""
    with _state_lock:
        with open(_state_path, "w", encoding="utf-8") as f:
            json.dump(_state, f, ensure_ascii=False, indent=2)


def update_task(category: str, name: str, phase: str, data: dict):
    """更新任务条目并写入磁盘。

    category: 'characters' | 'scenes' | 'voices'
    name: asset name / character name
    phase: 'prompt_task' | 'asset_task'
    data: dict to merge into the phase entry
    """
    with _state_lock:
        if name not in _state["tasks"][category]:
            _state["tasks"][category][name] = {}
        entry = _state["tasks"][category][name]

        if phase not in entry:
            entry[phase] = {}
        entry[phase].update(data)

        # 统计已完成任务数
        completed = 0
        for cat in _state["tasks"]:
            for _, item in _state["tasks"][cat].items():
                for p in ("prompt_task", "asset_task"):
                    if item.get(p, {}).get("status") in ("success", "failed"):
                        completed += 1
        _state["completed_tasks"] = completed

    flush_state()


# ── 日志 ──────────────────────────────────────────────────────────────────

_log_lock = threading.Lock()
_log_file = None

def init_log_file(project_dir: str):
    """在 project_dir/logs/ 下初始化日志文件。"""
    global _log_file, _run_id
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _run_id = f"asset_{ts}"
    log_path = os.path.join(log_dir, f"{_run_id}.log")
    _log_file = open(log_path, "w", encoding="utf-8")

def log(msg: str):
    with _log_lock:
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        print(line, file=sys.stderr, flush=True)
        if _log_file:
            _log_file.write(line + "\n")
            _log_file.flush()


# ── AI 调用日志 ──────────────────────────────────────────────────────────────

def _sanitize_filename(s: str) -> str:
    """将资产名称转换为安全的文件名部分（保留中文，替换特殊字符）。"""
    return re.sub(r'[^\w\u4e00-\u9fff-]', '_', s).strip('_') or 'unknown'


def _save_ai_log(step: str, call_type: str, input_data: dict, output_data: dict,
                 duration_ms: int, status: str, asset_name: str = None, model: str = None):
    """保存一条 AI 调用的结构化日志到 {project_dir}/logs/ 目录。

    线程安全：使用绝对路径写入独立 JSON 文件，不依赖共享句柄。
    异常安全：内部捕获所有异常，仅打印警告，不影响主流程。
    """
    try:
        # 确定 project_dir（从 _state_path 推导）
        project_dir = os.path.dirname(_state_path) if _state_path else None
        if not project_dir:
            return
        log_dir = os.path.join(project_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)

        run_id = _run_id or "asset_unknown"
        safe_asset = _sanitize_filename(asset_name) if asset_name else ""
        safe_step = _sanitize_filename(step)

        # 构建文件名: {run_id}_{step}_{call_type}.json
        filename = f"{run_id}_{safe_step}_{call_type}.json"
        filepath = os.path.join(log_dir, filename)

        entry = {
            "run_id": run_id,
            "skill": "asset-generator",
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


# ── JSON 辅助函数 ─────────────────────────────────────────────────────────────

def sanitize_json_string(s: str) -> str:
    s = s.replace("\u201c", '\\"').replace("\u201d", '\\"')
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\uff1a", ":").replace("\uff0c", ",")
    s = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', s)
    return s

def safe_json_loads(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(sanitize_json_string(text))

def safe_json_load(fh):
    return safe_json_loads(fh.read())

def extract_json_from_response(text: str):
    text = text.strip()
    if text.startswith("{") or text.startswith("["):
        try:
            return safe_json_loads(text)
        except json.JSONDecodeError:
            pass
    for pat in [r'```json\s*\n(.*?)```', r'```\s*\n(.*?)```']:
        m = re.search(pat, text, re.DOTALL)
        if m:
            try:
                return safe_json_loads(m.group(1).strip())
            except json.JSONDecodeError:
                continue
    # 降级：处理未闭合的 ```json 围栏（LLM 输出被截断）
    m = re.search(r'```json\s*\n(.*)', text, re.DOTALL)
    if m:
        fragment = m.group(1).strip().rstrip('`').strip()
        try:
            return safe_json_loads(fragment)
        except json.JSONDecodeError:
            for suffix in ['"}', '}', ']}']:
                try:
                    return safe_json_loads(fragment + suffix)
                except json.JSONDecodeError:
                    continue
    raise ValueError(f"Cannot extract JSON from LLM response:\n{text[:500]}")


# ── LLM 调用 ─────────────────────────────────────────────────────────────────

def call_llm(system_prompt: str, user_prompt: str) -> str:
    """调用 LLM API（通过平台接管）。"""
    model = os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", ""))
    return platform_llm_chat(
        system_prompt, user_prompt,
        model=model or None,
        temperature=0.7,
        max_tokens=64000,
        max_retries=MAX_RETRY + 1,
    )


# ── 图片识别（Vision LLM）──────────────────────────────────────────────

def _is_valid_image_url(url: str) -> bool:
    """检查是否为正式的图片 URL（非资产 ID 或编码）。"""
    return isinstance(url, str) and url.startswith("http")


def understand_image(image_url: str, prompt: str = None) -> str:
    """调用 vision LLM 识别图片内容（通过平台接管），返回描述文本。"""
    if prompt is None:
        prompt = "请用中文简要描述这张图片的内容，不超过150字。"
    model = os.environ.get("IMAGE_UNDERSTAND_MODEL", "gemini-3-flash-preview")
    return platform_llm_vision(
        image_url, prompt,
        model=model or None,
        max_retries=MAX_RETRY + 1,
    )


# ── 图片生成 ─────────────────────────────────────────────────────────

def generate_image(prompt: str, aspect: str = "9:16", ref_images: list = None) -> str:
    """生成一张图片（通过平台接管）。返回 URL 或空字符串。"""
    model = os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", ""))
    project_id = os.environ.get("ASSET_IMAGE_PROJECT_ID", os.environ.get("IMAGE_GENERATE_PROJECT_ID", ""))

    try:
        url = platform_image_create(
            prompt=prompt,
            aspect=aspect,
            ref_images=ref_images,
            project_id=project_id or None,
            model=model or None,
        )
        return url
    except Exception as e:
        log(f"    图片生成错误: {e}")
        return ""


# ── 语音生成（自动路由：中文→MiniMax，非中文→ElevenLabs）────────────────

def generate_voice(voice_desc: str, voice_name: str, sample_text: str = "") -> dict:
    """生成语音音色。根据 voice_desc 自动路由：
    - 中文 → MiniMax Voice Design API
    - 非中文 → ElevenLabs Design a Voice API

    流程：设计音色 → 保存本地 MP3 → 上传 TOS → (MiniMax)删除远端 voice → 删除本地文件。
    返回 {voice_id, audio_url} 或空字典。
    """
    use_chinese = is_chinese_voice(voice_desc)
    provider = "minimax" if use_chinese else "elevenlabs"
    log(f"    语音路由: {provider} (中文={use_chinese})")

    if provider == "minimax":
        return _generate_voice_minimax(voice_desc, voice_name, sample_text)
    else:
        return _generate_voice_elevenlabs(voice_desc, voice_name, sample_text)


def _get_voice_local_dir() -> str:
    """获取语音本地暂存目录：项目目录/asset/voice/"""
    project_dir = os.path.dirname(_state_path) if _state_path else os.path.expanduser(os.environ.get("MEDIA_PROJECT_DIR", "~/.openclaw/media/project"))
    local_dir = os.path.join(project_dir, "asset", "voice")
    os.makedirs(local_dir, exist_ok=True)
    return local_dir


def _generate_voice_minimax(voice_desc: str, voice_name: str, sample_text: str = "") -> dict:
    """MiniMax Voice Design API 生成中文语音（通过平台接管）。"""
    result = platform_tts_minimax(voice_desc, sample_text)
    if not result:
        return {}

    voice_id = result.get("voice_id", "")
    audio_bytes = result.get("audio_bytes", b"")
    if not audio_bytes:
        return {}

    log(f"    MiniMax 预览: {voice_id} ({len(audio_bytes)} 字节)")

    # 保存到项目目录/asset/voice/
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', voice_name)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"minimax_{safe_name}_{ts}.mp3"
    local_dir = _get_voice_local_dir()
    local_path = os.path.join(local_dir, filename)
    with open(local_path, "wb") as f:
        f.write(audio_bytes)
    log(f"    已保存到本地: {local_path} ({len(audio_bytes)} 字节)")

    # 上传 TOS
    tos_key = f"asset-generator/voices/{filename}"
    cdn_url = upload_to_tos(local_path, tos_key)

    # 上传成功后删除本地文件
    if cdn_url:
        try:
            os.remove(local_path)
            log(f"    本地文件已删除: {local_path}")
        except Exception:
            pass
        return {"voice_id": voice_id, "audio_url": cdn_url}
    else:
        log(f"    TOS 上传失败，使用本地路径")
        return {"voice_id": voice_id, "audio_url": local_path}


def _generate_voice_elevenlabs(voice_desc: str, voice_name: str, sample_text: str = "") -> dict:
    """ElevenLabs Design a Voice API 生成非中文语音（通过平台接管）。"""
    result = platform_tts_elevenlabs(voice_desc, sample_text)
    if not result:
        return {}

    voice_id = result.get("voice_id", "")
    audio_bytes = result.get("audio_bytes", b"")
    if not audio_bytes:
        return {}

    log(f"    ElevenLabs 预览: {voice_id} ({len(audio_bytes)} 字节)")

    # 保存到项目目录/asset/voice/
    safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', voice_name)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"elevenlabs_{safe_name}_{ts}.mp3"
    local_dir = _get_voice_local_dir()
    local_path = os.path.join(local_dir, filename)
    with open(local_path, "wb") as f:
        f.write(audio_bytes)
    log(f"    已保存到本地: {local_path} ({len(audio_bytes)} 字节)")

    # 上传 TOS
    tos_key = f"asset-generator/voices/{filename}"
    cdn_url = upload_to_tos(local_path, tos_key)

    # 上传成功后删除本地文件
    if cdn_url:
        try:
            os.remove(local_path)
            log(f"    本地文件已删除: {local_path}")
        except Exception:
            pass
        return {"voice_id": voice_id, "audio_url": cdn_url}
    else:
        log(f"    TOS 上传失败，使用本地路径")
        return {"voice_id": voice_id, "audio_url": local_path}


# ── TOS 上传 ───────────────────────────────────────────────────────────────

def upload_to_tos(local_path: str, tos_key: str) -> str:
    """上传文件到 TOS（通过平台接管）。返回 CDN URL 或空字符串。"""
    return platform_tos_upload(local_path, tos_key, max_retries=MAX_RETRY + 1)


# ── 提示词模板 ─────────────────────────────────────────────────────────

PROMPT_SYSTEM_IMAGE = """你是一位专业的AI图像提示词工程师。
你负责为 AI 图像生成编写精确、详细的提示词。
始终以有效的 JSON 格式回复。JSON 之外不要有任何多余文字。"""

PROMPT_SYSTEM_VOICE_ZH = """你是一位专业的短视频广告语音资产提示词工程师。
你负责为 AI 语音合成编写精确、详细的音色描述。
始终以有效的 JSON 格式回复。JSON 之外不要有任何多余文字。"""

PROMPT_SYSTEM_VOICE_EN = """You are a professional voice design prompt engineer for short video ads.
You write precise, detailed voice/timbre descriptions for AI text-to-speech voice design.
Always reply in valid JSON format. No extra text outside the JSON."""

def build_character_prompt_request(char: dict, style: dict, visual_style: str) -> str:
    return f"""为一个角色生成 AI 图像生成提示词（角色设计参考图）。

角色信息：
- 名称：{char.get('name', '')}
- 国籍/民族：{char.get('nationality', char.get('ethnicity', '从上下文推断'))}
- 描述：{char.get('description', '')}
- 服装造型：{char.get('wardrobe', '')}
- 性格特征：{char.get('personality', '')}

画面风格：{visual_style}

## 风格判断

根据上方「角色信息」和「画面风格」判断类型，选择对应模板：
- 真人写实类（写实、超写实、高清、真实、实拍、真人、社交媒体原生、UGC、手机拍摄等）→ 使用【真人写实角色模板】
- 非真人或非写实类（角色为末日战警、火焰巨兽、禅师老虎、可爱的海狸夫人，或风格为二次元、毛毡、定格动画、超现实、像素风等）→ 使用【非真人或非写实角色模板】

---

## 【真人写实角色模板】

提示词应按以下结构组织，每个类别信息独占一行，使用"- "开头，包含该类别标题，且标记为"固定输出内容"的内容不可更改：

1. 布局（固定输出内容）：图片左侧为正面脸部特写，图片右侧为全身三视图（正/侧/背）。
2. 人物描述（根据角色信息生成）：【开头写明国籍/民族，年龄，之后给出一个审美定调短语和视觉身份类比（如"精致美丽"、"儒雅沉稳"、"服装广告平面模特"、"商业杂志封面人物"等等），然后描述面部轮廓、五官、发型发色、体型身材、气质等】。
3. 服装造型（根据角色信息生成）：【描述服装的颜色、材质、搭配细节、鞋子、配饰等】。
4. 背景（固定输出内容）：干净的白色或浅灰色。
5. 画面整体风格（固定输出内容）：原始、不完美、真实、社交媒体原生感、低成本制作。
6. 拍摄风格（固定输出内容）：手机设备拍摄感。
7. 光线风格（固定输出内容）：整体光线明亮、光线充足、脸部光线明亮、无明显阴影、无反光、不要AI完美打光、不要影棚灯光。
8. 人物风格（固定输出内容）：不要数字人、自然的皮肤纹理，皮肤干爽无油光，皮肤健康无痘。
9. 文字（固定输出内容）：无任何说明文字、无标签。

---

## 【非真人或非写实角色模板】

提示词应按以下结构组织，每个类别信息独占一行，使用"- "开头，包含该类别标题，且标记为"固定输出内容"的内容不可更改：

1. 布局（固定输出内容）：角色设计参考图。图片左侧为正面特写，图片右侧为全身三视图（正/侧/背）。
2. 角色描述（根据角色信息和画面风格生成）：【开头用符合该风格的定调词描述角色（如"日系美少女"、"Q版萌系角色"、"毛毡小人偶"、"赛博朋克机械战士"等），然后用该风格的视觉语言描述面部特征、发型发色、体型比例、整体气质】。
3. 服装/外观造型（根据角色信息生成）：【用该风格的视觉语言描述服装或外观（如"颜色"、"材质表现"、"搭配细节"等）】。
4. 背景（固定输出内容）：干净的白色或浅灰色。
5. 画面整体风格（根据画面风格生成）：【{visual_style}，准确描述该风格的艺术特征（如"日系赛璐璐动画风"、"定格毛毡动画质感"、"皮克斯风格3D动画"等）】。
6. 表现技法（根据画面风格生成）：【描述该风格的具体表现方式，如上色方式、描边特征、材质呈现、笔触/表面处理或制作工艺（如"平涂赛璐璐着色、清晰描边"、"手工毛毡材质、缝线细节可见"、"3D卡通材质表现、表面光洁"等）】。
7. 光线风格（根据画面风格生成）：【描述符合该风格的光线处理方式（如"动画式平面打光"、"柔和漫射光、无硬阴影"、"戏剧性明暗对比"等）】。
8. 角色风格（根据画面风格生成）：【描述该风格下角色的质感和视觉特征（如"动画比例、大而有神的眼睛、精细发丝分组"、"毛毡圆润造型、手工缝制质感"等）】。
9. 文字（固定输出内容）：无任何说明文字、无标签。

---

注意：
- 提示词必须是纯视觉画面描述，不要出现角色名字、性格、行为、故事情节等非视觉信息
- 根据"真人写实"或"非真人或非写实"风格选择对应模板，如没有明确风格则默认使用【真人写实角色模板】
- 输出提示词必须遵守选择的模板的格式，每个类别信息独占一行，使用"- "开头，包含该类别标题。
- 模板中标记为"固定输出内容"的条目的内容需直接使用不可更改，只有标记为"根据xxx生成"的条目的内容由你来编辑。
- 对光线和色调的描述中禁止出现：温馨的、暖橘色、深棕色、温暖色调，暖黄色，这类会导致产出图片偏黄色的表述。
- 光线要求：画面光线必须是整体自然明亮的，就算环境是夜晚、黄昏、或无光环境，画面也必须是明亮清晰的。因为我们制作的图片用于商业场景，所以不能有昏暗的场景。

返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""

def build_scene_prompt_request(scene: dict, style: dict, visual_style: str) -> str:
    return f"""为一个场景生成 AI 图像生成提示词。

场景信息：
- 名称：{scene.get('name', '')}
- 描述：{scene.get('description', '')}
- 色调氛围：{scene.get('color_tone', '')}
- 关键道具：{json.dumps(scene.get('key_props', []), ensure_ascii=False)}

画面风格：{visual_style}

## 风格判断

根据上方「场景信息」和「画面风格」判断类型，选择对应的输出提示词模板：
- 如果是写实类（写实、超写实、高清、真实、实拍、真人、社交媒体原生、UGC、手机拍摄等）→ 使用【写实场景模板】
- 如果是非写实类（二次元、动画、卡通、毛毡、定格动画、赛博朋克、超现实、像素风、插画等）→ 使用【非写实场景模板】

---

## 【写实场景模板】

提示词应按以下结构组织，每个类别信息独占一行，使用"- "开头，包含该类别标题，且标记为"固定输出内容"的内容不可更改：

1. 类型（固定输出内容）：一个场景照片。
2. 场景描述（根据场景信息生成）：写明室内/室外、场景的类型和氛围（如"室外繁华的现代城市街道环境"、"温馨狭小的出租屋卧室"、"空旷冷清的地下停车场"），色调氛围，描述空间布局，将关键道具自然融入描述，此外可再补充一些符合场景的细节要素来增加场景真实感（如：背景中的路人、路边的长椅、地面上的落叶等等）。
3. 画面整体风格（固定输出内容）：真实、社交媒体原生感。
4. 拍摄风格（固定输出内容）：手机拍摄质感。
5. 场景风格（固定输出内容）：画面细节丰富，背景有些许杂物以增强真实感。
6. 光线风格（固定输出内容）：画面整体自然明亮、无明显阴影、不要AI完美打光、不要影棚灯光。
7. 文字与边框（固定输出内容）：图片中没有任何文字说明、无标签、无注释，无边框、无相框、无取景器框。

---

## 【非写实场景模板】

提示词应按以下结构组织，每个类别信息独占一行，使用"- "开头，包含该类别标题，且标记为"固定输出内容"的内容不可更改：

1. 类型（固定输出内容）：一张场景图。
2. 场景描述（根据场景信息和画面风格生成）：【写明室内/室外、场景的类型和氛围（如"室外繁华的现代城市街道环境"、"温馨狭小的出租屋卧室"、"空旷冷清的地下停车场"），色调氛围，描述空间布局，将关键道具自然融入描述，此外可再补充一些符合场景的细节要素来增加场景真实感（如：背景中的路人、路边的长椅、地面上的落叶等等）】。
3. 画面整体风格（根据画面风格生成）：【{visual_style}，准确描述该风格的艺术特征】。
4. 表现技法（根据画面风格生成）：【描述该风格的具体表现方式，如上色方式、描边特征、材质呈现、笔触/表面处理或制作工艺（如"平涂赛璐璐着色、清晰描边"、"手工毛毡材质、缝线细节可见"、"3D卡通材质表现、表面光洁"等）】。
5. 场景风格（根据画面风格生成）：【描述该风格下场景的质感和氛围特征】。
6. 光线风格（根据画面风格生成）：【描述符合该风格的光线处理方式】。
7. 文字与边框（固定输出内容）：图片中没有任何文字说明、无标签、无注释，无边框、无相框、无取景器框。

---

注意：
- 根据"写实"或"非写实"风格选择对应模板，如没有明确风格则默认使用【写实场景模板】
- 输出提示词必须遵守选择的模板的格式，每个类别信息独占一行，使用"- "开头，包含该类别标题。
- 模板中标记为"固定输出内容"的条目的内容需直接使用不可更改，只有标记为"根据xxx生成"的条目的内容由你来编辑。
- 提示词必须是纯视觉画面描述，不要出现故事情节等非视觉信息。
- 对光线和色调的描述中禁止出现：温馨的、暖橘色、深棕色、温暖色调，暖黄色等，这类会导致产出图片偏黄色的表述。
- 光线要求：画面光线必须是整体自然明亮的，就算环境是夜晚、黄昏、或无光环境，画面也必须是明亮清晰的。因为我们制作的图片用于商业场景，所以不能有昏暗的场景。
- 对场景的表述禁止使用：简约、极简风格等词语，这类词语会导致环境过于简单而缺乏真实感，只有完全空旷的空间才能用极简场景描述，并删减掉丰富细节等描写词。


返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""

def build_prop_prompt_request(prop: dict, style: dict, visual_style: str) -> str:
    return f"""你是一位顶级的AI生图提示词工程师。根据以下道具信息，生成道具展示图三视图的提示词。

道具信息：
- 名称：{prop.get('name', '')}
- 描述：{prop.get('description', '')}

画面风格：{visual_style}

提示词参考模板：
参考图中的[道具名称或描述]，生成三等分屏构图的[画面风格（根据画面风格确定：如写实摄影、3d卡通等）]三视图。道具为[道具名称或描述]。左侧为[道具名称或描述]的正面高清照片、中间为[道具名称或描述]的侧面高清照片，右侧为[道具名称或描述]的背面高清照片。展现[根据实际道具进行细节描述。如：xxx的真实材质及xxx的细节]。纯白或浅灰背景，影棚柔光。无人物，无说明文字、无标签或水印。8k分辨率。

要求：
- 提示词必须忠实还原产品的真实外观、颜色、材质、细节
- 对光线和色调的描述中禁止出现：温馨的、暖橘色、深棕色、温暖色调，暖黄色等，这类会导致产出图片偏黄色的表述。
- 光线要求：画面光线必须是整体自然明亮的，就算环境是夜晚、黄昏、或无光环境，画面也必须是明亮清晰的。因为我们制作的图片用于商业场景，所以不能有昏暗的场景。
- 请根据参考图的实际内容来描述材质和细节，不要凭空编造
- 必须遵守提示词参考模板格式进行输出，保持模板内容不变只替换[]括号中的内容

返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""

def build_product_hero_prompt_request(product_name: str, product_description: str,
                                      selected_images: list = None) -> str:
    """构建产品主图（三视图）的 image prompt 生成请求。"""
    img_info = ""
    if selected_images:
        lines = []
        for img in selected_images:
            lines.append(f"- {img.get('name', '')}（{img.get('type', '')}）：{img.get('description', '')}")
        img_info = "\n".join(lines)

    ref_section = f"""- 参考图概况：
{img_info}""" if img_info else ""

    return f"""你是一位顶级的AI生图提示词工程师。根据以下产品信息，生成产品展示图三视图的提示词。

产品信息：
- 产品名称：{product_name}
- 产品描述：{product_description}
{ref_section}

提示词参考模板：
参考图中的[产品名或产品类型]，生成三等分屏构图的写实产品摄影三视图。产品为[产品名与产品描述]。左侧为[产品名或产品类型]的正面高清照片、中间为[产品名或产品类型]的侧面高清照片，右侧为[产品名或产品类型]的背面高清照片。展现[如：xxx的真实材质及xxx的细节]。纯白或浅灰背景，影棚柔光。无人物，无说明文字、无标签或水印。8k分辨率。

注意：
- 如果产品属于服饰类（如上衣、裤子、外套、礼服等），必须在提示词中加上"衣服穿在立裁人台上展示"
- 对光线和色调的描述中禁止出现：温馨的、暖橘色、深棕色、温暖色调，暖黄色等，这类会导致产出图片偏黄色的表述。
- 光线要求：画面光线必须是整体自然明亮的，就算环境是夜晚、黄昏、或无光环境，画面也必须是明亮清晰的。因为我们制作的图片用于商业场景，所以不能有昏暗的场景。
- 如果不是服装，则调整为适合该产品的展示方式
- 提示词必须忠实还原产品的真实外观、颜色、材质、细节
- 请根据参考图的实际内容来描述材质和细节，不要凭空编造
- 必须遵守提示词参考模板格式进行输出，保持模板内容不变只替换[]括号中的内容

返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""

def build_voice_prompt_request(voice: dict) -> tuple:
    """构建音色描述的 LLM 请求。
    返回 (system_prompt, user_prompt) 元组。
    根据 voice description 判断语种：中文→中文 prompt，非中文→纯英文 prompt。
    """
    voice_desc = voice.get('description', '')
    use_chinese = is_chinese_voice(voice_desc)
    voice_prompt_lang = "zh" if use_chinese else "en"

    if voice_prompt_lang == "zh":
        sys_prompt = PROMPT_SYSTEM_VOICE_ZH
        user_prompt = f"""为 AI 语音合成生成一段音色/声线描述。

音色信息：
- 角色：{voice.get('character', '')}
- 描述：{voice_desc}

要求：
1. 语种：主要语言（如普通话）
2. 口音：方言（如四川方言、标准普通话）
3. 性别：男性或女性
4. 年龄段：大致年龄
5. 音质与能量：声音质感、能量水平、情感范围
6. 说话风格：语速、节奏、独特模式

返回 JSON：{{"voice_description": "<中文描述>", "voice_name": "<简短命名>"}}"""
    else:
        sys_prompt = PROMPT_SYSTEM_VOICE_EN
        user_prompt = f"""Generate a voice/timbre description for AI text-to-speech voice design.

Voice info:
- Character: {voice.get('character', '')}
- Description: {voice_desc}

Requirements:
1. Language: specify the primary language (e.g., English, Vietnamese, Japanese)
2. Accent: specify accent or dialect (e.g., American English, British English, Southern drawl)
3. Gender: male or female
4. Age range: approximate age (e.g., young adult 20-25, middle-aged 40-50)
5. Voice quality & energy: describe timbre, energy level, emotional range
6. Speaking style: pace, rhythm, any unique speech patterns

IMPORTANT: The output voice_description MUST be written entirely in English. Do NOT use any Chinese characters.

Return JSON: {{"voice_description": "<English description>", "voice_name": "<short_name>"}}"""

    return sys_prompt, user_prompt


# ── 核心：处理单个资产（提示词 + 生成）────────────────────────────

def process_character(name: str, char: dict, style: dict, visual_style: str):
    """单个角色完整流水线：生成提示词 → 生成图片。"""
    cat = "characters"

    # Phase 1: Generate prompt (reuse from blueprint if exists)
    existing_prompt = char.get("image_prompt", "")
    if existing_prompt:
        image_prompt = existing_prompt
        update_task(cat, name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 复用蓝图已有提示词 ({len(image_prompt)} 字符)")
    else:
        log(f"[{cat}/{name}] 正在生成提示词...")
        update_task(cat, name, "prompt_task", {
            "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        _char_user_prompt = build_character_prompt_request(char, style, visual_style)
        _llm_t0 = time.time()
        try:
            resp = call_llm(PROMPT_SYSTEM_IMAGE, _char_user_prompt)
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            data = extract_json_from_response(resp)
            image_prompt = data.get("image_prompt", "")
            _save_ai_log(
                step=f"character_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _char_user_prompt},
                output_data={"raw": resp, "parsed": data},
                duration_ms=_llm_dur, status="success", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "success",
                "image_prompt": image_prompt,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ✅ 提示词就绪 ({len(image_prompt)} 字符)")
        except Exception as e:
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            _save_ai_log(
                step=f"character_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _char_user_prompt},
                output_data={"error": str(e)},
                duration_ms=_llm_dur, status="failed", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "failed", "error": str(e),
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            update_task(cat, name, "asset_task", {
                "status": "failed", "error": "prompt generation failed",
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ❌ 提示词生成失败: {e}")
            return

    # Phase 2: Generate image
    log(f"[{cat}/{name}] 正在生成图片 (16:9)...")
    update_task(cat, name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9")
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"character_{name}_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "params": {"aspect": "16:9"}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur, status="success" if url else "failed", asset_name=name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, name, "asset_task", {
            "status": "success", "image_url": url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 图片: {url[:80]}")
    else:
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "image generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ 图片生成失败")


def process_scene(name: str, scene: dict, style: dict, visual_style: str, cat: str = "scenes"):
    """单个场景/道具/品牌素材/截图/贴纸完整流水线：生成提示词 → 生成图片。"""

    # Phase 1: Generate prompt (reuse from blueprint if exists)
    existing_prompt = scene.get("image_prompt", "")
    if existing_prompt:
        image_prompt = existing_prompt
        update_task(cat, name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 复用蓝图已有提示词 ({len(image_prompt)} chars)")
    else:
        log(f"[{cat}/{name}] Generating prompt...")
        update_task(cat, name, "prompt_task", {
            "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        _scene_user_prompt = build_scene_prompt_request(scene, style, visual_style)
        _llm_t0 = time.time()
        try:
            resp = call_llm(PROMPT_SYSTEM_IMAGE, _scene_user_prompt)
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            data = extract_json_from_response(resp)
            image_prompt = data.get("image_prompt", "")
            _save_ai_log(
                step=f"{cat}_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _scene_user_prompt},
                output_data={"raw": resp, "parsed": data},
                duration_ms=_llm_dur, status="success", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "success",
                "image_prompt": image_prompt,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ✅ Prompt ready ({len(image_prompt)} chars)")
        except Exception as e:
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            _save_ai_log(
                step=f"{cat}_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _scene_user_prompt},
                output_data={"error": str(e)},
                duration_ms=_llm_dur, status="failed", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "failed", "error": str(e),
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            update_task(cat, name, "asset_task", {
                "status": "failed", "error": "prompt generation failed",
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ❌ Prompt failed: {e}")
            return

    # Phase 2: Generate image (1:1 for quad-grid layout)
    log(f"[{cat}/{name}] Generating image (16:9)...")
    update_task(cat, name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9")
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"{cat}_{name}_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "params": {"aspect": "16:9"}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur, status="success" if url else "failed", asset_name=name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, name, "asset_task", {
            "status": "success", "image_url": url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ Image: {url[:80]}")
    else:
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "image generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ 图片生成失败")


def process_prop(name: str, prop: dict, style: dict, visual_style: str):
    """单个道具完整流水线：生成提示词 → 生成图片。"""
    cat = "props"

    # Phase 1: 生成提示词 (reuse from blueprint if exists)
    existing_prompt = prop.get("image_prompt", "")
    if existing_prompt:
        image_prompt = existing_prompt
        update_task(cat, name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 复用蓝图已有提示词 ({len(image_prompt)} 字符)")
    else:
        log(f"[{cat}/{name}] 正在生成提示词...")
        update_task(cat, name, "prompt_task", {
            "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        _prop_user_prompt = build_prop_prompt_request(prop, style, visual_style)
        _llm_t0 = time.time()
        try:
            resp = call_llm(PROMPT_SYSTEM_IMAGE, _prop_user_prompt)
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            data = extract_json_from_response(resp)
            image_prompt = data.get("image_prompt", "")
            _save_ai_log(
                step=f"prop_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _prop_user_prompt},
                output_data={"raw": resp, "parsed": data},
                duration_ms=_llm_dur, status="success", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "success",
                "image_prompt": image_prompt,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ✅ 提示词就绪 ({len(image_prompt)} 字符)")
        except Exception as e:
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            _save_ai_log(
                step=f"prop_{name}_llm", call_type="llm",
                input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _prop_user_prompt},
                output_data={"error": str(e)},
                duration_ms=_llm_dur, status="failed", asset_name=name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, name, "prompt_task", {
                "status": "failed", "error": str(e),
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            update_task(cat, name, "asset_task", {
                "status": "failed", "error": "prompt generation failed",
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{name}] ❌ 提示词生成失败: {e}")
            return

    # Phase 2: 生成图片 (16:9 道具设计参考图)
    log(f"[{cat}/{name}] 正在生成图片 (16:9)...")
    update_task(cat, name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9")
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"prop_{name}_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "params": {"aspect": "16:9"}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur, status="success" if url else "failed", asset_name=name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, name, "asset_task", {
            "status": "success", "image_url": url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 图片: {url[:80]}")
    else:
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "image generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ 图片生成失败")


def process_voice(char_name: str, voice: dict, cat_override: str = "voices"):
    """单个音色完整流水线：生成提示词 → 生成音频。"""
    cat = cat_override

    # Phase 1: Generate prompt (reuse from blueprint if exists)
    existing_prompt = voice.get("voice_prompt", "")
    if existing_prompt:
        voice_prompt = existing_prompt
        voice_name = char_name
        update_task(cat, char_name, "prompt_task", {
            "status": "success",
            "voice_prompt": voice_prompt,
            "voice_name": voice_name,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{char_name}] ✅ 复用蓝图已有提示词")
    else:
        log(f"[{cat}/{char_name}] 正在生成提示词...")
        update_task(cat, char_name, "prompt_task", {
            "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        _voice_sys_prompt = ""
        _voice_user_prompt = ""
        _llm_t0 = time.time()
        try:
            _voice_sys_prompt, _voice_user_prompt = build_voice_prompt_request(voice)
            _llm_t0 = time.time()
            resp = call_llm(_voice_sys_prompt, _voice_user_prompt)
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            data = extract_json_from_response(resp)
            voice_prompt = data.get("voice_description", "")
            voice_name = data.get("voice_name", char_name)
            _save_ai_log(
                step=f"voice_{char_name}_llm", call_type="llm",
                input_data={"system_prompt": _voice_sys_prompt, "user_prompt": _voice_user_prompt},
                output_data={"raw": resp, "parsed": data},
                duration_ms=_llm_dur, status="success", asset_name=char_name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, char_name, "prompt_task", {
                "status": "success",
                "voice_prompt": voice_prompt,
                "voice_name": voice_name,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{char_name}] ✅ 提示词就绪")
        except Exception as e:
            _llm_dur = int((time.time() - _llm_t0) * 1000)
            _save_ai_log(
                step=f"voice_{char_name}_llm", call_type="llm",
                input_data={"system_prompt": _voice_sys_prompt, "user_prompt": _voice_user_prompt},
                output_data={"error": str(e)},
                duration_ms=_llm_dur, status="failed", asset_name=char_name,
                model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
            )
            update_task(cat, char_name, "prompt_task", {
                "status": "failed", "error": str(e),
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            update_task(cat, char_name, "asset_task", {
                "status": "failed", "error": "prompt generation failed",
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            log(f"[{cat}/{char_name}] ❌ 提示词生成失败: {e}")
            return

    # Phase 2: Generate voice
    log(f"[{cat}/{char_name}] 正在生成语音...")
    update_task(cat, char_name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _voice_t0 = time.time()
    result = generate_voice(voice_prompt, voice_name, "")
    _voice_dur = int((time.time() - _voice_t0) * 1000)
    _voice_provider = "minimax" if is_chinese_voice(voice_prompt) else "elevenlabs"
    if result.get("voice_id"):
        _save_ai_log(
            step=f"voice_{char_name}_voice_gen", call_type="voice_gen",
            input_data={"prompt": voice_prompt, "params": {"provider": _voice_provider, "voice_name": voice_name}},
            output_data={"raw": result, "result_url": result.get("audio_url", ""), "task_id": result.get("voice_id", "")},
            duration_ms=_voice_dur, status="success", asset_name=char_name,
            model=_voice_provider,
        )
        update_task(cat, char_name, "asset_task", {
            "status": "success",
            "voice_id": result["voice_id"],
            "audio_url": result.get("audio_url", ""),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{char_name}] ✅ 语音: {result['voice_id']}")
    else:
        _save_ai_log(
            step=f"voice_{char_name}_voice_gen", call_type="voice_gen",
            input_data={"prompt": voice_prompt, "params": {"provider": _voice_provider, "voice_name": voice_name}},
            output_data={"error": "voice generation failed"},
            duration_ms=_voice_dur, status="failed", asset_name=char_name,
            model=_voice_provider,
        )
        update_task(cat, char_name, "asset_task", {
            "status": "failed", "error": "voice generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{char_name}] ❌ 语音生成失败")


# ── 变体处理函数 ─────────────────────────────────────────────

def build_character_variant_prompt_request(char: dict, style: dict, visual_style: str,
                                            primary_desc: str, primary_img: str) -> str:
    """构建角色变体提示词请求，重点强调相对于主资产的变化。"""
    return f"""为角色变体设计参考图生成一段 AI 图像生成提示词。

这是现有角色的一个变体。提示词应聚焦于相对于主版本的变化。

主角色描述：{primary_desc}
主角色图片 URL（参考用）：{primary_img}

变体信息：
- 名称：{char.get('name', '')}
- 主资产：{char.get('variant_of', '')}
- 变体标签：{char.get('variant_label', '')}
- 变化描述：{char.get('description', '')}
- 新服装造型：{char.get('wardrobe', '')}

画面风格（来自蓝图）：{visual_style}
完整风格信息：{json.dumps(style, ensure_ascii=False)}

要求：
1. 提示词必须融入画面风格 "{visual_style}"
2. 角色必须能被辨认为与主资产是同一个人，但有所描述的变化
3. 格式：角色设计参考图，16:9 宽高比
4. 布局：左侧 = 正面特写肖像；右侧 = 三视图（正面/侧面/背面）
5. 背景：干净的白色或浅灰色
6. 重点描绘变化：新服装、新外观元素等
7. 图片中绝对不能有任何文字、标签、注释。

返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""


def build_scene_variant_prompt_request(scene: dict, style: dict, visual_style: str,
                                        primary_desc: str, primary_img: str, cat: str = "scenes") -> str:
    """构建场景/道具变体提示词请求，重点强调相对于主资产的变化。"""
    return f"""为现有场景/资产的变体生成一段 AI 图像生成提示词。

这是一个变体。提示词应聚焦于相对于主版本的变化。

主资产描述：{primary_desc}
主资产图片 URL（参考用）：{primary_img}

变体信息：
- 名称：{scene.get('name', '')}
- 类别：{cat}
- 主资产：{scene.get('variant_of', '')}
- 变体标签：{scene.get('variant_label', '')}
- 变化描述：{scene.get('description', '')}

画面风格（来自蓝图）：{visual_style}
完整风格信息：{json.dumps(style, ensure_ascii=False)}

要求：
1. 提示词必须融入画面风格 "{visual_style}"
2. 场景/资产必须能被辨认为与主资产是同一个位置/物体，但有所描述的变化
3. 布局：2x2 四宫格（四个面板合成一张图），与主资产相同：
   - 左上 = 主视角（最具视觉冲击力的建立镜头）
   - 右上 = 正面视角（正面直视透视）
   - 左下 = 左侧视角（从左侧看场景）
   - 右下 = 右侧视角（从右侧看场景）
4. 纯场景画面 — 不能有人物、角色或人形
5. 图片中绝对不能有任何文字、标签、注释。纯视觉内容。
6. 不能有边框、相框、取景器框、手机屏幕框 — 图片必须是干净无边框的渲染
7. 重点描绘相对于主版本的变化
8. 宽高比：16:9（宽屏横版）

返回 JSON：{{"image_prompt": "<详细的中文提示词>"}}"""


def process_character_variant(name: str, char: dict, style: dict, visual_style: str,
                               primary_desc: str, primary_img: str):
    """生成角色变体：提示词聚焦变化，图片使用主资产作为参考。"""
    cat = "characters"

    # Phase 1: Generate variant prompt
    log(f"[{cat}/{name}] 正在生成变体提示词（主资产: {char.get('variant_of', '')}）...")
    update_task(cat, name, "prompt_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _variant_user_prompt = build_character_variant_prompt_request(
        char, style, visual_style, primary_desc, primary_img)
    _llm_t0 = time.time()
    try:
        resp = call_llm(PROMPT_SYSTEM_IMAGE, _variant_user_prompt)
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        data = extract_json_from_response(resp)
        image_prompt = data.get("image_prompt", "")
        _save_ai_log(
            step=f"character_{name}_variant_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _variant_user_prompt},
            output_data={"raw": resp, "parsed": data},
            duration_ms=_llm_dur, status="success", asset_name=name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 变体提示词就绪 ({len(image_prompt)} 字符)")
    except Exception as e:
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        _save_ai_log(
            step=f"character_{name}_variant_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _variant_user_prompt},
            output_data={"error": str(e)},
            duration_ms=_llm_dur, status="failed", asset_name=name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, name, "prompt_task", {
            "status": "failed", "error": str(e),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "prompt generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ 变体提示词生成失败: {e}")
        return

    # Phase 2: Generate variant image with primary image as reference
    ref_imgs = [primary_img] if primary_img else None
    log(f"[{cat}/{name}] 正在生成变体图片 (16:9, 参考图={'有' if ref_imgs else '无'})...")
    update_task(cat, name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9", ref_images=ref_imgs)
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"character_{name}_variant_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "reference_images": ref_imgs or [], "params": {"aspect": "16:9"}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur, status="success" if url else "failed", asset_name=name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, name, "asset_task", {
            "status": "success", "image_url": url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ 变体图片: {url[:80]}")
    else:
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "image generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ 变体图片生成失败")


def process_scene_variant(name: str, scene: dict, style: dict, visual_style: str,
                           primary_desc: str, primary_img: str, cat: str = "scenes"):
    """生成场景/道具变体：提示词聚焦变化，图片使用主资产作为参考。"""

    # Phase 1: Generate variant prompt
    log(f"[{cat}/{name}] 正在生成变体提示词（主资产: {scene.get('variant_of', '')}）...")
    update_task(cat, name, "prompt_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _sv_user_prompt = build_scene_variant_prompt_request(
        scene, style, visual_style, primary_desc, primary_img, cat)
    _llm_t0 = time.time()
    try:
        resp = call_llm(PROMPT_SYSTEM_IMAGE, _sv_user_prompt)
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        data = extract_json_from_response(resp)
        image_prompt = data.get("image_prompt", "")
        _save_ai_log(
            step=f"{cat}_{name}_variant_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _sv_user_prompt},
            output_data={"raw": resp, "parsed": data},
            duration_ms=_llm_dur, status="success", asset_name=name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ Variant prompt ready ({len(image_prompt)} chars)")
    except Exception as e:
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        _save_ai_log(
            step=f"{cat}_{name}_variant_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _sv_user_prompt},
            output_data={"error": str(e)},
            duration_ms=_llm_dur, status="failed", asset_name=name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, name, "prompt_task", {
            "status": "failed", "error": str(e),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "prompt generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ Variant prompt failed: {e}")
        return

    # Phase 2: Generate variant image with primary image as reference
    ref_imgs = [primary_img] if primary_img else None
    log(f"[{cat}/{name}] Generating variant image (16:9, ref={'yes' if ref_imgs else 'no'})...")
    update_task(cat, name, "asset_task", {
        "status": "running", "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9", ref_images=ref_imgs)
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"{cat}_{name}_variant_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "reference_images": ref_imgs or [], "params": {"aspect": "16:9"}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur, status="success" if url else "failed", asset_name=name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, name, "asset_task", {
            "status": "success", "image_url": url,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ✅ Variant image: {url[:80]}")
    else:
        update_task(cat, name, "asset_task", {
            "status": "failed", "error": "image generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{name}] ❌ Variant image failed")


# ── 资产识别阶段 ──────────────────────────────────────────────────────


def _build_identify_prompt(item: dict, cat: str, product_name: str) -> str:
    """根据资产类型和已有字段，构建合并识别 prompt（一次视觉 LLM 调用）。"""
    is_product = (cat == "product_images")
    is_user_uploaded = item.get("source", "") not in ("AI设计", "AI生成")
    has_desc = bool(item.get("description", "").strip())

    needs_desc = is_user_uploaded and not has_desc
    needs_type = is_product and is_user_uploaded

    parts = []
    json_fields = {}
    n = 0

    if needs_type:
        n += 1
        parts.append(
            f"{n}. 图片类型：判断这张产品「{product_name}」的图片属于哪种类型"
            "（如：正面全身展示、背面全身展示、细节特写、侧面展示、平铺展示、"
            "演示图、开箱图、效果图、或其他具体类型）。"
        )
        json_fields["type"] = "图片类型"

    if needs_desc:
        n += 1
        parts.append(f"{n}. 内容描述：用中文简要描述图片内容，不超过150字。")
        json_fields["description"] = "内容描述"

    # has_human_face 始终需要
    n += 1
    parts.append(
        f"{n}. 人物识别：图片中是否有露出正脸或侧脸的写实真人人像？"
        "（远处背景中的不算，没有露出脸部的不算，卡通/非写实风格的不算）"
    )
    json_fields["has_human_face"] = True

    header = "请分析这张图片，回答以下问题：\n\n"
    body = "\n".join(parts)
    json_example = json.dumps(json_fields, ensure_ascii=False)
    footer = f"\n\n返回 JSON：{json_example}"

    return header + body + footer


def _sync_ai_urls_to_bp(bp: dict):
    """将 _state 中 AI 生成的 image_url 同步到 bp dict，
    使后续的识别阶段能够访问到这些 URL。"""
    assets = bp.get("assets", {})
    synced = 0
    for cat in ["characters", "scenes", "props"]:
        bp_items = assets.get(cat, bp.get(cat, []))
        state_items = _state["tasks"].get(cat, {})
        for item in bp_items:
            name = item.get("name", "")
            if not name:
                continue
            ref = item.get("reference_image", "")
            if _is_valid_image_url(ref):
                continue  # 已有有效 URL，不覆盖
            state_item = state_items.get(name, {})
            ai_url = state_item.get("asset_task", {}).get("image_url", "")
            if _is_valid_image_url(ai_url):
                item["reference_image"] = ai_url
                synced += 1
    if synced:
        log(f"已同步 {synced} 个 AI 生成资产的 URL 到蓝图内存（供识别阶段使用）")


def _identify_single_asset(item: dict, cat: str, product_name: str, name: str):
    """识别单个图片资产，返回识别结果 dict。"""
    ref_url = item.get("reference_image", "")
    if not _is_valid_image_url(ref_url):
        log(f"[identify/{cat}/{name}] 跳过 — URL 非 HTTP 链接，has_human_face 设为 null")
        return {"has_human_face": None}

    prompt = _build_identify_prompt(item, cat, product_name)
    _vision_model = os.environ.get("IMAGE_UNDERSTAND_MODEL", "gemini-3-flash-preview")
    t0 = time.time()
    try:
        resp = understand_image(ref_url, prompt)
        dur = int((time.time() - t0) * 1000)
        data = extract_json_from_response(resp)
        result = {}

        # has_human_face
        hf = data.get("has_human_face")
        if isinstance(hf, bool):
            result["has_human_face"] = hf
        elif isinstance(hf, str):
            result["has_human_face"] = hf.lower() in ("true", "是", "yes")
        else:
            result["has_human_face"] = False

        # description（仅用户上传 + 原值为空）
        is_user_uploaded = item.get("source", "") not in ("AI设计", "AI生成")
        if is_user_uploaded and not item.get("description", "").strip():
            desc = data.get("description", "")
            if isinstance(desc, str) and desc.strip():
                if len(desc) > 150:
                    desc = desc[:147] + "..."
                result["description"] = desc

        # type（仅产品图 + 用户上传）
        if cat == "product_images" and is_user_uploaded:
            detected_type = data.get("type", "")
            if isinstance(detected_type, str) and detected_type.strip():
                detected_type = detected_type.strip().rstrip("。，：:")
                _TYPE_ALIASES = {"主图": "主体展示图"}
                detected_type = _TYPE_ALIASES.get(detected_type, detected_type)
                result["type"] = detected_type
                # 如果用户原始 type 为空，用 AI 识别的 type 更新 name
                user_type = item.get("type", "").strip()
                if not user_type:
                    result["new_name"] = f"{product_name}-{detected_type}"

        _save_ai_log(
            step=f"identify_{cat}_{name}", call_type="vision_llm",
            input_data={"image_url": ref_url, "prompt": prompt},
            output_data={"raw": resp, "parsed": data},
            duration_ms=dur, status="success", asset_name=name,
            model=_vision_model,
        )
        log(f"[identify/{cat}/{name}] 识别完成 ✅ has_human_face={result.get('has_human_face')}")
        return result
    except Exception as e:
        dur = int((time.time() - t0) * 1000)
        _save_ai_log(
            step=f"identify_{cat}_{name}", call_type="vision_llm",
            input_data={"image_url": ref_url, "prompt": prompt},
            output_data={"error": str(e)},
            duration_ms=dur, status="failed", asset_name=name,
            model=_vision_model,
        )
        log(f"[identify/{cat}/{name}] 识别失败: {e}")
        return {"has_human_face": None}


def identify_all_assets(bp: dict, bp_path: str, product_name: str):
    """Phase 2 完成后调用。并发扫描蓝图中所有图片资产，识别 description/type/has_human_face。
    结果直接写入蓝图 dict 并保存到磁盘。"""
    assets = bp.get("assets", {})
    IMAGE_CATEGORIES = ["characters", "scenes", "props", "brand_assets",
                        "screenshots", "stickers", "product_images"]

    # ── 原始 name 去重（任何类别都可能有空名或同名）──
    _CAT_LABELS = {
        "characters": "角色", "scenes": "场景", "props": "道具",
        "brand_assets": "品牌素材", "screenshots": "截图",
        "stickers": "贴纸", "product_images": "产品图",
    }
    name_changed = False
    for cat in IMAGE_CATEGORIES:
        items = assets.get(cat, bp.get(cat, []))
        seen = {}
        for idx, item in enumerate(items):
            name = item.get("name", "").strip()
            if not name:
                label = _CAT_LABELS.get(cat, cat)
                name = f"{label}-{idx + 1}"
                item["name"] = name
                name_changed = True
            if name in seen:
                seen[name] += 1
                deduped = f"{name}-{seen[name]}"
                log(f"[pre-dedup/{cat}] 原始 name 重复 '{name}' → '{deduped}'")
                item["name"] = deduped
                name_changed = True
            else:
                seen[name] = 1
    if name_changed:
        with open(bp_path, "r", encoding="utf-8") as f:
            raw_pre = safe_json_load(f)
        raw_bp_pre = raw_pre.get("blueprint", raw_pre)
        raw_assets_pre = raw_bp_pre.get("assets", {})
        for cat in IMAGE_CATEGORIES:
            mem_items = assets.get(cat, bp.get(cat, []))
            file_items = raw_assets_pre.get(cat, raw_bp_pre.get(cat, []))
            for mi, fi in zip(mem_items, file_items):
                fi["name"] = mi["name"]
        with open(bp_path, "w", encoding="utf-8") as f:
            json.dump(raw_pre, f, ensure_ascii=False, indent=2)
        log(f"原始 name 去重完成，蓝图已保存")

    # 收集所有需要识别的图片资产
    identify_tasks = []  # [(item_ref, cat, name)]
    for cat in IMAGE_CATEGORIES:
        items = assets.get(cat, bp.get(cat, []))
        name_field = "name"
        for item in items:
            name = item.get(name_field, "")
            if not name:
                continue
            # 跳过已有 has_human_face 的（避免重复识别）
            if "has_human_face" in item and item["has_human_face"] is not None:
                log(f"[identify/{cat}/{name}] 跳过 — 已有 has_human_face")
                continue
            identify_tasks.append((item, cat, name))

    if not identify_tasks:
        log("资产识别：无需要识别的图片资产")
        return

    log(f"\n{'='*60}")
    log(f"  资产识别阶段：识别 {len(identify_tasks)} 个图片资产")
    log(f"{'='*60}")

    # 并发识别
    results = {}  # {(cat, name): result_dict}
    with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as pool:
        future_map = {}
        for item, cat, name in identify_tasks:
            f = pool.submit(_identify_single_asset, item, cat, product_name, name)
            future_map[f] = (item, cat, name)
        for f in as_completed(future_map):
            item, cat, name = future_map[f]
            try:
                result = f.result()
                results[(cat, name)] = (item, result)
            except Exception as e:
                log(f"[identify/{cat}/{name}] 工作线程异常: {e}")

    # ── new_name 去重 ──
    existing_names = set()
    for cat_key in IMAGE_CATEGORIES:
        for it in assets.get(cat_key, bp.get(cat_key, [])):
            existing_names.add(it.get("name", ""))
    used_names = set(existing_names)
    for (cat, name), (item, result) in results.items():
        nn = result.get("new_name")
        if nn is None:
            continue
        if nn not in used_names:
            used_names.add(nn)
            continue
        i = 2
        while f"{nn}-{i}" in used_names:
            i += 1
        deduped = f"{nn}-{i}"
        result["new_name"] = deduped
        used_names.add(deduped)
        log(f"[identify/{cat}/{name}] new_name 冲突 '{nn}' → '{deduped}'")

    # 回填结果到蓝图
    updated_count = 0
    for (cat, name), (item, result) in results.items():
        changed = False
        if "has_human_face" in result:
            item["has_human_face"] = result["has_human_face"]
            changed = True
        if "description" in result:
            item["description"] = result["description"]
            changed = True
        if "type" in result:
            item["type"] = result["type"]
            changed = True
        if "new_name" in result:
            item["name"] = result["new_name"]
            log(f"[identify/{cat}/{name}] 重命名为 {result['new_name']}")
            changed = True
        if changed:
            updated_count += 1

    # 保存蓝图
    is_wrapped = "blueprint" in (bp if isinstance(bp, dict) and "blueprint" not in bp else {})
    # 重新读取文件确保不覆盖其他并发写入
    with open(bp_path, "r", encoding="utf-8") as f:
        raw = safe_json_load(f)
    raw_bp = raw.get("blueprint", raw)
    raw_assets = raw_bp.get("assets", {})

    # 将识别结果合并回文件中的蓝图
    for (cat, name), (item, result) in results.items():
        file_items = raw_assets.get(cat, raw_bp.get(cat, []))
        for fi in file_items:
            if fi.get("name", "") == name:
                if "has_human_face" in result:
                    fi["has_human_face"] = result["has_human_face"]
                if "description" in result:
                    fi["description"] = result["description"]
                if "type" in result:
                    fi["type"] = result["type"]
                if "new_name" in result:
                    fi["name"] = result["new_name"]
                break

    with open(bp_path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)

    log(f"资产识别完成：{updated_count}/{len(identify_tasks)} 个资产已更新，蓝图已保存")


# ── 人脸资产入库（火山引擎）────────────────────────────────────────────

ASSET_LIBRARY_VENDOR = "volcengine_visual"
ASSET_UPLOAD_POLL_INTERVAL = 5   # seconds between polls
ASSET_UPLOAD_TIMEOUT = 300       # 5 minutes per asset


def _asset_api_request(method: str, path: str, body: dict = None) -> dict:
    """发送请求到资产库 API（通过平台接管）。"""
    # 此函数已被 platform_api 的 face 系列函数替代，保留仅为兼容
    raise NotImplementedError("_asset_api_request 已被平台 API 替代，请使用 platform_face_* 函数")


def _upload_single_face_asset(item: dict, cat: str, name: str) -> dict | None:
    """上传单个人脸资产到火山引擎资产库（通过平台接管）。返回 {"vendor_asset_id": "..."} 或 None。"""
    image_url = item.get("reference_image", "")
    if not _is_valid_image_url(image_url):
        return None

    group_name = f"{cat}_{name}"
    log(f"[upload/{cat}/{name}] 创建资产组 '{group_name}'...")

    # Step 1: Create group
    _grp_t0 = time.time()
    try:
        group_id = platform_face_group_create(group_name)
    except Exception as e:
        _grp_dur = int((time.time() - _grp_t0) * 1000)
        log(f"[upload/{cat}/{name}] 创建资产组失败: {e}")
        _save_ai_log(
            step=f"{cat}_{name}_face_create_group", call_type="face_create_group",
            input_data={"name": group_name}, output_data={"error": str(e)},
            duration_ms=_grp_dur, status="failed", asset_name=name,
        )
        return None
    _grp_dur = int((time.time() - _grp_t0) * 1000)
    log(f"[upload/{cat}/{name}] 资产组已创建: {group_id}")
    _save_ai_log(
        step=f"{cat}_{name}_face_create_group", call_type="face_create_group",
        input_data={"name": group_name}, output_data={"group_id": group_id},
        duration_ms=_grp_dur, status="success", asset_name=name,
    )

    # Step 2: Upload image + poll until Active
    log(f"[upload/{cat}/{name}] 上传图片并等待处理...")
    _upl_t0 = time.time()
    try:
        vendor_asset_id = platform_face_asset_upload(group_id, image_url)
    except Exception as e:
        _upl_dur = int((time.time() - _upl_t0) * 1000)
        log(f"[upload/{cat}/{name}] 上传/处理失败: {e}")
        _save_ai_log(
            step=f"{cat}_{name}_face_upload", call_type="face_upload",
            input_data={"vendor_group_id": group_id, "image_url": image_url},
            output_data={"error": str(e)},
            duration_ms=_upl_dur, status="failed", asset_name=name,
        )
        return None
    _upl_dur = int((time.time() - _upl_t0) * 1000)
    log(f"[upload/{cat}/{name}] 资产入库成功: asset://{vendor_asset_id}")
    _save_ai_log(
        step=f"{cat}_{name}_face_upload", call_type="face_upload",
        input_data={"vendor_group_id": group_id, "image_url": image_url},
        output_data={"vendor_asset_id": vendor_asset_id, "asset_uri": f"asset://{vendor_asset_id}"},
        duration_ms=_upl_dur, status="success", asset_name=name,
    )
    return {"vendor_asset_id": vendor_asset_id}


def upload_face_assets_to_library(bp: dict, bp_path: str):
    """将所有 has_human_face=true 的图片资产上传到火山引擎资产库，
    替换蓝图中的 reference_image 为 asset://{vendor_asset_id}。"""
    assets = bp.get("assets", {})
    IMAGE_CATEGORIES = ["characters", "scenes", "props", "brand_assets",
                        "screenshots", "stickers", "product_images"]

    # 收集需要上传的资产
    upload_tasks = []  # [(item, cat, name)]
    for cat in IMAGE_CATEGORIES:
        items = assets.get(cat, bp.get(cat, []))
        for item in items:
            name = item.get("name", "")
            if not name:
                continue
            if item.get("has_human_face") is not True:
                continue
            url = item.get("reference_image", "")
            if not _is_valid_image_url(url):
                continue
            if url.startswith("asset://"):
                continue
            upload_tasks.append((item, cat, name))

    if not upload_tasks:
        log("资产入库：无需要上传的人脸资产")
        return

    log(f"\n{'='*60}")
    log(f"  资产入库阶段：上传 {len(upload_tasks)} 个人脸资产到火山引擎")
    log(f"{'='*60}")

    # 并发上传
    success_count = 0
    with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as pool:
        future_map = {}
        for item, cat, name in upload_tasks:
            f = pool.submit(_upload_single_face_asset, item, cat, name)
            future_map[f] = (item, cat, name)
        for f in as_completed(future_map):
            item, cat, name = future_map[f]
            try:
                result = f.result()
                if result and result.get("vendor_asset_id"):
                    vid = result["vendor_asset_id"]
                    asset_url = f"asset://{vid}"
                    # 保存原始图片 URL（入库前的 HTTP URL）
                    original_url = item.get("reference_image", "")
                    if _is_valid_image_url(original_url):
                        item["original_image_url"] = original_url
                    item["reference_image"] = asset_url
                    # 同步更新 _state，使 backfill 读到正确的 asset:// URL
                    with _state_lock:
                        state_entry = _state["tasks"].get(cat, {}).get(name, {})
                        if state_entry.get("asset_task"):
                            orig = state_entry["asset_task"].get("image_url", "")
                            if _is_valid_image_url(orig):
                                state_entry["asset_task"]["original_image_url"] = orig
                            state_entry["asset_task"]["image_url"] = asset_url
                    flush_state()
                    success_count += 1
            except Exception as e:
                log(f"[upload/{cat}/{name}] 工作线程异常: {e}")

    # 保存蓝图
    if success_count > 0:
        with open(bp_path, "r", encoding="utf-8") as f:
            raw = safe_json_load(f)
        raw_bp = raw.get("blueprint", raw)
        raw_assets = raw_bp.get("assets", {})

        for item, cat, name in upload_tasks:
            file_items = raw_assets.get(cat, raw_bp.get(cat, []))
            for fi in file_items:
                if fi.get("name", "") == name:
                    fi["reference_image"] = item.get("reference_image",
                                                     fi.get("reference_image"))
                    if item.get("original_image_url"):
                        fi["original_image_url"] = item["original_image_url"]
                    break

        with open(bp_path, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)

    log(f"资产入库完成：{success_count}/{len(upload_tasks)} 个资产上传成功")


# ── 产品主图生成 ─────────────────────────────────────────────────────


def generate_product_hero_image(bp: dict, bp_path: str, product_name: str, product_description: str):
    """资产识别阶段完成后调用。从蓝图读取产品图信息，LLM 选出外观展示类参考图，生成产品主图。"""
    cat = "product_images"
    hero_name = f"{product_name}-主图"
    assets = bp.get("assets", {})

    log(f"\n{'─'*40}")
    log(f"正在生成产品主图: {hero_name}")
    log(f"{'─'*40}")

    # ── A: 从蓝图收集用户上传的产品图 ──
    product_images = assets.get(cat, bp.get(cat, []))
    user_images = []
    for pi in product_images:
        if pi.get("source") == "AI生成":
            continue
        name = pi.get("name", "")
        ref = pi.get("reference_image", "")
        if not name or not _is_valid_image_url(ref):
            continue
        user_images.append(pi)

    if not user_images:
        log(f"[{cat}/{hero_name}] 无用户上传的产品图，跳过")
        return

    # ── B: 检查是否已存在主图（重复运行防护）──
    existing_names = {pi.get("name", "") for pi in product_images}
    if hero_name in existing_names:
        log(f"[{cat}/{hero_name}] 产品主图已存在，跳过")
        return

    # ── C: LLM 选出外观展示类参考图 ──
    log(f"[{cat}/{hero_name}] LLM 正在从 {len(user_images)} 张产品图中选择外观展示类参考图...")
    img_list = []
    for pi in user_images:
        img_list.append({
            "name": pi.get("name", ""),
            "type": pi.get("type", ""),
            "description": pi.get("description", ""),
        })

    select_prompt = f"""以下是产品「{product_name}」（{product_description}）的全部产品图：

{json.dumps(img_list, ensure_ascii=False, indent=2)}

请从中选出适合作为「产品主图」生成参考的"外观展示类"图片——即能展示产品物理外观（形状、颜色、材质、细节）的图片。

要求：
- 最多选 10 张
- 尽量覆盖多个角度（正面、背面、侧面、细节等）
- 不选演示图、开箱图、使用说明图等非外观类图片

返回 JSON：{{"selected": ["图片名1", "图片名2", ...]}}"""

    try:
        _sel_t0 = time.time()
        resp = call_llm(PROMPT_SYSTEM_IMAGE, select_prompt)
        _sel_dur = int((time.time() - _sel_t0) * 1000)
        data = extract_json_from_response(resp)
        selected_names = data.get("selected", [])
        _save_ai_log(
            step=f"product_hero_{hero_name}_select_refs", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": select_prompt},
            output_data={"raw": resp, "parsed": data},
            duration_ms=_sel_dur, status="success", asset_name=hero_name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
    except Exception as e:
        _sel_dur = int((time.time() - _sel_t0) * 1000)
        _save_ai_log(
            step=f"product_hero_{hero_name}_select_refs", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": select_prompt},
            output_data={"error": str(e)},
            duration_ms=_sel_dur, status="failed", asset_name=hero_name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        log(f"[{cat}/{hero_name}] 外观类型选择失败: {e}，使用全部产品图")
        selected_names = [pi.get("name", "") for pi in user_images]

    # 按选中名称取出图片信息和 URL
    name_to_img = {pi.get("name", ""): pi for pi in user_images}
    selected_images = []
    ref_urls = []
    for sn in selected_names:
        pi = name_to_img.get(sn)
        if pi:
            selected_images.append(pi)
            ref_urls.append(pi.get("reference_image", ""))

    if not ref_urls:
        log(f"[{cat}/{hero_name}] 无外观展示类产品图可用作参考，跳过")
        return

    log(f"  选中参考图: {len(ref_urls)} 张 ({', '.join(selected_names[:5])}{'...' if len(selected_names) > 5 else ''})")

    # ── D: 注册任务到 state ──
    with _state_lock:
        _state["total_tasks"] += 2  # prompt_task + asset_task
    update_task(cat, hero_name, "prompt_task", {
        "status": "running",
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })

    # ── E: LLM 生成 image_prompt ──
    log(f"[{cat}/{hero_name}] 正在生成提示词...")
    _hero_user_prompt = build_product_hero_prompt_request(product_name, product_description, selected_images)
    _llm_t0 = time.time()
    try:
        resp = call_llm(PROMPT_SYSTEM_IMAGE, _hero_user_prompt)
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        data = extract_json_from_response(resp)
        image_prompt = data.get("image_prompt", "")
        _save_ai_log(
            step=f"product_hero_{hero_name}_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _hero_user_prompt},
            output_data={"raw": resp, "parsed": data},
            duration_ms=_llm_dur, status="success", asset_name=hero_name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, hero_name, "prompt_task", {
            "status": "success",
            "image_prompt": image_prompt,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{hero_name}] ✅ 提示词就绪 ({len(image_prompt)} 字符)")
    except Exception as e:
        _llm_dur = int((time.time() - _llm_t0) * 1000)
        _save_ai_log(
            step=f"product_hero_{hero_name}_llm", call_type="llm",
            input_data={"system_prompt": PROMPT_SYSTEM_IMAGE, "user_prompt": _hero_user_prompt},
            output_data={"error": str(e)},
            duration_ms=_llm_dur, status="failed", asset_name=hero_name,
            model=os.environ.get("ASSET_LLM_MODEL", os.environ.get("LLM_MODEL", "")),
        )
        update_task(cat, hero_name, "prompt_task", {
            "status": "failed", "error": str(e),
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        update_task(cat, hero_name, "asset_task", {
            "status": "failed", "error": "prompt generation failed",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{hero_name}] ❌ 提示词生成失败: {e}")
        return

    # ── F: 生成图片（带参考图）──
    log(f"[{cat}/{hero_name}] 正在生成图片 (16:9, {len(ref_urls)} 张参考图)...")
    update_task(cat, hero_name, "asset_task", {
        "status": "running",
        "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    _img_t0 = time.time()
    url = generate_image(image_prompt, "16:9", ref_images=ref_urls)
    _img_dur = int((time.time() - _img_t0) * 1000)
    _save_ai_log(
        step=f"product_hero_{hero_name}_image_gen", call_type="image_gen",
        input_data={"prompt": image_prompt, "params": {"aspect": "16:9", "ref_images": ref_urls}},
        output_data={"result_url": url} if url else {"error": "image generation failed"},
        duration_ms=_img_dur,
        status="success" if url else "failed",
        asset_name=hero_name,
        model=os.environ.get("ASSET_IMAGE_MODEL", os.environ.get("IMAGE_GENERATE_MODEL", "")),
    )
    if url:
        update_task(cat, hero_name, "asset_task", {
            "status": "success",
            "image_url": url,
            "description": "产品主图",
            "new_name": hero_name,
            "new_type": "主图",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{hero_name}] ✅ 产品主图生成成功: {url[:80]}...")
    else:
        update_task(cat, hero_name, "asset_task", {
            "status": "failed",
            "error": "image generation returned empty URL",
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        log(f"[{cat}/{hero_name}] ❌ 产品主图生成失败")


# ── 蓝图回写 ───────────────────────────────────────────────────────

def backfill_blueprint(blueprint_path: str):
    """将状态中的成功结果回写到蓝图 JSON。"""
    log("正在回写蓝图...")

    with open(blueprint_path, "r", encoding="utf-8") as f:
        raw = safe_json_load(f)
    bp = raw.get("blueprint", raw)
    is_wrapped = "blueprint" in raw

    tasks = _state["tasks"]

    # 同时支持新格式（assets 层）和旧格式（扁平结构）
    assets = bp.get("assets", {})
    IMAGE_CATEGORIES = ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]
    AUDIO_CATEGORIES = ["voices"]

    # Backfill image-based categories (characters, scenes, props 等的 AI 生成结果)
    for cat in IMAGE_CATEGORIES:
        items = assets.get(cat, bp.get(cat, []))
        name_field = "name"
        for item in items:
            name = item.get(name_field, "")
            entry = tasks.get(cat, {}).get(name, {})
            if not entry:
                continue
            prompt_t = entry.get("prompt_task", {})
            asset_t = entry.get("asset_task", {})
            if asset_t.get("status") == "success" and asset_t.get("image_url"):
                item["reference_image"] = asset_t["image_url"]
                log(f"  回写 {cat} '{name}' reference_image ✅")
                if asset_t.get("original_image_url"):
                    item["original_image_url"] = asset_t["original_image_url"]
            if prompt_t.get("status") == "success" and prompt_t.get("image_prompt"):
                item["image_prompt"] = prompt_t["image_prompt"]
                log(f"  回写 {cat} '{name}' image_prompt ✅")

    # Append AI-generated product hero image (new entry, not in original blueprint)
    if "product_images" in tasks:
        product_images_list = assets.get("product_images", bp.get("product_images", []))
        existing_names = {item.get("name", "") for item in product_images_list}
        for task_name, entry in tasks["product_images"].items():
            asset_t = entry.get("asset_task", {})
            prompt_t = entry.get("prompt_task", {})
            if (asset_t.get("new_type") == "主图"
                    and asset_t.get("status") == "success"
                    and task_name not in existing_names):
                new_entry = {
                    "name": asset_t.get("new_name", task_name),
                    "type": "主图",
                    "description": asset_t.get("description", "产品主图"),
                    "reference_image": asset_t.get("image_url", ""),
                    "image_prompt": prompt_t.get("image_prompt", ""),
                    "source": "AI生成",
                    "has_human_face": None,
                }
                product_images_list.append(new_entry)
                log(f"  追加产品主图 '{task_name}' 到蓝图 ✅")
                if "assets" in bp:
                    bp["assets"]["product_images"] = product_images_list
                else:
                    bp["product_images"] = product_images_list

    # Backfill voice categories
    for cat in AUDIO_CATEGORIES:
        items = assets.get(cat, bp.get(cat, []))
        for voice in items:
            char_name = voice.get("character", "")
            entry = tasks.get(cat, {}).get(char_name, {})
            if not entry:
                continue
            prompt_t = entry.get("prompt_task", {})
            asset_t = entry.get("asset_task", {})
            if prompt_t.get("status") == "success" and prompt_t.get("voice_prompt"):
                voice["voice_prompt"] = prompt_t["voice_prompt"]
                log(f"  回写音色 '{char_name}' voice_prompt ✅")
            if asset_t.get("status") == "success":
                if asset_t.get("voice_id"):
                    voice["voice_id"] = asset_t["voice_id"]
                    log(f"  回写音色 '{char_name}' voice_id ✅")
                if asset_t.get("audio_url"):
                    voice["reference_audio"] = asset_t["audio_url"]
                    log(f"  回写音色 '{char_name}' reference_audio ✅")

    if is_wrapped:
        raw["blueprint"] = bp
    else:
        raw = bp

    with open(blueprint_path, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    log(f"✅ 蓝图已回写: {blueprint_path}")


# ── 主入口 ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="统一资产生成流水线")
    parser.add_argument("--blueprint", required=True, help="蓝图 JSON 路径")
    parser.add_argument("--only", default="", help="逗号分隔列表: characters/小王,scenes/X,voices/Y")
    args = parser.parse_args()

    bp_path = os.path.abspath(args.blueprint)
    if not os.path.isfile(bp_path):
        log(f"错误：蓝图文件不存在: {bp_path}")
        sys.exit(1)

    # Load blueprint
    with open(bp_path, "r", encoding="utf-8") as f:
        raw = safe_json_load(f)
    bp = raw.get("blueprint", raw)

    style = bp.get("style", {})

    # Extract visual style description for prompt constraints
    visual_style = ""
    if isinstance(style, dict):
        visual = style.get("visual", {})
        if isinstance(visual, dict):
            visual_style = visual.get("description", "")
        elif isinstance(visual, str):
            visual_style = visual
    if not visual_style.strip():
        visual_style = "超写实风"
        log(f"蓝图中未指定画面风格，默认使用: 超写实风")
    else:
        log(f"画面风格: {visual_style}")

    # Extract product name for product_images processing
    product_name = bp.get("product", {}).get("name", "unknown")
    product_description = bp.get("product", {}).get("description", "")

    # Parse --only filter
    only_filter = set()
    if args.only:
        for item in args.only.split(","):
            only_filter.add(item.strip())

    # Build task list — scan ALL asset categories, skip items with valid references
    # Support both new (assets layer) and legacy (flat) blueprint formats
    assets = bp.get("assets", {})
    # 图片类资产（使用 reference_image）
    IMAGE_CATEGORIES = ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]
    # 音频类资产（使用 reference_audio）
    AUDIO_CATEGORIES = ["voices"]
    ALL_CATEGORIES = IMAGE_CATEGORIES + AUDIO_CATEGORIES

    bp_characters = assets.get("characters", bp.get("characters", []))
    bp_scenes = assets.get("scenes", bp.get("scenes", []))
    bp_voices = assets.get("voices", bp.get("voices", []))

    task_list = {}
    for cat in ALL_CATEGORIES:
        task_list[cat] = {}

    # Helper to get items for a category
    def get_category_items(cat):
        if cat == "characters":
            return bp_characters
        elif cat == "scenes":
            return bp_scenes
        elif cat == "voices":
            return bp_voices
        else:
            return assets.get(cat, [])

    # Populate task list for all categories
    for cat in ALL_CATEGORIES:
        ref_field = "reference_audio" if cat in AUDIO_CATEGORIES else "reference_image"
        name_field = "character" if cat == "voices" else "name"
        items = get_category_items(cat)
        for item in items:
            name = item.get(name_field, "")
            if not name:
                continue
            if only_filter and f"{cat}/{name}" not in only_filter:
                continue
            # product_images 不参与生图阶段，由后续资产识别阶段统一处理
            if cat == "product_images":
                continue
            # Skip if reference already filled (non-empty string)
            if not only_filter and item.get(ref_field, "").strip():
                log(f"[{cat}/{name}] 跳过 — 已有 {ref_field}")
                continue
            task_list[cat][name] = item

    # 将资产分为主资产（variant_of 为 null）和变体
    primary_tasks = {cat: {} for cat in ALL_CATEGORIES}
    variant_tasks = {cat: {} for cat in ALL_CATEGORIES}
    for cat in ALL_CATEGORIES:
        for name, item in task_list[cat].items():
            if item.get("variant_of"):
                variant_tasks[cat][name] = item
            else:
                primary_tasks[cat][name] = item

    primary_count = sum(len(v) for v in primary_tasks.values())
    variant_count = sum(len(v) for v in variant_tasks.values())
    total_items = primary_count + variant_count

    # 检查是否有用户上传的产品图需要识别/生成主图
    product_images_in_bp = assets.get("product_images", bp.get("product_images", []))
    has_product_work = any(pi.get("source") != "AI生成" for pi in product_images_in_bp)

    if total_items == 0 and not has_product_work:
        log("无任务需要处理。请检查 --only 过滤条件或蓝图内容。")
        sys.exit(1)

    # Init state file — combine all tasks
    all_tasks_for_state = {"characters": {}, "scenes": {}, "voices": {}}
    # Add extra categories to state
    for cat in IMAGE_CATEGORIES:
        if cat not in all_tasks_for_state:
            all_tasks_for_state[cat] = {}
    for cat in ALL_CATEGORIES:
        all_tasks_for_state[cat].update(task_list[cat])

    state_path = init_state(bp_path, all_tasks_for_state)
    log(f"状态文件: {state_path}")

    # Init log file in project directory
    project_dir = get_project_dir(bp_path)
    init_log_file(project_dir)

    log(f"主资产: {primary_count} 个, 变体资产: {variant_count} 个, 总计: {total_items}")
    for cat in ALL_CATEGORIES:
        p = len(primary_tasks[cat])
        v = len(variant_tasks[cat])
        if p + v > 0:
            log(f"  {cat}: {p} 个主资产 + {v} 个变体")
    log("")

    # ── Phase 1: Generate all PRIMARY assets (variant_of is null) ──
    if primary_count > 0:
        log(f"{'='*60}")
        log(f"  阶段1: 生成 {primary_count} 个主资产")
        log(f"{'='*60}")
        futures = []
        with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as pool:
            for cat in IMAGE_CATEGORIES:
                for name, item in primary_tasks[cat].items():
                    if cat == "characters":
                        futures.append(pool.submit(process_character, name, item, style, visual_style))
                    elif cat == "props":
                        futures.append(pool.submit(process_prop, name, item, style, visual_style))
                    else:
                        # scenes, brand_assets, screenshots, stickers — 场景类图片资产
                        futures.append(pool.submit(process_scene, name, item, style, visual_style, cat))
            for char_name, voice in primary_tasks["voices"].items():
                futures.append(pool.submit(process_voice, char_name, voice))
            for f in as_completed(futures):
                try:
                    f.result()
                except Exception as e:
                    log(f"工作线程异常错误: {e}")

    # ── Phase 2: Generate all VARIANT assets (variant_of is not null) ──
    if variant_count > 0:
        log("")
        log(f"{'='*60}")
        log(f"  阶段2: 生成 {variant_count} 个变体资产")
        log(f"{'='*60}")

        # 构建主资产结果查找表（用于图片参考）
        primary_results = {}
        with _state_lock:
            for cat in ALL_CATEGORIES:
                for name, item_state in _state["tasks"].get(cat, {}).items():
                    asset_task = item_state.get("asset_task", {})
                    if asset_task.get("status") == "success":
                        primary_results[f"{cat}/{name}"] = {
                            "image_url": asset_task.get("image_url", ""),
                            "audio_url": asset_task.get("audio_url", ""),
                        }

        # 同时包含被跳过的主资产（蓝图中已有参考图）
        for cat in ALL_CATEGORIES:
            ref_field = "reference_audio" if cat in AUDIO_CATEGORIES else "reference_image"
            name_field = "character" if cat == "voices" else "name"
            items = get_category_items(cat)
            for item in items:
                name = item.get(name_field, "")
                key = f"{cat}/{name}"
                if key not in primary_results and not item.get("variant_of"):
                    ref_val = item.get(ref_field, "").strip()
                    if ref_val:
                        primary_results[key] = {
                            "image_url": ref_val if cat in IMAGE_CATEGORIES else "",
                            "audio_url": ref_val if cat in AUDIO_CATEGORIES else "",
                        }

        # 查找每个变体的主资产描述
        primary_descriptions = {}
        for cat in ALL_CATEGORIES:
            name_field = "character" if cat == "voices" else "name"
            items = get_category_items(cat)
            for item in items:
                name = item.get(name_field, "")
                if not item.get("variant_of"):
                    primary_descriptions[f"{cat}/{name}"] = item.get("description", "")

        futures = []
        with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as pool:
            for cat in IMAGE_CATEGORIES:
                for name, item in variant_tasks[cat].items():
                    variant_of = item.get("variant_of", "")
                    primary_key = f"{cat}/{variant_of}"
                    primary_img = primary_results.get(primary_key, {}).get("image_url", "")
                    primary_desc = primary_descriptions.get(primary_key, "")
                    if cat == "characters":
                        futures.append(pool.submit(
                            process_character_variant, name, item, style, visual_style,
                            primary_desc, primary_img))
                    else:
                        futures.append(pool.submit(
                            process_scene_variant, name, item, style, visual_style,
                            primary_desc, primary_img, cat))
            for char_name, voice in variant_tasks["voices"].items():
                # 音色变体使用与主资产相同的生成逻辑（无参考音频）
                futures.append(pool.submit(process_voice, char_name, voice, cat_override="voices"))
            for f in as_completed(futures):
                try:
                    f.result()
                except Exception as e:
                    log(f"Unexpected error in worker: {e}")

    # ── Sync AI-generated URLs to bp dict (before identification) ──
    _sync_ai_urls_to_bp(bp)

    # ── Asset Identification: 识别所有图片资产 ──
    identify_all_assets(bp, bp_path, product_name)

    # ── Hero Image: 生成产品主图 ──
    product_images_list = assets.get("product_images", bp.get("product_images", []))
    user_product_images = [
        pi for pi in product_images_list
        if pi.get("source") != "AI生成"
    ]
    if user_product_images:
        generate_product_hero_image(bp, bp_path, product_name, product_description)

    # ── Upload face assets to volcengine asset library ──
    upload_face_assets_to_library(bp, bp_path)

    # Finalize state
    with _state_lock:
        _state["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 确定整体状态
        all_statuses = []
        for cat in ALL_CATEGORIES:
            for _, item in _state["tasks"].get(cat, {}).items():
                for phase in ("prompt_task", "asset_task"):
                    s = item.get(phase, {}).get("status", "unknown")
                    all_statuses.append(s)
        if all(s == "success" for s in all_statuses):
            _state["status"] = "completed"
        elif any(s == "success" for s in all_statuses):
            _state["status"] = "partial_failed"
        else:
            _state["status"] = "failed"
    flush_state()

    # Summary
    log("")
    log(f"{'='*60}")
    log(f"结果: {_state['completed_tasks']}/{_state['total_tasks']} 任务完成 — {_state['status']}")
    log(f"{'='*60}")

    # 回写蓝图（仅针对成功/部分成功的任务）
    if _state["status"] in ("completed", "partial_failed"):
        backfill_blueprint(bp_path)

        # ── 生成资产 MD ──
        try:
            from md_exporter import export_assets_md
            export_assets_md(bp_path)
        except Exception as e:
            log(f"[Warn] 资产.md 生成失败: {e}")

    # 将状态文件路径打印到 stdout
    print(state_path)

    if _state["status"] == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
