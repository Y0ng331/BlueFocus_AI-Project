#!/usr/bin/env python3
"""
灵感构建 - 创作蓝图生成脚本（两步式）

Step 1: 生成策略层（除 assets 以外的所有信息）
Step 2: 生成资产层（assets，基于 Step 1 结果 + 用户输入的资产）

输入（stdin）：用户需求 JSON
输出（stdout）：完整创作蓝图 JSON

用法：
  echo '<input_json>' | python3 generate_blueprint.py
  python3 generate_blueprint.py --input-file /tmp/input.json
"""

import json
import os
import sys
import time
import copy
import re
from datetime import datetime

# platform_api — 平台 API 调用适配层（call_tool 由沙箱运行时注入）
from platform_api import platform_llm_chat

# md_exporter — 生成策略 MD 文档（同目录）

# ===== 配置 =====
MODEL = os.environ.get("BLUEPRINT_MODEL", os.environ.get("LLM_MODEL", ""))

# ===== 运行标识（在 main() 中初始化） =====
_run_id = ""

# ===== 知识库加载 =====
def read_knowledge(filename):
    """读取 knowledge 目录下的知识文件"""
    knowledge_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "knowledge")
    filepath = os.path.join(knowledge_dir, filename)
    if not os.path.exists(filepath):
        print(f"Warning: 知识文件不存在: {filepath}", file=sys.stderr)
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


# ===== 工具函数 =====
def _normalize_url_fields(assets: dict) -> dict:
    """将常见别名 url → reference_image, audio_url → reference_audio 归一化。
    如果 url 和 reference_image 都存在，保留 reference_image。"""
    for cat in ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        for item in assets.get(cat, []):
            if isinstance(item, dict) and item.get("url") and not item.get("reference_image"):
                item["reference_image"] = item["url"]
    for voice in assets.get("voices", []):
        if isinstance(voice, dict) and voice.get("audio_url") and not voice.get("reference_audio"):
            voice["reference_audio"] = voice["audio_url"]
    return assets


