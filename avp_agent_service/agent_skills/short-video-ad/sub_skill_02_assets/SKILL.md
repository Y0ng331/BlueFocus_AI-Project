# sub_skill_02_assets — 全类别资产生成

## 目标

根据创作蓝图自动生成全部视觉和音频资产（角色图、场景图、道具图、语音音色），执行资产识别，并将人脸资产上传至火山引擎资产库。

## 执行规则

**规则 1: Bash timeout 设为 600000（10 分钟）**

**规则 2: 使用统一脚本 `run_assets.py` 一条命令完成**

**规则 3: 看 `_asset_` 文件的 `status` 字段判断完成状态**
- `completed` → 全部成功
- `partial_failed` → 部分失败
- `failed` → 全部失败

## 步骤

### 1. 全量执行（推荐）

```
run_python_script: tools/run_assets.py
args: --blueprint /path/to/blueprint.json
```

脚本自动：智能跳过已有资产 → Phase 1 主资产并发生成 → Phase 2 变体资产 → AI URL 同步 → 资产识别（视觉 LLM） → 产品主图生成 → 人脸资产入库 → 回填蓝图

### 2. 部分重跑（指定资产修改）

```
run_python_script: tools/run_assets.py
args: --blueprint /path/to/blueprint.json --only characters/小王,scenes/破旧宿舍,voices/老李
```

### 3. 单资产修改

```
# 修改建议模式
run_python_script: tools/update_asset.py
args: --asset-file <asset.json> --blueprint <蓝图.json> --name "角色名" --feedback "修改建议"

# 直接替换提示词
run_python_script: tools/update_asset.py
args: --asset-file <asset.json> --blueprint <蓝图.json> --name "角色名" --new-prompt "新提示词"

# 重试
run_python_script: tools/update_asset.py
args: --asset-file <asset.json> --blueprint <蓝图.json> --name "角色名" --retry
```

## 涉及的平台 API

| api_code | 调用场景 | 备注 |
|---|---|---|
| `svad_llm_chat` | prompt 生成（图片/语音描述词） | OpenAI 兼容 |
| `svad_llm_vision` | 资产识别（图片理解） | 多模态，gemini-3-flash |
| `svad_image_create` + `svad_image_query` | 图片生成 | 异步轮询，最长 45 分钟 |
| `svad_tts_minimax` | 中文语音生成 | 返回 hex 音频 |
| `svad_tts_elevenlabs` | 非中文语音生成 | 返回 base64 音频 |
| `svad_tos_upload` | 语音 MP3 上传 CDN | TOS SDK |
| `svad_face_group_create` | 创建人脸资产组 | volcengine_visual |
| `svad_face_asset_upload` + `svad_face_asset_query` | 人脸图片上传+轮询 | 异步，最长 5 分钟 |

## 任务完成标准

全部满足才算完成：
- `_asset_` 文件 `status` 为 `completed`
- 蓝图中 characters/scenes/props 的 `reference_image` + `image_prompt` 已填充
- voices 的 `voice_id` + `voice_prompt` + `reference_audio` 已填充
- product_images 的 `description` 已填充，含 AI 生成的产品主图
- 所有图片资产的 `has_human_face` 已填充

## 输出

- 资产状态文件：`<项目文件夹>/{产品名}_asset_YYYYMMDD_HHMMSS.json`
- 语音 MP3：`<项目文件夹>/asset/voice/`
- 日志：`<项目文件夹>/logs/asset_YYYYMMDD_HHMMSS.log`
- 蓝图回填：reference_image、image_prompt、voice_id、voice_prompt、reference_audio、has_human_face、description、asset:// URI

## 用户确认表单

资产生成完成后（status=completed 或 partial_failed），推送 `ask_user_interact` 让用户 Review 生成结果：

```python
ask_user_interact(
    interaction_type="svad_asset_review",
    title="资产生成结果 - 确认",
    tabs=[
        {
            "key": "characters",
            "label": "角色形象",
            "description": "AI 生成的角色图片，确认或要求修改",
            "fields": [
                # 为每个 character 生成一个 media_info + select 组合
                {"key": "char_1_preview", "type": "media_info", "label": "角色: {name}",
                 "value": {"url": "<reference_image>", "name": "{name}", "media_type": "image"},
                 "accept": ["image"], "preview": True},
                {"key": "char_1_action", "type": "select", "label": "{name} 处理",
                 "value": "approve",
                 "options": [
                     {"label": "✓ 通过", "value": "approve"},
                     {"label": "重新生成", "value": "regenerate"},
                     {"label": "修改后重生成", "value": "modify"}
                 ]},
                {"key": "char_1_feedback", "type": "text", "label": "{name} 修改建议",
                 "placeholder": "如：换成短发、表情更阳光"},
                # ... 其他角色同理
            ]
        },
        {
            "key": "scenes",
            "label": "场景图片",
            "description": "AI 生成的场景背景图",
            "fields": [
                # 同 characters 模式，每个 scene 一组 media_info + select + feedback
            ]
        },
        {
            "key": "voices",
            "label": "语音音色",
            "description": "AI 生成的语音样本",
            "fields": [
                {"key": "voice_1_preview", "type": "media_info", "label": "音色: {name}",
                 "value": {"url": "<reference_audio>", "name": "{name}", "media_type": "audio"},
                 "accept": ["audio"]},
                {"key": "voice_1_action", "type": "select", "label": "{name} 处理",
                 "value": "approve",
                 "options": [
                     {"label": "✓ 通过", "value": "approve"},
                     {"label": "重新生成", "value": "regenerate"}
                 ]}
            ]
        },
        {
            "key": "summary",
            "label": "总览",
            "description": "资产生成状态总览",
            "fields": [
                {"key": "status_info", "type": "info",
                 "content": "**生成状态**: {status}\n\n| 类别 | 总数 | 成功 | 失败 |\n|---|---|---|---|\n| 角色 | {n} | {ok} | {fail} |\n| 场景 | ... | ... | ... |\n| 语音 | ... | ... | ... |"},
                {"key": "proceed_action", "type": "select", "label": "下一步操作",
                 "value": "proceed",
                 "options": [
                     {"label": "确认并继续（分镜生成）", "value": "proceed"},
                     {"label": "修改后继续", "value": "modify_then_proceed"},
                     {"label": "全部重新生成", "value": "regenerate_all"}
                 ]}
            ]
        }
    ],
    context={}
)
```

### 表单响应处理

- `proceed_action = "proceed"` → 进入 sub_skill_03
- `proceed_action = "modify_then_proceed"` → 收集所有 `action=modify/regenerate` 的资产，调用 `run_assets.py --only` 重跑
- `proceed_action = "regenerate_all"` → 全量重跑

单个资产 `action=modify` 时，读取对应 `feedback` 字段，调用 `update_asset.py --feedback` 处理。

## 注意事项

- 并发 6 线程，每个子任务 10 分钟超时，失败自动重试 2 次
- 语音路由：中文 → MiniMax，非中文 → ElevenLabs
- `asset://` URI 表示已入库到火山人像库的资产
- `product_images` 不参与生图，由资产识别阶段处理
