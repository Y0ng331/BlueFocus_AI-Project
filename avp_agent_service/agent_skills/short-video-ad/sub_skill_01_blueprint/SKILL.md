# sub_skill_01_blueprint — 需求收集与创作蓝图生成

## 目标

通过 `ask_user_interact` 交互表单收集用户短视频需求，整理为 input_json 后调用外部 LLM 生成完整的创作蓝图 JSON。

**主 agent 的职责是收集和整理信息，不要自己做创作决策。创作蓝图的构思由外部 LLM 完成。**

## 步骤

### 1. 表单收集

> **快速通道**：如果用户在对话中已一次性提供了全部必填信息（产品名、描述、卖点、时长、画面比例、地区、语种），可跳过表单直接进入脚本执行。

调用 `ask_user_interact` 推送结构化表单，一次收集全部信息：

```python
ask_user_interact(
    interaction_type="svad_blueprint_input",
    title="短视频广告 - 需求收集",
    tabs=[
        {
            "key": "product",
            "label": "产品信息",
            "description": "填写产品基本信息和视频参数",
            "fields": [
                {"key": "product_name", "type": "text", "label": "产品/主题名称", "required": True, "placeholder": "如：某某防晒霜"},
                {"key": "product_description", "type": "textarea", "label": "产品简要描述", "required": True, "placeholder": "一句话描述产品是什么、做什么用的", "rows": 2},
                {"key": "selling_points", "type": "textarea", "label": "核心卖点（1-3个）", "required": True, "placeholder": "每行一个卖点", "rows": 3},
                {"key": "duration", "type": "text", "label": "视频时长", "required": True, "placeholder": "如 35s 或 30s-45s"},
                {"key": "aspect_ratio", "type": "select", "label": "画面比例", "required": True, "value": "9:16",
                 "options": [
                     {"label": "9:16 竖屏", "value": "9:16"},
                     {"label": "16:9 横屏", "value": "16:9"},
                     {"label": "1:1 方形", "value": "1:1"},
                     {"label": "4:5", "value": "4:5"},
                     {"label": "3:4", "value": "3:4"}
                 ]},
                {"key": "region", "type": "text", "label": "投放地区", "required": True, "placeholder": "如：中国大陆、东南亚、北美"},
                {"key": "language", "type": "text", "label": "语种", "required": True, "placeholder": "如：中文、英语、日语"},
                {"key": "voice_accent", "type": "text", "label": "口音/方言", "placeholder": "不填则由 AI 决定"}
            ]
        },
        {
            "key": "creative",
            "label": "创作方向",
            "description": "选填，未填写的项由 AI 自主构思",
            "fields": [
                {"key": "purpose", "type": "select", "label": "传播目的",
                 "options": [
                     {"label": "种草转化", "value": "种草转化"},
                     {"label": "品牌曝光", "value": "品牌曝光"},
                     {"label": "活动推广", "value": "活动推广"},
                     {"label": "新品发布", "value": "新品发布"},
                     {"label": "其他", "value": "其他"}
                 ]},
                {"key": "target_audience", "type": "text", "label": "目标人群", "placeholder": "如：25-35岁都市女性"},
                {"key": "brand_tone", "type": "text", "label": "品牌调性", "placeholder": "如：年轻活力、高端质感"},
                {"key": "storyline", "type": "textarea", "label": "视频内容方向", "placeholder": "描述你想要的视频情节/故事线，不填则由 AI 构思", "rows": 5},
                {"key": "script_lines", "type": "textarea", "label": "固定台词", "placeholder": "如需锁定台词文案请填写，留空则由 AI 创作", "rows": 3},
                {"key": "script_locked", "type": "checkbox", "label": "锁定台词（AI 不可修改）", "value": false}
            ]
        },
        {
            "key": "materials",
            "label": "素材资源",
            "description": "选填，贴入公网可访问的 URL 即可（暂不支持上传）",
            "fields": [
                {"key": "info_hint", "type": "info", "content": "以下素材均为选填。AI 会自动生成角色、场景、道具、语音等资产。\n\n**产品图、品牌素材、截图、贴纸** 需要您提供，AI 无法自动生成。"},
                {"key": "product_image_1", "type": "media_info", "label": "产品图1（主体展示图）", "accept": ["image"], "description": "产品主图，贴入图片 URL"},
                {"key": "product_image_2", "type": "media_info", "label": "产品图2（可选）", "accept": ["image"]},
                {"key": "brand_asset", "type": "media_info", "label": "品牌素材（logo/icon）", "accept": ["image"]},
                {"key": "screenshot", "type": "media_info", "label": "界面截图", "accept": ["image"]},
                {"key": "sticker", "type": "media_info", "label": "贴纸素材", "accept": ["image"]}
            ]
        },
        {
            "key": "advanced",
            "label": "高级设置",
            "description": "选填，控制 AI 创作参考库",
            "fields": [
                {"key": "knowledge_video_types", "type": "checkbox", "label": "启用视频类型库", "value": true},
                {"key": "knowledge_narrative_beats", "type": "checkbox", "label": "启用叙事段落库", "value": true},
                {"key": "knowledge_style_library", "type": "checkbox", "label": "启用风格类型库", "value": true}
            ]
        }
    ],
    context={}
)
```