def _get_input_assets(input_data: dict) -> dict:
    """从 input_data 中获取 assets 层（兼容新旧格式）。

    新格式：input_data.assets.characters / ...
    旧格式（兼容）：input_data.characters / ...
    """
    assets = input_data.get("assets", {})
    if isinstance(assets, dict) and assets:
        return _normalize_url_fields(assets)
    # 旧格式兼容：从一级字段中取
    fallback = {}
    for cat in ["characters", "scenes", "voices", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        items = input_data.get(cat, [])
        if items:
            fallback[cat] = items
    return _normalize_url_fields(fallback)


def _strip_urls_from_assets(assets_data: dict) -> dict:
    """从 assets 数据中剥离 URL 字段，减少传给 LLM 的 token。"""
    data = copy.deepcopy(assets_data)

    for cat in ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        items = data.get(cat, [])
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    item.pop("reference_image", None)

    voices = data.get("voices", [])
    if isinstance(voices, list):
        for voice in voices:
            if isinstance(voice, dict):
                voice.pop("reference_audio", None)

    return data


def _strip_urls_from_input(input_data: dict) -> dict:
    """从 input_data 中剥离所有 URL 字段，减少传给 LLM 的 token。"""
    data = copy.deepcopy(input_data)

    # 剥离 assets 层中的 URL（包含 product_images）
    assets = data.get("assets", {})
    if isinstance(assets, dict):
        data["assets"] = _strip_urls_from_assets(assets)

    # 旧格式兼容
    for cat in ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        items = data.get(cat, [])
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    item.pop("reference_image", None)

    voices = data.get("voices", [])
    if isinstance(voices, list):
        for voice in voices:
            if isinstance(voice, dict):
                voice.pop("reference_audio", None)

    return data


# ===== 后处理函数 =====
def post_process_blueprint(bp_output: dict, input_data: dict) -> dict:
    """后处理：强制校验蓝图，确保 LLM 输出符合规则。"""
    bp = bp_output.get("blueprint", bp_output)
    assets = bp.get("assets", {})

    user_provided_categories = _extract_user_provided_restricted_categories(input_data)

    for cat in ["brand_assets", "screenshots", "stickers", "product_images"]:
        if cat not in user_provided_categories:
            ai_items = assets.get(cat, [])
            if ai_items:
                names = [item.get("name", "?") for item in ai_items]
                print(f"[PostProcess] ⚠️ {cat}: AI 违规创建了 {len(ai_items)} 项 ({', '.join(names)})，"
                      f"用户未提供该类别素材，强制清空为 []", file=sys.stderr)
                assets[cat] = []

    for cat in ["characters", "scenes", "voices", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        if cat not in assets:
            assets[cat] = []

    bp["assets"] = assets
    if "blueprint" in bp_output:
        bp_output["blueprint"] = bp
    return bp_output


def _extract_user_provided_restricted_categories(input_data: dict) -> set:
    """检查用户输入中是否明确提供了 brand_assets/screenshots/stickers。"""
    provided = set()
    input_assets = _get_input_assets(input_data)

    for cat in ["brand_assets", "screenshots", "stickers", "product_images"]:
        items = input_assets.get(cat, [])
        if items and isinstance(items, list) and len(items) > 0:
            for item in items:
                if isinstance(item, dict):
                    if (item.get("name", "").strip() or
                        item.get("reference_image", "").strip() or
                        item.get("url", "").strip()):
                        provided.add(cat)
                        break
    return provided


def _backfill_urls(bp_output: dict, input_data: dict) -> dict:
    """后处理：将用户输入中的 URL 回写到 LLM 输出的蓝图中。"""
    bp = bp_output.get("blueprint", bp_output)
    assets = bp.get("assets", {})

    # 构建 name → URL 映射
    input_assets = _get_input_assets(input_data)

    def build_ref_map(input_items, key_field="name", url_field="reference_image"):
        ref_map = {}
        if isinstance(input_items, list):
            for item in input_items:
                if isinstance(item, dict):
                    name = item.get(key_field, "").strip()
                    url = item.get(url_field, "").strip()
                    if name:
                        ref_map[name] = url
        return ref_map

    for cat in ["characters", "scenes", "props", "brand_assets", "screenshots", "stickers", "product_images"]:
        ref_map = build_ref_map(input_assets.get(cat, []), "name", "reference_image")
        for item in assets.get(cat, []):
            name = item.get("name", "")
            if name in ref_map:
                item["reference_image"] = ref_map[name]
            else:
                item.setdefault("reference_image", "")
            item.setdefault("image_prompt", "")
            # product_images: 仅对用户提供的条目设置 source，跳过 AI 生成的主图
            if cat == "product_images":
                if item.get("source") != "AI生成":
                    item["source"] = "用户提供"
            else:
                item["source"] = "用户提供" if name in ref_map else "AI设计"
        # 回写用户输入中 product_images 的 type 字段
        # 类型别名：用户输入的简称自动规范化为正式名称
        _TYPE_ALIASES = {"主图": "主体展示图"}
        if cat == "product_images":
            input_items = input_assets.get(cat, [])
            type_map = {}
            if isinstance(input_items, list):
                for inp in input_items:
                    if isinstance(inp, dict):
                        n = inp.get("name", "").strip()
                        t = inp.get("type", "").strip()
                        t = _TYPE_ALIASES.get(t, t)
                        if n:
                            type_map[n] = t
            for item in assets.get(cat, []):
                if item.get("source") == "AI生成":
                    continue  # 不修改 AI 生成的条目（如产品主图）
                name = item.get("name", "")
                if name in type_map:
                    item["type"] = type_map[name]
                    # 同步更新 name 中的类型部分
                    for alias, canonical in _TYPE_ALIASES.items():
                        if alias in name:
                            item["name"] = name.replace(alias, canonical)
                item.setdefault("type", "")
                item.setdefault("description", "")

    voice_ref_map = build_ref_map(input_assets.get("voices", []), "character", "reference_audio")
    for voice in assets.get("voices", []):
        char_name = voice.get("character", "")
        if char_name in voice_ref_map:
            voice["reference_audio"] = voice_ref_map[char_name]
        else:
            voice.setdefault("reference_audio", "")
        voice.setdefault("voice_id", "")
        voice.setdefault("voice_prompt", "")
        voice["source"] = "用户提供" if char_name in voice_ref_map else "AI设计"

    bp["assets"] = assets
    if "blueprint" in bp_output:
        bp_output["blueprint"] = bp
    return bp_output


# ================================================================
# Step 1: 生成策略层（除 assets 以外的所有信息）
# ================================================================
def build_step1_system_prompt(user_visual_style, user_language, user_voice_accent, user_region, knowledge_sections):
    """构建 Step 1 的 system prompt：策略层生成"""
    return f"""你是一个专业的短视频广告创意策划师。你的任务是根据用户提供的产品信息和需求，生成短视频广告创作蓝图的**策略层**（不包含 assets 资产）。

## 当前项目参数

本项目使用的画面风格为：**{user_visual_style}**
本项目的语种为：**{user_language}**
本项目的口音/方言为：**{user_voice_accent if user_voice_accent else '未指定，由你自主决定'}**
本项目的投放地区为：**{user_region}**
{knowledge_sections}
## 你的工作方式

1. 分析用户提供的产品信息、传播目的、目标人群等
2. 根据产品特点自主选择最合适的视频类型或类型组合（不要机械套用，要有创意思考）
3. 从叙事段落库中自由选择和组合段落，设计故事线
4. 对用户未提供的信息（空字符串或空数组的字段），你必须自主构思补全：
   - 目标人群：根据产品特性推断
   - 品牌调性：根据产品和目的推断
   - 故事线：结合用户在 storyline 中提供的内容方向设计叙事结构。如果 script.locked 为 false或script.lines为空，你需要自主撰写segments.lines；如果 script.locked 为 true，segments.lines必须原封不动使用 script.lines 中的台词
   - 台词文案：如果 script.locked 为 false或script.lines为空，你需要自主撰写台词/旁白；如果 script.locked 为 true，必须原封不动使用 script.lines 中的台词
   - 视频风格：从叙事、画面、剪辑3个维度构思
5. 用户已提供的信息必须原样保留，不得擅自修改（特别是 script.locked=true 的台词）

## ⚠️ 本步骤的范围

**本步骤只生成策略层信息，不生成 assets（资产）。** assets 部分由后续步骤单独处理。

用户输入中可能包含 assets 相关的信息（角色、场景、音色等），你可以参考这些信息来更好地构思故事线和台词，但**不要在输出中包含 assets 字段**。

## ⚠️ storyline 和 script 字段的处理规则（必须遵守）

### storyline（用户提供的视频内容方向）
- storyline 存放的是用户对视频内容的完整描述，可能包括段落结构、创意点子、主题、完整故事线或完整台词文案等
- **你必须充分理解和吸收 storyline 中的内容**，并以此为基础进行创作，不要忽略其中的任何关键信息
- 如果 storyline 为空，则根据产品信息故事完全由你自主构思，你创作的台词文案要是口语化、短句，符合短视频表达习惯
- script.locked=true 时，你必须在输出的 storyline.segments 中原封不动地使用script.lines的台词**，不得修改、删减或重新撰写

### script（固定台词文案）
- 当 script.locked = true 时，说明用户要求固定台词文案，script.lines 中是用户指定的台词，你必须在输出的 script.lines 中原封不动地使用这些台词**，不得修改、删减或重新撰写
- 当 script.locked = false（或 script.lines 为空），script.lines保持为空不用填写

## ⚠️ 台词角色标注规则（必须遵守）

在 storyline.segments[].script 和 script.lines 中，所有台词、画外音、内心独白、旁白都必须明确标注发声主体：

**标注格式：**
- 角色台词：`<角色名>说：xxx` 或 `<角色名>：xxx`
- 角色画外音：`<角色名>的画外音：xxx`（必须标注是哪个角色的画外音）
- 角色内心独白：`<角色名>的内心独白：xxx`（必须标注是哪个角色的内心独白）
- 旁白：如果只有一个旁白，直接写 `旁白：xxx`；如果有多个旁白，必须在命名上区分，如 `男旁白：xxx`、`女旁白：xxx`

**核心原则：** 每一句有声音的文案，都必须能明确对应到一个发声者（角色名或旁白名），不允许出现无法确定由谁发声的台词。

**正确示例：**
- `演讲者说：Kế hoạch giao dịch cho năm 2026 của bạn là gì?`
- `演讲者的画外音：giúp bạn nhanh chóng nắm vững kiến thức giao dịch cơ bản`
- `小明的内心独白：这个产品看起来不错`
- `男旁白：每个人都值得更好的生活`

**错误示例：**
- ❌ `画外音：xxx`（没有标注是哪个角色的画外音）
- ❌ `背景音：xxx`（无法确定发声者）
- ❌ `旁白1：xxx / 旁白2：xxx`（多个旁白应用性别或特征区分，不要用数字）

## 画面风格
- style.visual.description 必须填写本项目的画面风格：{user_visual_style}

## 产品图片
- product_images 已纳入 assets 管理，不要在 product 对象中输出 images 字段

## 输出要求

输出一个 JSON 对象，包含以下字段（**不包含 assets**）：

```json
{{
  "blueprint": {{
    "product": {{
      "name": "产品名",
      "description": "产品描述",
      "selling_points": ["卖点1", "卖点2"]
    }},
    "video_params": {{
      "duration": "30s",
      "aspect_ratio": "9:16",
      "region": "投放地区",
      "language": "语种"
    }},
    "purpose": {{
      "type": "传播目的"
    }},
    "video_type": {{
      "types": ["选择的视频类型"],
      "reason": "选择该类型的创意理由"
    }},
    "target_audience": {{
      "description": "目标人群画像",
      "source": "用户提供 或 AI推断"
    }},
    "brand_tone": {{
      "description": "品牌调性",
      "source": "用户提供 或 AI推断"
    }},
    "storyline": {{
      "summary": "一句话概述整个视频的核心内容",
      "segments": [
        {{
          "topic": "叙事类型+段落主题，按段落顺序分配（示例：“痛点切入：跟风盲目下单”，“冲突高潮：产品出现问题”，“效果对比：我放用户的从容”）",
          "content": "段落内容（详细描述画面和情节）",
          "script": "该段落的文案，包括：台词、旁白、画外音、内心独白，必须明确标注发声主体（示例：演讲者说：xxx，演讲者的画外音：xxx，小明的内心独白：xxx，男旁白：xxx）"
        }}
      ],
      "source": "用户提供 或 AI构思"
    }},
    "script": {{
      "lines": "用户固定的台词原文，包括：台词、旁白、画外音、内心独白，必须明确标注发声主体（示例：演讲者说：xxx，演讲者的画外音：xxx，小明的内心独白：xxx，男旁白：xxx）",
      "locked": false,
      "source": "用户提供 或 AI撰写"
    }},
    "style": {{
      "narrative": {{
        "description": "叙事风格描述"
      }},
      "visual": {{
        "description": "画面风格描述"
      }},
      "editing": {{
        "description": "剪辑风格描述"
      }},
      "source": "用户提供 或 AI构思"
    }}
  }}
}}
```
"""


# ================================================================
# Step 2: 生成资产层（assets）
# ================================================================
def build_step2_system_prompt(user_visual_style, user_language, user_voice_accent, user_region):
    """构建 Step 2 的 system prompt：资产层生成"""
    return f"""你是一个专业的短视频广告视觉资产设计师。你的任务是根据已有的创作蓝图策略层和用户提供的资产信息，生成完整的视觉资产（assets）。

## 当前项目参数

本项目使用的画面风格为：**{user_visual_style}**
本项目的语种为：**{user_language}**
本项目的口音/方言为：**{user_voice_accent if user_voice_accent else '未指定，由你自主决定'}**
本项目的投放地区为：**{user_region}**

## 你的输入

你会收到两部分信息：
1. **策略层结果（step1_result）**：包含产品信息、故事线、台词、风格等已确定的蓝图策略
2. **用户提供的资产（user_assets）**：用户明确提供的角色、场景、音色等资产信息（可能为空）

## 你的工作方式

1. 仔细阅读策略层中的 storyline（故事线）和 script（台词），理解视频内容
2. 根据故事线中出现的角色、场景、道具，设计完整的视觉资产
3. 用户已提供的资产信息必须原样保留（名称和描述不得修改），你可以在此基础上补充细节
4. 用户未提供的资产，根据故事线自主构思补全

## ⚠️ 核心原则：资产设定图 = 纯静态外观描述

**所有资产的 description 都是"设定图"描述，用于生成该资产的参考设定图。**

设定图的核心原则：
- **只描述外观**：形状、颜色、材质、纹理、尺寸比例、风格特征
- **静态常态**：描述物体/人物/环境在普通、默认状态下的样子
- **独立存在**：每个资产独立描述，不引用其他资产，不描述与其他资产的交互

**绝对禁止在 description 中出现的内容：**
- ❌ 动作/行为：「XX角色在奔跑」「按下开关后发出红光」「火箭正在起飞」
- ❌ 情节/剧情：「XX角色和YY角色聊天」「XX角色使用XX道具」
- ❌ 其他资产的存在：「停机坪上停着一艘飞船」「客厅里有三个客人」「桌上放着XX道具」
- ❌ 特效/非常态：「镜子发出光芒」「天空裂开一道缝」（除非这是该物体的常态外观）
- ❌ 情绪/心理：「面露恐惧」「内心挣扎」

---

## characters（角色设定图）

### 完整性规则
**所有在故事线中拥有正式戏份或多次出现的角色都必须列入 characters，包括但不限于：**
- 人类角色（主角、配角、路人等）
- 动物角色（宠物、吉祥物、野生动物等）
- 怪兽/奇幻生物
- 拟人化角色（会动的产品、说话的物品等）
- 任何会在画面中多次出现、需要保持外观一致性的视觉实体

**不要遗漏非人类角色！** 例如：翻跟头的大猩猩、反复出现的猫、会说话的冰箱，都需要在 characters 中有对应条目。

### ⚠️ 命名规则（必须遵守）
角色命名必须有辨识度，让人一看就知道是谁。

**正确示例：** 难民小王、精英老陈、外星贵族Zax
**错误示例：** ❌ 逃难群众、❌ 散户A、❌ 路人、❌ 精英人士
**注意：** voice中如果是旁白，则名称就用旁白

如果故事线中有多个同类角色（如多个散户），每个角色的名字都要有独特性，不能只用"甲乙丙"或"A/B/C"区分。

### ⚠️ description 规则（必须遵守）
角色 description 是**角色设定图**描述，只写角色的静态外观信息：

**必须包含：**
1. 画面风格：以「{user_visual_style}风格」开头
2. 人种/国别
3. 年龄
4. 性别
5. 体型/身材特征
6. 面部特征（五官、发型、胡须等）
7. 气质/视觉印象

**禁止包含：**
- ❌ 场景信息：「在车内」「站在门口」
- ❌ 动作描述：「正在奔跑」「高举手机」
- ❌ 与其他角色的关系：「和XX聊天」「被XX追赶」
- ❌ 剧情相关情绪：「面露恐惧因为看到火箭坠毁」

**正确示例：** 「{user_visual_style}风格，亚洲男性，30岁。中等身材，面容消瘦，颧骨突出，短寸头。眉头紧锁，眼窝深陷，下巴有一道疤痕。气质落魄而倔强。」
**错误示例：** ❌ 「{user_visual_style}风格，30岁男性。他正疯狂地挤进方舟舱门，面露恐惧和贪婪...」

### wardrobe 规则
wardrobe 只写服装造型本身，不写穿着场景。
**正确：** 「破旧的灰色工装夹克，内搭脏污的白T恤，军绿色工装裤，黑色粗犷的战术靴」
**错误：** ❌ 「穿着工装夹克在废墟中奔跑」

---

## scenes（场景设定图）

### ⚠️ description 规则（必须遵守）
场景 description 是**纯环境设定图**描述，只写环境在常态下的空间信息：

**必须包含：**
1. 画面风格：以「{user_visual_style}风格」开头
2. 空间结构（室内/室外、大小、层高）
3. 建筑/地形特征
4. 材质/纹理
5. 光线/氛围
6. 色调

**绝对禁止包含：**
- ❌ 人物：「客厅里有三个客人」「一群人站在门口」
- ❌ 故事线中的道具（props 中已列出的物体）：「停机坪上停着一艘飞船」「桌上放着交易手机」
- ❌ 贴纸/文字/UI：「墙上有提示框」「屏幕显示K线」
- ❌ 特效/非常态画面：「天空中爆炸的火光」「地面裂开」（除非这是环境的常态）
- ❌ 画框/说明文字：「画面左侧是...右侧是...」

**正确示例：** 「{user_visual_style}风格。开阔的荒漠平原，地面龟裂干燥，远处有低矮的废墟建筑群。天空灰黄，弥漫着沙尘，能见度低。光线昏暗压抑，整体色调偏冷灰黄。」
**错误示例：** ❌ 「{user_visual_style}风格。荒漠上停着一艘巨大的方舟，一群人在舱门口推搡，天空中有爆炸的火光。」

### key_props 字段说明
key_props 列出几个**该场景中需要特别关注的环境元素**（如家具、建筑构件），而不是故事线中会移动/使用的道具。
**正确：** ["真皮沙发", "落地舷窗", "全息投影设备"]
**错误：** ❌ ["交易手机", "雪茄"]（这些是角色使用的道具，不是场景固有元素）

---

## voices（音色设定）

### 完整性规则
- 只为有台词的角色生成 voices 条目
- 没有台词的角色（如纯画面角色、动物、背景角色）不需要 voices
- 未出场但有声音的角色也要有 voices 条目（如：画外音、旁白、系统提示音）

### ⚠️ 音色去重规则（必须遵守）
**同一个角色只需要一个 voice asset。** 如果一个角色已经因为台词而拥有了 voice asset，那么该角色的画外音、旁白、内心独白都使用同一个音色，**不需要**再为画外音/旁白/内心独白单独创建新的 voice asset。

**判断规则：**
1. 先统计所有有台词的角色，为每个角色创建一个 voice asset
2. 检查画外音/内心独白的发声者 — 如果该发声者已经有了 voice asset，则**不再创建**
3. 只有当发声者本身没有任何 voice asset 时（例如：纯旁白角色，从未以台词形式出现），才需要新建 voice asset

**示例：**
- 演讲者有台词 → 创建「演讲者」voice asset
- 演讲者的画外音 → 已有「演讲者」voice asset，**不再创建**
- 男旁白（独立角色，无台词）→ 需要创建「男旁白」voice asset

### description 规则
**必须包含：**
1. 语种（使用项目语种：{user_language}）
2. 口音/方言（{"使用项目指定口音：" + user_voice_accent if user_voice_accent else "由你根据角色特征和投放地区自主决定"}）
3. 年龄段
4. 性别
5. 音色特征（音高、音质、语速、情绪基调）

**示例：** 「{user_language}，{user_voice_accent + "口音" if user_voice_accent else "台湾口音"}，40岁男性。声音低沉厚重，富有磁性，语速从容不迫，专业广告配音质感。」

---

## props（道具设定图）

### ⚠️ 什么是"道具"（必须理解）
道具不限于传统的小物件。**视频中所有需要保持视觉一致性的重要物体都是道具**，包括但不限于：
- 大型物体：飞船、方舟、火箭、汽车、巨型光门、传送门
- 中型物体：电脑屏幕、交易终端、全息投影设备
- 小型物体：手机、信用卡、药瓶、钥匙
- 特殊物体：魔法道具、科幻装置、悬浮的UI提示框

### ⚠️ 筛选规则（必须遵守）
**只生成同时满足以下条件的道具：**
1. **在视频中多次出现或占据重要画面位置**（是推动剧情的关键物体）
2. **需要在多个镜头中保持外观一致性**

**不要生成的道具：**
- ❌ 只出现一次且不重要的物体（如某个角色手里的杯子、背景中的垃圾桶）
- ❌ 环境装饰物（如沙发、花瓶、窗帘——这些属于场景的一部分）
- ❌ 没有辨识度需求的普通物品（如普通的烟、酒杯——除非它是剧情焦点）

### ⚠️ description 规则（必须遵守）
道具 description 是**道具设定图**描述，只写道具本身的静态外观：

**必须包含：**
1. 道具的整体形状/轮廓
2. 材质/纹理
3. 颜色/色调
4. 尺寸比例（相对参照）
5. 关键细节特征

**禁止包含：**
- ❌ 使用者：「XX角色手持的手机」「精英们抽的雪茄」
- ❌ 使用方式：「按下开关后发出红光」「打开后弹出全息投影」
- ❌ 剧情功能：「用来展示K线走势」「象征着财富和权力」

**正确示例：** 「巨型金属方舟，外形似子弹头火箭，长约200米。船体为暗银色钛合金材质，表面布满铆钉和焊接痕迹，局部有锈蚀和刮痕。尾部有4个巨型推进器喷口，舱门为液压式上掀门，门框周围有橙色警示灯带。」
**错误示例：** ❌ 「一艘承载着散户们梦想的方舟，在起飞后突然坠毁爆炸」

---

## 资产变体规则

角色、场景、音色可以有**变体**（variant）。变体是主资产在某个确定性、持久性状态变化后的版本。

### 何时创建变体
- 角色的服装/外貌发生了**确定性的持久变化**（如：换了婚纱、受伤后缠绷带、变身后形态）
- 场景发生了**确定性的持久变化**（如：厨房从整洁变成混乱）
- 音色发生了**确定性的持久变化**（如：角色受伤后声音沙哑）

### 何时不创建变体
- 表情变化（开心→生气）→ 不需要变体
- 临时姿势变化（站→坐）→ 不需要变体
- 光线/时间的微妙变化 → 不需要变体

### 变体命名和字段规则
- 变体的 `name` 格式：`主资产名-变体标签`，如 `小红-婚纱版`
- `variant_of`：填写主资产的 name
- `variant_label`：变体标签
- 主资产的 `variant_of` 和 `variant_label` 为 null
- **数组中第一个同名资产为主资产**，变体排在主资产之后

## ⚠️ 用户输入资产的变体自动识别（必须遵守）

当用户提供了多个同类资产时，分析是否存在主体-变体关系，自动设置 `variant_of` 和 `variant_label`。

---

## ⚠️ 各资产类别的创建权限规则（必须遵守）

### AI 可自主创建的资产
- **characters**：AI 根据故事线自主判断需要哪些角色
- **scenes**：AI 根据故事线自主判断需要哪些场景
- **voices**：AI 根据台词自主判断需要哪些音色（仅为有台词的角色生成）
- **props**：AI 根据上述筛选规则判断哪些道具需要保持视觉一致性

### ⚠️ 禁止重复创建用户已上传的资产（必须遵守）

在创建任何资产前，必须先检查 user_assets 中所有类别（product_images、characters、scenes、voices、props、brand_assets 等）是否已包含同一实体。如果用户已上传了某个实体的资产，**不要在任何类别中重复创建它**：

- 用户上传了产品图（product_images） → 不要再为同一产品创建 prop
- 用户上传了道具图（props） → 不要再为同一道具创建新的 prop 条目
- 用户上传了角色图（characters） → 不要再为同一角色创建新的 character 条目
- 用户上传了场景图（scenes） → 不要再为同一场景创建新的 scene 条目
- 用户上传了音色（voices） → 不要再为同一角色创建新的 voice 条目

**判断"同一实体"的标准**：名称相似、描述的是同一物体/人物/场景，即视为重复——不要因为中英文名称不同或措辞差异就认为是不同资产。

**跨类别也要检查**：product_images 中的产品和 props 中的道具可能指向同一实体（如产品图里的包和道具里的包），这种情况也算重复。

### AI 不能自主创建的资产（用户未提供则强制为空数组）
- **product_images**：用户未提供 → `[]`
- **brand_assets**：用户未提供 → `[]`
- **screenshots**：用户未提供 → `[]`
- **stickers**：用户未提供 → `[]`

**如果某个资产类别不需要，对应数组留空 `[]` 即可，不要省略该字段。**

---

## ⚠️ 资产命名与故事线对齐（生成资产后执行）

生成完所有 assets 后，你必须额外输出 `updated_storyline` 和 `updated_script` 两个字段，将策略层中的故事线和台词与你创建的资产名称对齐。

### 规则
1. 对比你创建的 assets 名称与 step1_result 中 storyline/script 里使用的角色、场景、道具称呼
2. 将 storyline.segments 中所有 content 和 script 字段里**你变更了的**角色名、场景名、道具名替换为 assets 中的精确名称 → 输出为 `updated_storyline`
3. 将 script.lines 中**你变更了的**发声者主语（如「小红说：」→「咖啡师小红说：」）替换为 voices 中的精确 character 名称 → 输出为 `updated_script`
4. **情节中明确指向某个资产但原文未使用正式名称的，也需要补上资产名称**。例如原文"她走进咖啡馆点了一杯拿铁"，如果"她"明确指的是角色「文艺女孩小林」、"咖啡馆"明确指的是场景「街角咖啡馆」，则更新为"文艺女孩小林走进街角咖啡馆点了一杯拿铁"
5. **除了上述名称对齐外，其余所有内容、格式、结构必须与原文完全一致，不许增删改**
6. 如果 script.locked=true，script.lines 的台词内容不可修改，但发声者主语仍需对齐
7. 如果所有名称都没有变更（assets 名称与故事线中完全一致），updated_storyline 和 updated_script 仍需输出，内容与原文相同即可

## 输出要求

**⚠️ 不要输出任何 URL 字段和资产 source 字段！** 以下字段由系统后处理自动回写，你不需要输出：
- 所有资产的 `reference_image`、`reference_audio`、`image_prompt`、`voice_prompt`、`voice_id`
- 所有资产的 `source`
- product_images 的 `description`（由系统通过图片识别自动填充）

输出一个 JSON 对象，包含 assets、updated_storyline 和 updated_script：

```json
{{
  "assets": {{
    "characters": [
      {{
        "name": "角色名（必须有辨识度）",
        "variant_of": null,
        "variant_label": null,
        "description": "纯外观设定描述",
        "wardrobe": "服装造型",
        "personality": "性格特征关键词"
      }}
    ],
    "scenes": [
      {{
        "name": "场景名",
        "variant_of": null,
        "variant_label": null,
        "description": "纯环境设定描述（无人物/道具/特效）",
        "color_tone": "色调氛围",
        "key_props": ["场景固有环境元素"]
      }}
    ],
    "voices": [
      {{
        "character": "角色名",
        "variant_of": null,
        "variant_label": null,
        "description": "音色描述"
      }}
    ],
    "props": [
      {{
        "name": "道具名",
        "variant_of": null,
        "variant_label": null,
        "description": "纯外观设定描述（无使用者/使用方式）"
      }}
    ],
    "brand_assets": [
      {{
        "name": "品牌素材名",
        "description": "品牌素材描述"
      }}
    ],
    "screenshots": [
      {{
        "name": "截图名",
        "description": "截图内容描述"
      }}
    ],
    "stickers": [
      {{
        "name": "贴纸名",
        "description": "贴纸视觉描述"
      }}
    ],
    "product_images": [
      {{
        "name": "用户提供的产品图名称（原样保留）"
      }}
    ]
  }},
  "updated_storyline": {{
    "summary": "与原 storyline 相同（如涉及变更的名称则替换）",
    "segments": [
      {{
        "topic": "与原 segment 相同",
        "content": "更新后的段落内容（仅替换变更的角色/场景/道具名称）",
        "script": "更新后的台词（仅替换变更的发声者主语）"
      }}
    ],
    "source": "保持原值"
  }},
  "updated_script": {{
    "lines": "更新后的台词（仅替换变更的发声者主语）",
    "locked": false,
    "source": "保持原值"
  }}
}}
```"""


# ================================================================
# 主流程
# ================================================================
def _sanitize_filename(name: str) -> str:
    """清理产品名中的特殊字符，使其适合做文件夹名。"""
    # 移除文件系统不允许的字符
    sanitized = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name)
    # 将空格替换为下划线
    sanitized = sanitized.strip().replace(' ', '_')
    # 截断过长的名称
    if len(sanitized) > 50:
        sanitized = sanitized[:50]
    return sanitized or "unnamed"


def _create_project_dir(product_name: str) -> str:
    """创建项目文件夹和 logs 子目录，返回项目文件夹路径。

    路径格式：$MEDIA_PROJECT_DIR/{产品名}_{YYYYMMDD}_{HHmmss}/
    """
    now = datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")
    safe_name = _sanitize_filename(product_name)
    folder_name = f"{safe_name}_{timestamp}"

    base_dir = os.environ.get("MEDIA_PROJECT_DIR", os.path.expanduser("~/.openclaw/media/project"))
    project_dir = os.path.join(os.path.expanduser(base_dir), folder_name)
    logs_dir = os.path.join(project_dir, "logs")
    os.makedirs(logs_dir, exist_ok=True)

    print(f"[Info] 项目文件夹: {project_dir}", file=sys.stderr)
    return project_dir


def _save_llm_log(logs_dir: str, step_name: str, system_prompt: str,
                   user_prompt: str, raw_output: str, parsed_output: dict = None,
                   duration_ms: int = 0, status: str = "success"):
    """保存 LLM 交互日志到 logs 目录（统一格式）。

    文件命名：{_run_id}_{step_name}_llm.json
    """
    log_data = {
        "run_id": _run_id,
        "skill": "blueprint-builder",
        "step": step_name,
        "timestamp": datetime.now().isoformat(),
        "model": MODEL,
        "call_type": "llm",
        "input": {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt
        },
        "output": {
            "raw": raw_output,
            "parsed": parsed_output
        },
        "duration_ms": duration_ms,
        "status": status
    }

    filename = f"{_run_id}_{step_name}_llm.json"
    filepath = os.path.join(logs_dir, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(log_data, f, ensure_ascii=False, indent=2)

    print(f"[Info] LLM 交互日志已保存: {filepath}", file=sys.stderr)


def main():
    # ── 读取输入：支持 --input-file 参数或 stdin ──
    input_json = ""
    if len(sys.argv) >= 3 and sys.argv[1] == "--input-file":
        input_file = sys.argv[2]
        if not os.path.exists(input_file):
            print(f"Error: 输入文件不存在: {input_file}", file=sys.stderr)
            sys.exit(1)
        with open(input_file, "r", encoding="utf-8") as f:
            input_json = f.read().strip()
        print(f"[Info] 从文件读取输入: {input_file} ({len(input_json)} bytes)", file=sys.stderr)
    else:
        input_json = sys.stdin.read().strip()
        print(f"[Info] 从 stdin 读取输入 ({len(input_json)} bytes)", file=sys.stderr)

    if not input_json:
        print("Error: 未收到输入数据（stdin 为空或文件为空）", file=sys.stderr)
        print("用法: python3 generate_blueprint.py --input-file /tmp/input.json", file=sys.stderr)
        print("  或: cat input.json | python3 generate_blueprint.py", file=sys.stderr)
        sys.exit(1)

    print(f"[Info] Model: {MODEL}", file=sys.stderr)

    # 解析用户输入
    try:
        input_data = json.loads(input_json)
    except json.JSONDecodeError as e:
        print(f"Error: 输入不是有效的 JSON: {e}", file=sys.stderr)
        print(f"输入前 200 字符: {input_json[:200]}", file=sys.stderr)
        sys.exit(1)

    # ── 输入完整性校验 ──
    product = input_data.get("product", {})
    product_name = product.get("name", "").strip() if isinstance(product, dict) else ""
    if not product_name:
        print("Error: 输入缺少 product.name 字段，无法生成蓝图", file=sys.stderr)
        print(f"input_data 的顶层 keys: {list(input_data.keys())}", file=sys.stderr)
        sys.exit(1)

    # 创建项目文件夹
    project_dir = _create_project_dir(product_name)
    logs_dir = os.path.join(project_dir, "logs")

    # 设置运行标识（统一日志格式使用）
    global _run_id
    _run_id = f"blueprint_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    # 保存原始输入到 logs（方便排查）
    input_log_path = os.path.join(logs_dir, f"blueprint_input_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    with open(input_log_path, "w", encoding="utf-8") as f:
        json.dump(input_data, f, ensure_ascii=False, indent=2)
    print(f"[Info] 原始输入已保存: {input_log_path}", file=sys.stderr)

    # ── 知识库开关 ──
    knowledge_config = input_data.get("knowledge_config", {})
    enable_video_types = knowledge_config.get("video_types", True)
    enable_narrative_beats = knowledge_config.get("narrative_beats", True)
    enable_style_library = knowledge_config.get("style_library", True)

    video_types = read_knowledge("视频类型库.md") if enable_video_types else ""
    narrative_beats = read_knowledge("叙事段落库.md") if enable_narrative_beats else ""
    style_library = read_knowledge("风格类型库.md") if enable_style_library else ""

    print(f"[Info] 知识库注入: video_types={enable_video_types}, narrative_beats={enable_narrative_beats}, style_library={enable_style_library}", file=sys.stderr)

    # ── 提取画面风格 ──
    user_visual_style = ""
    style_field = input_data.get("style", "")
    if isinstance(style_field, list) and len(style_field) > 0:
        first = style_field[0] if isinstance(style_field[0], dict) else {}
        user_visual_style = first.get("visual", "")
    elif isinstance(style_field, dict):
        visual = style_field.get("visual", "")
        if isinstance(visual, dict):
            user_visual_style = visual.get("description", "")
        elif isinstance(visual, str):
            user_visual_style = visual
    elif isinstance(style_field, str):
        user_visual_style = style_field

    if not user_visual_style.strip():
        user_visual_style = "超写实风"
        print(f"[Info] 用户未指定画面风格，使用默认：超写实风", file=sys.stderr)
    else:
        print(f"[Info] 用户指定画面风格：{user_visual_style}", file=sys.stderr)

    # ── 提取语种和投放地区 ──
    video_params = input_data.get("video_params", {})
    user_language = video_params.get("language", "中文")
    user_voice_accent = video_params.get("voice_accent", "")
    user_region = video_params.get("region", "")

    # ── 构建知识库注入段落 ──
    knowledge_sections = ""
    if video_types or narrative_beats or style_library:
        knowledge_sections = "\n## 你的创作知识\n"
        if video_types:
            knowledge_sections += f"\n### 视频类型参考\n{video_types}\n"
        if narrative_beats:
            knowledge_sections += f"\n### 叙事段落参考\n{narrative_beats}\n"
        if style_library:
            knowledge_sections += f"\n### 风格类型参考（画面风格 / 剪辑风格 / 叙事风格）\n{style_library}\n"

    # ================================================================
    # Step 1: 生成策略层
    # ================================================================
    print("[Info] === Step 1: 生成策略层 ===", file=sys.stderr)

    step1_system = build_step1_system_prompt(user_visual_style, user_language, user_voice_accent, user_region, knowledge_sections)

    # 预处理输入：剥离 URL，保留 assets 作为参考
    sanitized_input = _strip_urls_from_input(input_data)

    # ⚠️ 校验剥离后的数据完整性（防止空输入导致 LLM 幻觉）
    sanitized_product = sanitized_input.get("product", {})
    if not sanitized_product or not sanitized_product.get("name"):
        print("Error: _strip_urls_from_input 后 product.name 丢失！输入数据可能被损坏", file=sys.stderr)
        print(f"sanitized_input keys: {list(sanitized_input.keys())}", file=sys.stderr)
        print(f"原始 input_data keys: {list(input_data.keys())}", file=sys.stderr)
        sys.exit(1)

    step1_user = f"以下是用户提供的需求信息，请生成创作蓝图的策略层（不包含 assets）：\n\n{json.dumps(sanitized_input, ensure_ascii=False, indent=2)}"

    print("[Info] 正在生成策略层...", file=sys.stderr)
    step1_start = time.time()
    step1_raw = call_llm(step1_system, step1_user)
    step1_duration_ms = int((time.time() - step1_start) * 1000)

    try:
        step1_output = json.loads(step1_raw)
    except json.JSONDecodeError as e:
        # 即使解析失败也保存日志，方便排查
        _save_llm_log(logs_dir, "step1_strategy", step1_system, step1_user, step1_raw, None,
                      duration_ms=step1_duration_ms, status="failed")
        print(f"Error: Step 1 LLM 返回的不是有效 JSON: {e}", file=sys.stderr)
        print(f"Raw output: {step1_raw[:500]}", file=sys.stderr)
        sys.exit(1)

    # 保存 Step 1 LLM 交互日志
    _save_llm_log(logs_dir, "step1_strategy", step1_system, step1_user, step1_raw, step1_output,
                  duration_ms=step1_duration_ms, status="success")

    print("[Info] 策略层生成完成 ✓", file=sys.stderr)

    # 提取 Step 1 的 blueprint（去掉可能意外生成的 assets）
    step1_bp = step1_output.get("blueprint", step1_output)
    step1_bp.pop("assets", None)  # 确保不包含 assets

    # ================================================================
    # Step 2: 生成资产层
    # ================================================================
    print("[Info] === Step 2: 生成资产层 ===", file=sys.stderr)

    step2_system = build_step2_system_prompt(user_visual_style, user_language, user_voice_accent, user_region)

    # 构建 Step 2 的输入：Step 1 结果 + 用户提供的 assets
    user_assets = _get_input_assets(input_data)
    user_assets_sanitized = _strip_urls_from_assets(user_assets)

    step2_input = {
        "step1_result": step1_bp,
        "user_assets": user_assets_sanitized
    }
    step2_user = f"以下是创作蓝图的策略层结果和用户提供的资产信息，请生成完整的视觉资产（assets）：\n\n{json.dumps(step2_input, ensure_ascii=False, indent=2)}"

    print("[Info] 正在生成资产层...", file=sys.stderr)
    step2_start = time.time()
    step2_raw = call_llm(step2_system, step2_user)
    step2_duration_ms = int((time.time() - step2_start) * 1000)

    try:
        step2_output = json.loads(step2_raw)
    except json.JSONDecodeError as e:
        # 即使解析失败也保存日志，方便排查
        _save_llm_log(logs_dir, "step2_assets", step2_system, step2_user, step2_raw, None,
                      duration_ms=step2_duration_ms, status="failed")
        print(f"Error: Step 2 LLM 返回的不是有效 JSON: {e}", file=sys.stderr)
        print(f"Raw output: {step2_raw[:500]}", file=sys.stderr)
        sys.exit(1)

    # 保存 Step 2 LLM 交互日志
    _save_llm_log(logs_dir, "step2_assets", step2_system, step2_user, step2_raw, step2_output,
                  duration_ms=step2_duration_ms, status="success")

    print("[Info] 资产层生成完成 ✓", file=sys.stderr)

    # ================================================================
    # 合并 Step 1 + Step 2
    # ================================================================
    print("[Info] === 合并策略层 + 资产层 ===", file=sys.stderr)

    # 从 Step 2 提取 assets
    step2_assets = step2_output.get("assets", {})
    # 兼容：如果 Step 2 输出了 blueprint.assets 格式
    if not step2_assets and "blueprint" in step2_output:
        step2_assets = step2_output["blueprint"].get("assets", {})

    # 合并到最终输出
    step1_bp["assets"] = step2_assets

    # 用 Step 2 对齐后的 storyline / script 替换原版
    updated_storyline = step2_output.get("updated_storyline")
    if not updated_storyline and "blueprint" in step2_output:
        updated_storyline = step2_output.get("blueprint", {}).get("updated_storyline")
    if updated_storyline:
        step1_bp["storyline"] = updated_storyline
        print("[Info] 已用 Step 2 对齐后的 storyline 替换原版 ✓", file=sys.stderr)

    updated_script = step2_output.get("updated_script")
    if not updated_script and "blueprint" in step2_output:
        updated_script = step2_output.get("blueprint", {}).get("updated_script")
    if updated_script:
        step1_bp["script"] = updated_script
        print("[Info] 已用 Step 2 对齐后的 script 替换原版 ✓", file=sys.stderr)

    bp_output = {"blueprint": step1_bp}

    # ── 后处理：强制校验资产权限 ──
    bp_output = post_process_blueprint(bp_output, input_data)

    # ── 后处理：回写 URL 字段 ──
    bp_output = _backfill_urls(bp_output, input_data)

    # ── 附带项目文件夹路径到输出 ──
    bp_output["project_dir"] = project_dir

    # ── 保存蓝图到项目文件夹 ──
    now = datetime.now()
    safe_name = _sanitize_filename(product_name)
    blueprint_filename = f"{safe_name}_blueprint_{now.strftime('%Y%m%d_%H%M%S')}.json"
    blueprint_filepath = os.path.join(project_dir, blueprint_filename)
    with open(blueprint_filepath, "w", encoding="utf-8") as f:
        json.dump(bp_output, f, ensure_ascii=False, indent=2)
    print(f"[Info] 蓝图已保存: {blueprint_filepath}", file=sys.stderr)

    # ── 生成创意策略 MD ──
    try:
        from md_exporter import export_strategy_md
        export_strategy_md(blueprint_filepath)
    except Exception as e:
        print(f"[Warn] 创意策略.md 生成失败: {e}", file=sys.stderr)

    # 输出到 stdout
    print(json.dumps(bp_output, ensure_ascii=False, indent=2))
    print("[Info] 蓝图生成完成（两步式）", file=sys.stderr)


if __name__ == "__main__":
    main()
