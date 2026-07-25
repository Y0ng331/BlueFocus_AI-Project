---
name: short-video-ad
description: 短视频广告全流程 — 从用户需求到 AI 视频成片（蓝图→资产→分镜→视频→拼接上传）
author: 李奇林
---

# 短视频广告全流程

将用户的短视频广告需求转化为完整的 AI 视频成片。支持端到端自动执行，也支持分步骤独立操作。

> **!! 关键行为约束 !!**
>
> 1. tools/ 目录下的脚本为系统预置，**禁止修改**
> 2. 所有内置脚本必须通过 `run_python_script` 执行
> 3. 脚本中 `call_tool()` 是沙箱运行时自动注入的内置函数，不需要 import

## 依赖链

```
sub_skill_01_blueprint  — 需求收集 + 创作蓝图生成
  └→ sub_skill_02_assets  — 全类别资产生成（图片/语音/识别/人脸入库）
       └→ sub_skill_03_storyboard — 分镜脚本生成与迭代
            └→ sub_skill_04_video — 按 scene 生成视频片段
                 └→ sub_skill_05_concat — 拼接成片 + TOS 上传
```

## API 总览

| api_code | 类型 | 说明 | 异步策略 |
|---|---|---|---|
| `svad_llm_chat` | exec | OpenAI 兼容 LLM 对话（蓝图/资产/分镜/视频 prompt 生成） | 同步 |
| `svad_llm_vision` | exec | 视觉 LLM 图片理解（资产识别阶段） | 同步 |
| `svad_image_create` | exec | BlueAI 图片生成（提交任务） | 异步，poll_query_api: svad_image_query |
| `svad_image_query` | query | BlueAI 图片生成（轮询结果） | — |
| `svad_tts_minimax` | exec | MiniMax 中文语音设计（voice_design） | 同步（返回音频 hex） |
| `svad_tts_elevenlabs` | exec | ElevenLabs 多语种语音设计（create-previews） | 同步（返回音频 base64） |
| `svad_video_create` | exec | 即梦 Seedance 视频生成（提交任务） | 异步，poll_query_api: svad_video_query |
| `svad_video_query` | query | 即梦视频生成（轮询结果） | — |
| `svad_face_group_create` | exec | 火山人像资产库（创建资产组） | 同步 |
| `svad_face_asset_upload` | exec | 火山人像资产库（上传图片） | 异步，poll_query_api: svad_face_asset_query |
| `svad_face_asset_query` | query | 火山人像资产库（查询状态） | — |
| `svad_tos_upload` | exec | TOS 文件上传（SDK 封装） | 同步 |

## 子技能索引

| 子技能 | 职责 | 耗时预估 |
|---|---|---|
| sub_skill_01_blueprint | 对话收集需求 → 调用 LLM 生成创作蓝图 JSON | ~1 min |
| sub_skill_02_assets | 图片/语音/道具/产品主图生成 + 资产识别 + 人脸入库 | ~5-8 min |
| sub_skill_03_storyboard | 根据蓝图生成分镜脚本，支持迭代修改 | ~1 min |
| sub_skill_04_video | 为每个 scene 并发生成 AI 视频片段 | ~7-15 min |
| sub_skill_05_concat | FFmpeg 拼接 + TOS 上传 + 蓝图回写 | ~1-2 min |

## 端到端执行

使用 `tools/run_pipeline.py` 可一键串行执行全部 5 个步骤：

```
run_python_script: tools/run_pipeline.py
stdin: <input_json>
```

支持断点续跑：`--skip-to assets|storyboard|video|concat`

### 用户确认节点

端到端流程中包含以下表单确认环节（非一键模式下每步暂停等待用户）：

| 节点 | interaction_type | 确认内容 |
|------|-----------------|----------|
| 需求收集 | `svad_blueprint_input` | 产品信息 + 创作方向 + 素材 |
| 资产生成后 | `svad_asset_review` | 角色/场景/语音预览确认 |
| 分镜生成后 | `svad_storyboard_review` | 逐场景镜头 Review |
| 视频生成后 | `svad_video_review` | 逐段视频预览确认 |

> **一键出片模式**：用户明确说"全自动"/"一键出片"时跳过中间确认，仅保留 sub_skill_01 的需求收集表单。

总耗时：约 15-40 分钟（视 scene 数量和重试次数）。

## 意图判别

| 输入类型 | 模式 |
|---|---|
| 描述产品/视频需求 | 从 sub_skill_01 开始完整流程 |
| 提供蓝图 JSON 路径 | 从 sub_skill_02 或 03 续接 |
| 要求修改某个资产/镜头 | 使用对应 sub_skill 的修改功能 |
| 要求一键出片/全自动 | 端到端 pipeline |

## 用户表单交互协议（ask_user_interact）

本技能使用 `ask_user_interact` MCP 工具与用户进行结构化表单交互。关键确认节点：sub_skill_01（需求收集）、sub_skill_02（资产确认）、sub_skill_03（分镜确认）、sub_skill_04（视频预览确认）。

### 调用方式

```python
ask_user_interact(
    interaction_type="svad_xxx",       # 交互类型标识
    title="表单标题",
    tabs=[...],                         # Tab 页签列表（最多 5 个）
    context={}                          # project_id 等由系统自动注入
)
```

调用后 **立即返回** `{"status": "success"}`，本轮 turn 结束。用户在前端填写表单后，数据作为下一条 chat 消息送回。

### Tab 结构

```
{
  "key": "tab_key",           // tab 唯一标识
  "label": "标签文字",         // tab 标签文字
  "description": "说明文字",   // 可选
  "fields": [...]              // 表单字段（1-12 个）
}
```

### Field 类型

| type | 说明 | 必须属性 | 可选属性 |
|------|------|----------|----------|
| `text` | 单行文本 | — | `placeholder` |
| `textarea` | 多行文本 | — | `placeholder`, `rows` |
| `number` | 数字输入 | — | `min`, `max`, `step` |
| `range` | 范围 `{min, max}` | — | `min_limit`, `max_limit` |
| `select` | 单选下拉 | `options` | — |
| `multi_select` | 多选 | `options` | — |
| `checkbox` | 布尔开关 | — | — |
| `info` | 纯展示（markdown） | `content` | — |
| `media_info` | 多媒体资源 URL | — | `accept` (如 `["image","video"]`), `preview` |

**Field 通用属性**：`key`(必须), `type`(必须), `label`(必须，info 可省), `value`(默认值), `required`, `description`

**options 格式**：`[{"label": "显示文字", "value": "值"}, ...]`

**media_info value 格式**：`{"url": "公网地址", "name": "显示名", "media_type": "image|video|audio"}`

### 用户响应格式

用户确认后收到的消息为 JSON 字符串：

```json
{
  "interaction_response": true,
  "interaction_type": "svad_xxx",
  "action": "confirm",
  "data": {
    "tab_key": {
      "field_key": "value"
    }
  }
}
```

- `action: "confirm"` → 数据按 `tab.key → field.key` 分层
- `action: "cancel"` → 用户取消，无 `data` 字段

### 约束

- 每个 turn **只能调用一次** `ask_user_interact`
- 调用后本轮结束，不要在同一 turn 继续调其他工具
- `context` 中 `project_id`、`user_uid` 等由系统自动注入，无需手动传
