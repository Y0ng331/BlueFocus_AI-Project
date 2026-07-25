# input_json 完整结构与字段说明

## JSON 结构示例

```json
{
  "product": {
    "name": "产品名",
    "description": "产品描述",
    "selling_points": ["卖点1", "卖点2"]
  },
  "video_params": {
    "duration": "35s",
    "aspect_ratio": "9:16",
    "region": "中国大陆",
    "language": "中文",
    "voice_accent": "北京话"
  },
  "purpose": "种草转化",
  "target_audience": "用户提供的目标人群描述或空字符串",
  "brand_tone": "用户提供的品牌调性或空字符串",
  "storyline": "用户提及的视频内容完整部分，原文写入不做拆分改造，用户没给就是空字符串",
  "script": {
    "lines": "用户确认固定的台词原文，未确认固定则为空字符串",
    "locked": false
  },
  "assets": {
    "product_images": [
      {
        "name": "产品名-主体展示图",
        "description": "",
        "type": "主体展示图",
        "reference_image": "https://..."
      }
    ],
    "characters": [
      {
        "name": "角色名",
        "description": "形象描述",
        "reference_image": "url或空字符串"
      }
    ],
    "scenes": [
      {
        "name": "场景名",
        "description": "场景描述",
        "reference_image": "url或空字符串"
      }
    ],
    "voices": [
      {
        "character": "角色名",
        "description": "音色描述",
        "reference_audio": "url或空字符串"
      }
    ],
    "props": [
      {
        "name": "道具名",
        "description": "道具外观描述",
        "reference_image": ""
      }
    ],
    "brand_assets": [
      {
        "name": "品牌素材名",
        "description": "品牌素材描述(logo/icon/图标)",
        "reference_image": ""
      }
    ],
    "screenshots": [
      {
        "name": "截图名",
        "description": "截图内容描述（手机/电脑界面）",
        "reference_image": ""
      }
    ],
    "stickers": [
      {
        "name": "贴纸名",
        "description": "贴纸视觉描述",
        "reference_image": ""
      }
    ]
  },
  "style": [
    {
      "narrative": "叙事风格描述",
      "visual": "画面风格描述",
      "editing": "剪辑风格描述"
    }
  ],
  "knowledge_config": {
    "video_types": true,
    "narrative_beats": true,
    "style_library": true
  }
}
```

## 字段说明

**video_params.duration：** 支持精确值（如 `"35s"`）或范围（如 `"30s-45s"`）。脚本均能正确处理。

**storyline：** 用户提及的视频内容相关的完整部分，原文写入不做任何拆分或改造。可能包括段落结构、点子、主题、完整故事线或完整台词文案等。用户没给就是空字符串。

**script：**
- `lines`：仅当用户明确确认"固定台词文案"时，从用户输入中单独抽取台词内容写入。未确认固定则为空字符串。
- `locked`：用户确认固定台词时为 `true`，否则为 `false`。

**⚠️ storyline 和 script 的写入规则：**

**storyline（视频内容方向）：**
- 存放用户提及的视频内容相关的**完整部分**，不要进行任何改动
- 可能包括：段落结构、点子、主题、完整故事线或完整台词文案等
- 用户说了什么就原文写入 storyline，**不要拆分、不要改造、不要提炼**
- 用户没给就是空字符串

**script（固定台词文案）：**
- **仅当用户明确确认"固定台词文案"时**，才从用户输入中单独抽取台词相关内容写入 `script.lines`，并将 `locked` 置为 `true`
- 用户未确认固定（默认情况）→ `lines` 为空字符串，`locked` 为 `false`
- 注意区分：用户在 storyline 中提到的台词内容≠固定台词。只有用户明确说"固定/锁定台词"才算

**⚠️ 台词角色标注规则（适用于 storyline 和 script）：**
- 画外音必须标注角色：`<角色名>的画外音：xxx`
- 内心独白必须标注角色：`<角色名>的内心独白：xxx`
- 旁白不标注角色名，但多个旁白需区分：`男旁白：xxx`、`女旁白：xxx`
- 每一句有声音的文案都必须能明确对应到一个发声者

**⚠️ 音色资产去重规则：**
- 同一个角色只需一个 voice asset，该角色的台词、画外音、内心独白共用同一音色
- 只有当发声者本身没有 voice asset 时（如纯旁白角色），才需要新建

**assets：** 8 个资产类别统一包在 `assets` 对象下。只有当用户明确提供了该类别的资产时才填入具体内容。用户没有提供的类别直接传空数组 `[]`。不要替用户编造资产内容。

**reference_image / reference_audio 的 URL 格式：**
- 标准 HTTPS URL：`https://example.com/image.jpg`
- 火山人像库 asset ID：`asset://asset-YYYYMMDDHHMMSS-xxxxx`（如 `asset://asset-20260224194437-qrx6c`）。这是火山引擎人像库的专属标识格式，用于引用已入库的人物形象，在后续视频生成环节会自动解析。
- 两种格式均为合法输入，直接透传即可。

**product_images：** 产品图资产，仅用户提供，AI 不可自行创建。每张产品图的命名规则：
- 用户标注了类型（主体展示图/细节图/演示图/开箱图/组装图/效果图等）→ `name` 为 `<产品名-类型>`
- 用户未标注类型 → `name` 为 `<产品名-图N>`（N 从 1 开始），`type` 留空
- `description` 留空，由资产生成阶段通过 AI 图片识别自动填充
- `reference_image` 为用户提供的图片 URL

**knowledge_config：** 控制三个创作知识库是否注入 system_prompt，默认全部开启（`true`）。设为 `false` 则不注入对应知识库，可减少 token 消耗或在不需要参考库时关闭。
- `video_types`：视频类型库
- `narrative_beats`：叙事段落库
- `style_library`：风格类型库