### 2. 解析表单响应

用户提交后，收到 `interaction_response` JSON，按 tab key 映射到 input_json：

| 表单字段 | input_json 路径 |
|---|---|
| `product.product_name` | `product.name` |
| `product.product_description` | `product.description` |
| `product.selling_points` | `product.selling_points`（按换行拆为数组） |
| `product.duration` | `video_params.duration` |
| `product.aspect_ratio` | `video_params.aspect_ratio` |
| `product.region` | `video_params.region` |
| `product.language` | `video_params.language` |
| `product.voice_accent` | `video_params.voice_accent` |
| `creative.purpose` | `purpose` |
| `creative.target_audience` | `target_audience` |
| `creative.brand_tone` | `brand_tone` |
| `creative.storyline` | `storyline` |
| `creative.script_lines` | `script.lines` |
| `creative.script_locked` | `script.locked` |
| `materials.product_image_*` | `assets.product_images[]`（url → reference_image） |
| `materials.brand_asset` | `assets.brand_assets[]` |
| `materials.screenshot` | `assets.screenshots[]` |
| `materials.sticker` | `assets.stickers[]` |
| `advanced.knowledge_*` | `knowledge_config.*` |

**media_info 字段映射规则**：取返回的 `{url, name, media_type}` 中的 `url` 写入对应资产的 `reference_image`，`name` 写入资产的 `name`。空值（用户未填）→ 不生成该资产条目。

### 3. 脚本执行

**Step 1 — 用 Python json.dump 写入临时文件（禁止 Write 工具直接写 JSON）**

```bash
python3 -c "
import json
data = <构造 dict>
with open('/tmp/blueprint_input.json', 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print('JSON written OK')
"
```

**Step 2 — 执行脚本**

```
run_python_script: tools/generate_blueprint.py
args: --input-file /tmp/blueprint_input.json
stdout: /tmp/blueprint_output.json
stderr: /tmp/blueprint.log
```

### 4. 处理输出

脚本自动完成：创建项目文件夹、保存蓝图文件、保存 LLM 交互日志。

你需要：
1. 读取输出 JSON，获取 `project_dir` 字段
2. 向用户展示蓝图摘要（视频类型、故事线、人物、场景、风格等）
3. 询问用户确认

### 5. 用户确认后

检查蓝图中所有资产的 `reference_image` 和 `reference_audio` 字段：

- **存在空值** → 提示用户需执行【资产生成】补全，等待确认
- **全部已填充** → 提示可直接执行【脚本生成】

> 任何 `reference_image` 或 `reference_audio` 为空时，不能跳过资产生成。

## input_json 结构

完整字段说明见 `knowledge/input_schema.md`。

关键规则：
- 资产图片 URL 统一用 `reference_image`，语音 URL 统一用 `reference_audio`（禁止 `url`、`image_url` 等别名）
- `storyline` 原文写入不做改造
- `script.locked` 仅在用户明确确认"固定台词"时为 `true`

## 资产创建权限

| AI 可自主创建 | AI 不可创建（用户未提供则空数组） |
|---|---|
| characters, scenes, voices, props | product_images, brand_assets, screenshots, stickers |

## 注意事项

- storyline 中的台词必须标注角色（画外音/内心独白/旁白）
- 同一角色只需一个 voice asset
- `knowledge_config` 默认全开，可选择关闭以节省 token
