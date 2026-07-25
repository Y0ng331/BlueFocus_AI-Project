#!/usr/bin/env python3
"""
脚本生成与优化脚本

首次生成：python3 generate_storyboard.py --blueprint <blueprint_path> --save-as <script_save_path>
迭代优化：echo '<modification_json>' | python3 generate_storyboard.py --blueprint <blueprint_path> --save-as <script_save_path> --based-on <script_path>

--save-as: 脚本保存路径（必须）。脚本会自动保存到该路径，并将路径记录到蓝图的 generated_scripts 数组中。

输出（stdout）：完整分镜脚本 JSON
"""

import argparse
import json
import os
import sys
import time

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_llm_chat

# ===== 日志文件 =====
_log_file = None
_run_id = None
_log_dir = None

def init_log_file(project_dir):
    """Initialize log file in project_dir/logs/."""
    global _log_file, _run_id, _log_dir
    log_dir = os.path.join(project_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    _log_dir = log_dir
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _run_id = f"storyboard_{ts}"
    log_path = os.path.join(log_dir, f"storyboard_{ts}.log")
    _log_file = open(log_path, "w", encoding="utf-8")


def _save_ai_log(step, system_prompt, user_prompt, raw_response, parsed_output, duration_ms, status):
    """Save a structured JSON log of an LLM call."""
    if not _log_dir or not _run_id:
        return
    from datetime import datetime, timezone, timedelta
    log_entry = {
        "run_id": _run_id,
        "skill": "storyboard-creator",
        "step": step,
        "timestamp": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S%z"),
        "model": MODEL,
        "call_type": "llm",
        "input": {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
        },
        "output": {
            "raw": raw_response,
            "parsed": parsed_output,
        },
        "duration_ms": duration_ms,
        "status": status,
    }
    # Format timezone as +08:00 instead of +0800
    ts_str = log_entry["timestamp"]
    if len(ts_str) >= 5 and ts_str[-5] in "+-" and ":" not in ts_str[-5:]:
        ts_str = ts_str[:-2] + ":" + ts_str[-2:]
        log_entry["timestamp"] = ts_str
    log_filename = f"{_run_id}_{step}_llm.json"
    log_path = os.path.join(_log_dir, log_filename)
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log_entry, f, ensure_ascii=False, indent=2)
        log_msg(f"[Info] AI 调用日志已保存: {log_path}")
    except Exception as e:
        log_msg(f"Warning: 保存 AI 调用日志失败: {e}")

def log_msg(msg):
    """Write log to stderr and log file."""
    print(msg, file=sys.stderr)
    if _log_file:
        _log_file.write(msg + "\n")
        _log_file.flush()

# ===== 配置 =====
MODEL = os.environ.get("STORYBOARD_MODEL", os.environ.get("LLM_MODEL", ""))


# ===== 知识库加载 =====
def read_knowledge(filename):
    """读取 knowledge 目录下的知识文件"""
    knowledge_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "knowledge")
    filepath = os.path.join(knowledge_dir, filename)
    if not os.path.exists(filepath):
        log_msg(f"Warning: 知识文件不存在: {filepath}")
        return ""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read()


# ===== LLM 调用（通过平台 API 接管） =====
def call_llm(system_prompt, user_prompt, temperature=0.7):
    """单次 LLM API 调用，返回文本结果"""
    return platform_llm_chat(
        system_prompt, user_prompt,
        model=MODEL or None,
        temperature=temperature,
        max_tokens=64000,
        response_format={"type": "json_object"},
        max_retries=5,
    )


# ===== 从蓝图提取名称清单（用于强制约束） =====
def extract_names_from_blueprint(blueprint_data):
    """从蓝图中提取所有资产名称清单，用于 prompt 约束"""
    bp = blueprint_data.get("blueprint", blueprint_data)

    product_name = bp.get("product", {}).get("name", "")
    assets = bp.get("assets", {})
    char_names = [c.get("name", "") for c in assets.get("characters", []) if c.get("name")]
    scene_names = [s.get("name", "") for s in assets.get("scenes", []) if s.get("name")]
    voice_chars = [v.get("character", "") for v in assets.get("voices", []) if v.get("character")]
    prop_names = [p.get("name", "") for p in assets.get("props", []) if p.get("name")]
    brand_asset_names = [b.get("name", "") for b in assets.get("brand_assets", []) if b.get("name")]
    screenshot_names = [s.get("name", "") for s in assets.get("screenshots", []) if s.get("name")]
    sticker_names = [s.get("name", "") for s in assets.get("stickers", []) if s.get("name")]

    return product_name, char_names, scene_names, voice_chars, prop_names, brand_asset_names, screenshot_names, sticker_names


