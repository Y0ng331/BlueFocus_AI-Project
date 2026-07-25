#!/usr/bin/env python3
"""
llm_prompt.py -- LLM API calls, prompt building, and the system prompt.

Contains the video-prompt engineering system prompt, the user-prompt builder,
the LLM HTTP client, and interaction logging.
"""

import json
import os
import time
from datetime import datetime

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_llm_chat

import state_manager
from state_manager import log, MAX_RETRY

# ── LLM Config ────────────────────────────────────────────────────────────────

LLM_MODEL = os.environ.get("VIDEO_PRODUCER_LLM_MODEL", os.environ.get("LLM_MODEL", ""))

# ── Emotion Editing Knowledge ────────────────────────────────────────────────

def _load_emotion_editing_knowledge() -> str:
    """加载情绪剪辑参考知识库"""
    knowledge_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "knowledge", "情绪剪辑参考.md"
    )
    if os.path.exists(knowledge_path):
        with open(knowledge_path, "r", encoding="utf-8") as f:
            return f.read()
    return "（情绪剪辑参考知识库未找到）"

_EMOTION_EDITING_KNOWLEDGE = _load_emotion_editing_knowledge()

# ── System Prompt ────────────────────────────────────────────────────────────

PROMPT_SYSTEM = f"""你是一个专业的 AI 视频生成提示词工程师。你需要根据分镜脚本中一个 scene 的信息，生成一段高质量的 AI 视频生成提示词。

## 输出格式要求

- 画面风格和主题（如真人写实、电视风格）
- 场景信息（如白天、暖色调）
- 分镜号（分镜n，下方的为分镜信息，按时间轴逐段描述）
- 时间（如 0-2s）
- 镜头（该镜头的视觉执行方案）
- 画面内容（具体的人物动作、表情、特效、音效）
- 如果有台词，格式为：角色名字xxx（音色：[音频N]，语气：xxx）说："台词内容xxx"

## 参考资产标记规则

你必须在提示词中使用 [图片N] 和 [音频N] 标记来引用参考资产。标记中的编号必须与提供的参考资产列表中的序号一一对应。

- 在描述画面中出现角色时，使用参考资产，在角色名后面跟上对应的 [图片N]，如：店员小刘[图2]正在微笑着向客人打招呼。
- 在描述场景/背景时，使用参考资产，在场景名后面跟上对应的 [图片N]，如：店员小刘[图2]正在咖啡厅[图4]工作。
- 在描述产品或道具的出镜、特写、角色手持任何涉及产品或道具的画面时，使用参考资产，在产品或道具名后跟上对应的 [图片N] ，如：店员小刘[图2]正在使用咖啡机[图5]做咖啡。
- 在有台词或旁白时，在说话的角色或旁白名后跟上对应的 [音频N]参考资产，如：店员小刘[图2]微笑着向客人打招呼，店员小刘（音色：[音频1]，语气：焦虑且疲惫）说：“您好欢迎光临”。
- 只引用本场景实际需要的参考资产 [图片N] / [音频N]，不需要的资产不要引用
- 从可用资产列表中选择本场景需要的资产，在 video_prompt 中使用从 1 开始的连续编号引用你选中的资产（详见输出要求）
- 如果参考资产列表中包含产品图，则提示词中所有提到产品的地方都必须关联产品的 [图片N]
- 产品图可能有多张不同类别（主体展示图、细节图、主图等），请根据镜头内容选择最合适的产品图引用。不确定时优先使用类别为"主图"的产品图

## 创作原则

### 画面描述必须直接、具象
- **用最直白的动作和表情描述画面**，AI 视频生成模型无法理解复杂的心理活动和抽象情绪
- ❌ 错误："她向客人愣了一下，眼神中闪过一丝意外和心累，紧接着深吸一口气，迅速调整表情，勉强挤出一个热情但略显僵硬的成年人社交微笑"
- ✅ 正确："她勉强挤出僵硬的笑容向客人打招呼"
- 所有情绪都必须转化为**可视的具体动作或表情**，不要描述内心感受
- 每个镜头的画面描述控制在 1-2 句话，简洁有力

###  分镜拆分原则
凡是涉及**明显状态变化**的内容——动作演变、画面变化——都必须拆分为多个分镜，按变化发生顺序逐段描述。一个分镜只描述一个阶段，让镜头顺序承担叙事功能。**不要在单个分镜中堆叠多个变化节点**，否则 AI 视频生成模型容易跳步骤、丢过程、画面混乱。
需特别注意：达人口播、街头采访、产品测评类的视频主要都是人在不断的对着镜头说话，这类视频**不要频繁切镜头**，因为里面没有状态变化，需要多使用固定机位长镜头。
- ❌ 错误：分镜1：飞机起飞了，在空中飞翔时突然引擎冒出了黑烟。（把「起飞」「升空飞行」「引擎故障」三个阶段混在一个分镜中）
- ✅ 正确：
  - 分镜1：飞机尾部火焰亮起，机身开始沿跑道向前滑行。
  - 分镜2：飞机离开跑道，向天空持续爬升直至高空，之后机身保持稳定飞行姿态。
  - 分镜3：飞机在高空中平稳飞行，随后一侧引擎突然冒出黑烟。

### 剪辑节奏与情绪对应
{_EMOTION_EDITING_KNOWLEDGE}
- 根据 scene 的 mood 字段选择匹配的节奏和视觉表现

### 光线要求
- 这是短视频广告场景，画面光线在符合情绪表达的基础上要**偏明亮**
- 即使是悲伤/紧张等情绪，也不要让画面过暗，保持基本的视觉清晰度和商业感

### 视觉元素约束
- **除非分镜脚本中明确给出字幕、花字、注释、标题、贴纸等指示，否则不要自行添加任何文字或装饰元素**
- 只描述分镜脚本中 visual_elements 已有的内容

### 其他
- 充分利用 scene 中描述的 mood、lighting、特效等信息
- 台词部分需要包含语气描述
- 视觉特效和音效要融入画面描述中
- 总时长不超过 15 秒

## 输出要求

以 JSON 格式输出，包含以下三个字段：

{{"video_prompt": "完整的视频提示词", "used_images": [1, 3, 8], "used_audios": [1]}}

- video_prompt：视频提示词正文。其中 [图片N] / [音频N] 必须使用从 1 开始的连续编号，顺序与 used_images / used_audios 数组一一对应。
  例如：你从可用资产中选择了图片1、图片3、图片8，则 used_images 为 [1, 3, 8]，video_prompt 中使用 [图片1] 指代原图片1，[图片2] 指代原图片3，[图片3] 指代原图片8。
- used_images：你选中的图片在「可用的参考资产列表」中的原始编号（整数数组，按使用顺序排列）
- used_audios：你选中的音频在「可用的参考资产列表」中的原始编号（整数数组，按使用顺序排列）

严格要求：
1. 只输出一个合法 JSON 对象，第一个字符必须是 `{{`，最后一个字符必须是 `}}`
2. 不要包裹 ```json``` 代码块标记
3. 不要在 JSON 前后添加任何解释性文字
4. 确保 JSON 可以被 json.loads() 直接解析"""


# ── LLM Call（通过平台 API 接管） ──────────────────────────────────────────────

def call_llm(system_prompt: str, user_prompt: str) -> str:
    """调用 LLM API，返回文本结果。失败时抛出 RuntimeError。"""
    return platform_llm_chat(
        system_prompt, user_prompt,
        model=LLM_MODEL or None,
        temperature=0.7,
        max_tokens=64000,
        max_retries=MAX_RETRY + 1,
    )


def _save_llm_interaction_log(scene_number: int, system_prompt: str, user_prompt: str,
                              response: str, duration_ms: int = 0, status: str = "success"):
    """Save Step1 LLM interaction log using unified AI call log schema."""
    try:
        log_dir = os.path.join(state_manager._project_dir, "logs")
        os.makedirs(log_dir, exist_ok=True)
        run_id = state_manager._run_id
        step = f"scene{scene_number}_llm"
        filename = f"{run_id}_{step}.json"
        log_path = os.path.join(log_dir, filename)
        log_data = {
            "run_id": run_id,
            "skill": "video-producer",
            "step": step,
            "scene_number": scene_number,
            "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "model": LLM_MODEL,
            "call_type": "llm",
            "input": {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            },
            "output": {
                "response": response,
            },
            "duration_ms": duration_ms,
            "status": status,
        }
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2)
        state_manager.register_log_file(filename)
        log(f"[scene/{scene_number}] LLM interaction log saved: {filename}")
    except Exception as e:
        log(f"[scene/{scene_number}] Warning: failed to save LLM log: {e}")


# ── User Prompt Builder ──────────────────────────────────────────────────────

def build_user_prompt_for_scene(scene: dict, meta: dict, asset_descriptions: list, total_scenes: int = 0) -> str:
    """构建 user prompt"""
    time_offset = 0
    shots_info = []
    for shot in scene.get("shots", []):
        dur = shot.get("duration_seconds", 3)
        shots_info.append({
            "time_range": f"{time_offset}-{time_offset + dur}s",
            "shot_number": shot.get("shot_number"),
            "duration": dur,
            "cinematic_direction": shot.get("cinematic_direction", ""),
            "action": shot.get("action", ""),
            "dialogue": shot.get("audio", {}).get("dialogue", ""),
            "sfx": shot.get("audio", {}).get("sfx", ""),
            "visual_elements": shot.get("visual_elements", {}),
            "transition": shot.get("transition_to_next", ""),
            "focus_point": shot.get("focus_point", ""),
        })
        time_offset += dur

    scene_number = scene.get('scene_number', 0)
    style = meta.get('full_video_style', {})

    return f"""## 完整视频概览
产品名：{meta.get('product_name', '')}
产品描述：{meta.get('product_description', '')}
视觉风格：{style.get('visual', '')}
叙事风格：{style.get('narrative', '')}
剪辑风格：{style.get('editing', '')}
品牌调性：{meta.get('tone', '')}
故事线概述：{meta.get('full_video_storyline_summary', '')}
目标受众：{meta.get('target_audience', '')}
投放地区：{meta.get('region', '')}
语言：{meta.get('language', '')}

## 场景位置
完整视频共 {total_scenes} 个场景，当前生成的是第 {scene_number} 个场景。

## 当前场景信息
场景主题（scene_topic）：{scene.get('scene_topic', '')}
场景内容（scene_content）：{scene.get('scene_content', '')}
场景目的（scene_purpose）：{scene.get('scene_purpose', '')}
场景地点：{scene.get('location', {}).get('name', '')} - {scene.get('location', {}).get('description', '')}
时间：{scene.get('time_of_day', '')}
灯光：{scene.get('lighting', '')}
情绪/氛围：{scene.get('mood', '')}
出场角色：{json.dumps([c.get('name', '') + '(' + c.get('action_in_scene', '') + ')' for c in scene.get('characters', [])], ensure_ascii=False)}
道具：{json.dumps(scene.get('props', []), ensure_ascii=False)}

## 镜头列表
{json.dumps(shots_info, ensure_ascii=False, indent=2)}

## 可用的参考资产列表
{chr(10).join(asset_descriptions)}

请根据以上信息生成该场景的 AI 视频提示词。"""