# ===== 主流程 =====
def main():
    parser = argparse.ArgumentParser(description="根据创作蓝图生成分镜脚本")
    parser.add_argument("--blueprint", required=True, help="蓝图 JSON 文件路径")
    parser.add_argument("--save-as", required=True, dest="save_as", help="脚本保存路径")
    parser.add_argument("--based-on", dest="based_on", default=None, help="迭代优化时的源脚本路径")
    parser.add_argument("--knowledge-config", dest="knowledge_config", default=None,
                        help='知识库开关 JSON，如 \'{"creation_principles":true,"camera_language":true,"narrative_beats":true,"emotion_editing":true}\'。不传或传空则全部开启。')
    args = parser.parse_args()

    # 检查蓝图文件
    if not os.path.exists(args.blueprint):
        log_msg(f"Error: 蓝图文件不存在: {args.blueprint}")
        sys.exit(1)

    # 初始化日志文件（保存到蓝图所在的项目文件夹/logs/）
    project_dir = os.path.dirname(os.path.abspath(args.blueprint))
    init_log_file(project_dir)

    log_msg(f"[Info] Model: {MODEL}")
    log_msg(f"[Info] Blueprint: {args.blueprint}")

    # 读取蓝图
    with open(args.blueprint, "r", encoding="utf-8") as f:
        blueprint_text = f.read()

    with open(args.blueprint, "r", encoding="utf-8") as f:
        blueprint_data = json.load(f)

    # 提取名称清单
    product_name, char_names, scene_names, voice_chars, prop_names, brand_asset_names, screenshot_names, sticker_names = extract_names_from_blueprint(blueprint_data)
    log_msg(f"[Info] Product: {product_name}")
    log_msg(f"[Info] Characters: {char_names}")
    log_msg(f"[Info] Scenes: {scene_names}")
    log_msg(f"[Info] Voices: {voice_chars}")
    log_msg(f"[Info] Props: {prop_names}")
    if brand_asset_names:
        log_msg(f"[Info] Brand Assets: {brand_asset_names}")
    if screenshot_names:
        log_msg(f"[Info] Screenshots: {screenshot_names}")
    if sticker_names:
        log_msg(f"[Info] Stickers: {sticker_names}")

    # 加载知识库（根据 knowledge_config 开关）
    kc = {"creation_principles": True, "camera_language": True, "narrative_beats": True, "emotion_editing": True}
    if args.knowledge_config:
        try:
            user_kc = json.loads(args.knowledge_config)
            if isinstance(user_kc, dict):
                for k in kc:
                    if k in user_kc:
                        kc[k] = bool(user_kc[k])
        except json.JSONDecodeError:
            log_msg(f"Warning: --knowledge-config 不是有效 JSON，使用默认配置（全部开启）")

    creation_principles = read_knowledge("创作原理.md") if kc["creation_principles"] else ""
    camera_language = read_knowledge("镜头语言参考.md") if kc["camera_language"] else ""
    narrative_beats = read_knowledge("叙事段落库.md") if kc["narrative_beats"] else ""
    emotion_editing = read_knowledge("情绪剪辑参考.md") if kc["emotion_editing"] else ""

    enabled = [k for k, v in kc.items() if v]
    disabled = [k for k, v in kc.items() if not v]
    log_msg(f"[Info] 知识库开关: 开启={enabled}, 关闭={disabled}")

    # 判断是首次生成还是迭代优化
    is_iteration = args.based_on is not None
    current_script = ""
    modification_request = ""

    if is_iteration:
        if not os.path.exists(args.based_on):
            log_msg(f"Error: 源脚本文件不存在: {args.based_on}")
            sys.exit(1)
        with open(args.based_on, "r", encoding="utf-8") as f:
            current_script = f.read()
        log_msg(f"[Info] Based on: {args.based_on}")

        # 从 stdin 读取修改请求
        stdin_data = sys.stdin.read().strip()
        if stdin_data:
            try:
                parsed = json.loads(stdin_data)
                modification_request = parsed.get("request", stdin_data)
            except json.JSONDecodeError:
                modification_request = stdin_data

    # 构建角色、场景、产品、道具等名称约束文本
    char_names_str = "、".join(f'"{n}"' for n in char_names)
    scene_names_str = "、".join(f'"{n}"' for n in scene_names)
    product_name_str = f'"{product_name}"' if product_name else "（未指定）"
    prop_names_str = "、".join(f'"{n}"' for n in prop_names) if prop_names else "（无）"
    brand_asset_names_str = "、".join(f'"{n}"' for n in brand_asset_names) if brand_asset_names else "（无）"
    screenshot_names_str = "、".join(f'"{n}"' for n in screenshot_names) if screenshot_names else "（无）"
    sticker_names_str = "、".join(f'"{n}"' for n in sticker_names) if sticker_names else "（无）"

    # 构建知识库注入部分（仅注入开启的知识块）
    knowledge_sections = ""
    if creation_principles:
        knowledge_sections += f"""
## 创作方法论

{creation_principles}
"""
    if camera_language:
        knowledge_sections += f"""
## 镜头语言参考

{camera_language}
"""
    if narrative_beats:
        knowledge_sections += f"""
## 叙事段落参考

{narrative_beats}
"""
    if emotion_editing:
        knowledge_sections += f"""
## 情绪与剪辑方法参考

{emotion_editing}
"""

    # 构建 system prompt
    system_prompt = f"""你是一个专业的短视频广告分镜脚本创作者。你需要根据创作蓝图生成完整的分镜脚本。
{knowledge_sections}
## 脚本结构要求

输出 JSON 的顶层直接包含 meta 和 scenes 两个字段，不要用 "storyboard" 外层包裹。
正确格式：{{"video_overview": {{...}}, "scenes": [...]}}
错误格式：{{"storyboard": {{"video_overview": {{...}}, "scenes": [...]}}}}

### video_overview 字段
- product_name: 产品名
- product_description: 产品描述（来自蓝图 product.description）
- tone: 品牌调性
- target_audience: 目标人群
- total_duration_seconds: 总时长（数字）
- aspect_ratio: 画面比例
- region: 投放地区
- language: 语种
- full_video_type: 视频类型数组
- full_video_storyline_summary: 故事线概述（来自蓝图 storyline.summary）
- full_video_style: {{ narrative, visual, editing }} 三维风格简述

### scene 字段
- scene_number: 场景编号
- scene_topic: 对应蓝图 storyline.segments 中的 topic（该场景对应的叙事段落主题）
- scene_content: 对应蓝图 storyline.segments 中的 content（该场景对应的叙事段落内容的简洁描述）
- scene_purpose: 在整个视频中的叙事目的
- location: 场景信息对象 {{
    "name": "场景名称（必须与蓝图 scenes 中的 name 完全一致）",
    "description": "布景、色调、空间感的视觉描述"
  }}
- time_of_day: 时间段
- lighting: 布光方案
- characters: 出场角色数组 [{{ "name": "角色名（必须与蓝图 characters 中的 name 完全一致）", "action_in_scene": "该角色在本场景中的行为概述" }}]
- props: 道具清单（如果本场景涉及产品，必须将产品原名写入 props，产品名必须与蓝图 product.name 完全一致）
- mood: 情绪/氛围基调（**最多 2 种情绪**，不得超过 2 种。一个场景的情绪应该是统一或有明确递进的，不要堆砌情绪标签）
- shots: 镜头数组

### shot 字段
- shot_number: 场景内镜头编号（每个 scene 内从1开始重新计数）
- duration_seconds: 时长（秒）
- cinematic_direction: 用简洁的自然语言描述该镜头的视觉执行方案。根据内容需要，可能包括：景别、视角、镜头运动、剪辑手法、变焦、构图、意图等信息。不要使用固定格式，用一两句话描述最合适的方案。示例：
  - "镜头从门外缓慢推进到人物脸部，形成压迫感"
  - "中景交代空间，再切到手部特写强调犹豫"
  - "静止俯拍，人物被环境包围，显得孤立"
  - "快速交叉剪辑，节奏感加强，跟随角色视线平移"
- action: 画面中发生的具体动作（提到角色时必须使用蓝图中的角色 name，提到产品时必须使用蓝图中的产品原名）
- audio: {{
    "dialogue": "角色对白/旁白内容和语气描述（如有）",
    "sfx": "音效描述（如有），示例：小红（角色名/旁白）果断的说：我今天xxx"
  }}
- visual_elements: 视觉元素对象，可包含任意类型的视觉效果，如文字覆盖（text_overlay, text_position）、视觉特效、贴纸、滤镜、画面分割等，字段不固定，根据需要自由描述。**⚠️ 除非蓝图中明确给出需要字幕、花字、注释、标题、贴纸、特效等指示，否则不要自行添加任何视觉元素。** 如果本镜头不需要额外视觉元素，设为空对象 {{}}
- transition_to_next: 转场方式（最后一个镜头为 null）
- focus_point: 该镜头的核心关注点（拍摄/制作时最需要注意的关键要素）

## ⚠️ 强制命名约束（必须严格遵守）

本蓝图中的产品名称：{product_name_str}
本蓝图中的角色名称清单：{char_names_str}
本蓝图中的场景名称清单：{scene_names_str}
本蓝图中的道具名称清单：{prop_names_str}
本蓝图中的品牌素材名称清单：{brand_asset_names_str}
本蓝图中的截图名称清单：{screenshot_names_str}
本蓝图中的贴纸名称清单：{sticker_names_str}

### 场景和角色命名规则
1. **scene.location.name 必须是以上场景名称清单中的某一个**，不得自创新场景名、不得改写、不得使用近义词
2. **scene.characters[].name 必须是以上角色名称清单中的某一个**，不得自创新角色名、不得改写
3. **shot.action 中提到任何角色时，必须使用角色名称清单中的原名**，不得用代词或别称替代
4. **shot.audio.dialogue 中提到角色名或旁白时，角色必须使用原名，旁白必须标注旁白**

### 产品命名规则
5. **scene.props 中如果涉及本产品，必须使用产品原名 {product_name_str}**，不得用简称、别称或泛化称呼（如"胶水"、"产品"），必须写全称
6. **shot.action 中提到产品时，必须使用产品原名 {product_name_str}**，不得用简称或泛化称呼
7. **shot.audio.dialogue 中提到产品名时，必须使用产品原名 {product_name_str}**

### 道具/品牌素材/截图/贴纸命名规则
8. **scene.props 中涉及蓝图道具时，必须使用蓝图 props 名称清单中的原名**，不得改写或自创
9. **shot.action 中提到蓝图中的道具、品牌素材、截图、贴纸时，必须使用对应名称清单中的原名**
10. **shot.visual_elements 中引用品牌素材/截图/贴纸时，必须使用对应名称清单中的原名**

### 变体资产引用规则
11. **蓝图中的资产可能存在变体**（variant_of 字段非 null 的资产是另一个资产的变体）。在 scene 和 shot 中使用时，**用到哪个就写哪个的 name**，不要混淆主资产和变体。
    - 例如：蓝图有场景 "厨房"（主）和 "厨房-丰盛版"（变体），如果某个 scene 需要丰盛版的厨房，location.name 就写 "厨房-丰盛版"，而不是 "厨房"

## ⚠️ 时长约束（必须严格遵守）

1. **每个 scene 内所有 shot 的 duration_seconds 之和必须在 4-15 秒之间**
   - **最短 4 秒**：单个 scene 总时长不得少于 4 秒（这是视频生成 API 的硬性下限）
   - **最长 15 秒**：单个 scene 总时长不得超过 15 秒（这是视频生成 API 的硬性上限）
   - 如果某个 scene 的内容很短（如一句简短台词），也必须分配至少 4 秒
   - 如果某个 scene 的内容很长，拆分为多个 scene 而不是让单个 scene 超时
2. 所有 scene 的总时长之和必须接近蓝图中 video_params.duration 指定的目标时长
3. 如果故事需要更多时间，增加 scene 数量而不是让单个 scene 超时

## 蓝图字段如何影响你的创作

- product: 产品名称、描述、卖点贯穿脚本文案；产品图在 assets.product_images 中，展示产品的镜头可引用。product.description 写入 meta.product_description
- video_params.duration: 决定总时长，约束场景数量和镜头时长分配
- video_params.aspect_ratio: 写入 meta，影响构图
- video_params.region / language: 影响文案语言和文化语境
- purpose: 决定叙事侧重
- video_type: 指导叙事段落的选择组合。video_type.reason 写入 meta.video_type_reason
- target_audience: 影响文案语气、场景选择、痛点角度
- brand_tone: 约束整体调性
- storyline: 作为叙事主线。storyline.summary 写入 meta.storyline_summary；每个 scene 需要对应 storyline.segments 中的某个段落，将其 topic 写入 scene.segment_topic，content 写入 scene.segment_content
- script: locked=true 时台词原文嵌入 dialogue 不得修改；locked=false 时可调整优化
- assets.characters: name 用于角色引用（必须完全一致）；description/wardrobe/personality 指导角色表演。可能包含变体（variant_of 非 null），变体角色也可被引用，用到哪个写哪个的 name
- assets.scenes: name 用于场景引用（必须完全一致）；description/color_tone/key_props 指导场景布置。可能包含变体（如 "厨房" 和 "厨房-丰盛版"），在 scene.location.name 中用到哪个写哪个
- assets.voices: description 指导语音表演风格
- assets.props: 道具资产，name 用于 scene.props 和 shot.action 中引用（必须完全一致）。如场景中用到蓝图定义的道具，必须在 scene.props 中列出其原名
- assets.brand_assets: 品牌素材（logo、品牌色等），如蓝图中有定义，在需要展示品牌元素的镜头中引用其 name
- assets.screenshots: App 截图/界面截图，如蓝图中有定义，在展示 App 界面的镜头中引用其 name
- assets.stickers: 贴纸/装饰元素，如蓝图中有定义，在需要贴纸效果的镜头中引用其 name
- style.narrative: 影响每个场景的 mood
- style.visual: 影响 lighting 和 location.description
- style.editing: 影响镜头节奏、转场、景别变化频率

## 创作原则

- 不要机械套用模板，根据内容自由发挥
- 所有镜头 duration_seconds 之和必须接近目标时长
- 单个 scene 总时长在 4-15 秒之间（API 硬性限制：最短 4 秒，最长 15 秒）
- cinematic_direction 要有变化层次，不要连续多个镜头用相似的景别和运动
- 每7-10秒要有一个注意力刺激点
- 台词口语化、短句（不超过15字）、具体
- 90%的转场用硬切，特殊转场用于段落切换
- 每个镜头都要有信息量，不要有空洞的过渡

### ⚠️ 分镜拆分原则
凡是涉及**明显状态变化**的内容——动作演变、画面变化——都必须拆分为多个分镜，按变化发生顺序逐段描述。一个分镜只描述一个阶段，让镜头顺序承担叙事功能。**不要在单个分镜中堆叠多个变化节点**，否则 AI 视频生成模型容易跳步骤、丢过程、画面混乱。
需特别注意：达人口播、街头采访、产品测评类的视频主要都是人在不断的对着镜头说话，这类视频**不要频繁切镜头**，因为里面没有状态变化，需要多使用固定机位长镜头。
- ❌ 错误：分镜1：飞机起飞了，在空中飞翔时突然引擎冒出了黑烟。（把「起飞」「升空飞行」「引擎故障」三个阶段混在一个分镜中）
- ✅ 正确：
  - 分镜1：飞机尾部火焰亮起，机身开始沿跑道向前滑行。
  - 分镜2：飞机离开跑道，向天空持续爬升直至高空，之后机身保持稳定飞行姿态。
  - 分镜3：飞机在高空中平稳飞行，随后一侧引擎突然冒出黑烟。"""

    # 构建 user prompt
    if is_iteration:
        user_prompt = f"""## 当前蓝图
{blueprint_text}

## 当前脚本（需要修改）
{current_script}

## 用户的修改需求
{modification_request}

请基于当前脚本执行修改，保持未涉及部分不变。修改后输出完整的脚本 JSON。
注意：不要在 JSON 中输出 meta.blueprint_source 和 meta.based_on 字段，这两个字段由代码自动处理。"""
    else:
        user_prompt = f"""## 创作蓝图
{blueprint_text}

请根据以上蓝图生成完整的分镜脚本 JSON。
注意：不要在 JSON 中输出 meta.blueprint_source 和 meta.based_on 字段，这两个字段由代码自动处理。"""

    # 调用 LLM
    mode = "迭代优化" if is_iteration else "首次生成"
    log_msg(f"[Info] 正在{mode}分镜脚本...")
    _llm_start = time.time()
    _llm_status = "success"
    _llm_raw = None
    _llm_parsed = None
    try:
        result = call_llm(system_prompt, user_prompt)
        _llm_raw = result
    except SystemExit:
        _llm_status = "failed"
        _llm_duration_ms = int((time.time() - _llm_start) * 1000)
        _save_ai_log("generation", system_prompt, user_prompt, _llm_raw, None, _llm_duration_ms, _llm_status)
        raise
    _llm_duration_ms = int((time.time() - _llm_start) * 1000)

    # 验证输出是有效 JSON
    try:
        script_json = json.loads(result)
        _llm_parsed = script_json
    except json.JSONDecodeError as e:
        _llm_status = "failed"
        _save_ai_log("generation", system_prompt, user_prompt, _llm_raw, None, _llm_duration_ms, _llm_status)
        log_msg(f"Error: LLM 返回的不是有效 JSON: {e}")
        log_msg(f"Raw output: {result[:500]}")
        sys.exit(1)

    _save_ai_log("generation", system_prompt, user_prompt, _llm_raw, _llm_parsed, _llm_duration_ms, _llm_status)

    # ── 后处理：硬编码 meta 字段 ──
    # 统一剥壳：无论 LLM 输出 {"storyboard":{...}} 还是 {"video_overview":...,"scenes":...}，
    # 最终保存的一定是 {"video_overview":...,"scenes":...} 扁平结构
    if "storyboard" in script_json and isinstance(script_json["storyboard"], dict):
        script_json = script_json["storyboard"]

    # 兼容 LLM 可能输出 "meta" 而非 "video_overview"
    if "meta" in script_json and "video_overview" not in script_json:
        script_json["video_overview"] = script_json.pop("meta")
    overview = script_json.get("video_overview", {})

    # 删除 title（如果 LLM 生成了）
    overview.pop("title", None)

    # 硬编码 blueprint_source 和 based_on
    overview["blueprint_source"] = os.path.abspath(args.blueprint)
    overview["based_on"] = os.path.abspath(args.based_on) if args.based_on else None

    # 硬编码从蓝图回填的字段（确保准确性）
    bp_inner = blueprint_data.get("blueprint", blueprint_data)
    overview["product_description"] = bp_inner.get("product", {}).get("description", "")
    overview["full_video_storyline_summary"] = bp_inner.get("storyline", {}).get("summary", "")
    # 清理不需要的字段
    overview.pop("full_video_reason", None)
    overview.pop("video_type_reason", None)
    overview.pop("storyline_summary", None)

    script_json["video_overview"] = overview
    # 确保没有残留的 "meta" key
    script_json.pop("meta", None)

    # 硬编码从蓝图回填的 scene 字段：scene_topic 和 scene_content
    segments = bp_inner.get("storyline", {}).get("segments", [])
    scenes = script_json.get("scenes", [])
    for i, scene in enumerate(scenes):
        if i < len(segments):
            scene["scene_topic"] = segments[i].get("topic", "")
            scene["scene_content"] = segments[i].get("content", "")
        else:
            scene.setdefault("scene_topic", "")
            scene.setdefault("scene_content", "")
        # 清理旧名字（如果 LLM 输出了）
        scene.pop("segment_topic", None)
        scene.pop("segment_content", None)

    # 1. 保存脚本文件
    save_dir = os.path.dirname(args.save_as)
    if save_dir and not os.path.exists(save_dir):
        os.makedirs(save_dir, exist_ok=True)
    with open(args.save_as, "w", encoding="utf-8") as f:
        json.dump(script_json, f, ensure_ascii=False, indent=2)
    log_msg(f"[Info] 脚本已保存: {args.save_as}")

    # ── 生成分镜脚本 MD ──
    try:
        from md_exporter import export_storyboard_md
        export_storyboard_md(args.save_as)
    except Exception as e:
        log_msg(f"[Warn] 分镜脚本.md 生成失败: {e}")

    # 2. 将脚本路径记录到蓝图的 generated_scripts 数组中
    try:
        with open(args.blueprint, "r", encoding="utf-8") as f:
            blueprint_data_fresh = json.load(f)

        bp = blueprint_data_fresh.get("blueprint", blueprint_data_fresh)

        if not isinstance(bp.get("generated_scripts"), list):
            bp["generated_scripts"] = []

        bp["generated_scripts"].append({
            "path": os.path.abspath(args.save_as),
            "based_on": os.path.abspath(args.based_on) if args.based_on else None,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        })

        with open(args.blueprint, "w", encoding="utf-8") as f:
            json.dump(blueprint_data_fresh, f, ensure_ascii=False, indent=2)

        count = len(bp["generated_scripts"])
        log_msg(f"[Info] 蓝图已更新: {args.blueprint} (generated_scripts: {count} 条记录)")
    except Exception as e:
        log_msg(f"Warning: 更新蓝图文件失败: {e}")

    # 3. stdout 输出脚本 JSON（供主 agent 展示）
    print(json.dumps(script_json, ensure_ascii=False, indent=2))
    log_msg(f"[Info] {mode}完成")


if __name__ == "__main__":
    main()
