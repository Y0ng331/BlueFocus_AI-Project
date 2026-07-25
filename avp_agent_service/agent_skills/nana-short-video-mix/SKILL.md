---
name: nana-short-video-mix
description: 短剧混剪全流程 — 从用户需求到剪辑方案成片（意图识别→剧情解析→剪辑方案→高光生成→AI修改）
author: 娜娜
---

# 短剧混剪全流程

将用户的短剧混剪需求转化为完整的剪辑方案。支持端到端自动执行，也支持分步骤独立操作。

> **!! 关键行为约束 !!**
>
> 1. 所有 API 均为平台内部接口，通过 `blue_exec_api` 调用
> 2. 异步任务（剧情解析、剪辑方案、高光生成、AI修改）使用 `register_async_poll` 注册轮询
> 3. 用户确认环节使用 `ask_user_interact` 推送交互表单（`mode: "form"`）
> 4. **多模态结果展示优先使用 `ask_user_interact` 的 `preview` 模式**（含视频/图片 URL 的 API 返回），通过 `media_info` 字段让前端渲染富媒体预览，而非纯文字描述

## 依赖链

```
sub_skill_01_intent  — 意图识别 + 表单确认（用户 Review）
  └→ sub_skill_02_drama_analysis  — 火山云剧情解析（异步）
       └→ sub_skill_03_clip_generate — 剪辑方案生成（异步）
            └→ sub_skill_04_highlight — 高光方案生成（异步）
                 └→ sub_skill_05_ai_edit — AI 二次修改（异步，可选循环）
```

## API 总览

| api_code | 类型 | 说明 | 异步策略 |
|---|---|---|---|
| `nsdm_parse_intent` | exec | 意图识别 & 返回结构化配置 + 素材详情 | 同步 |
| `nsdm_drama_analysis_create` | exec | 火山云剧情解析 - 提交任务 | 异步，poll_query_api: nsdm_drama_analysis_query |
| `nsdm_drama_analysis_query` | query | 火山云剧情解析 - 查询状态 | — |
| `nsdm_clip_generate_create` | exec | 剪辑方案生成 - 提交任务 | 异步，poll_query_api: nsdm_clip_generate_query |
| `nsdm_clip_generate_query` | query | 剪辑方案生成 - 查询状态 | — |
| `nsdm_highlight_create` | exec | 高光方案生成 - 提交任务 | 异步，poll_query_api: nsdm_highlight_query |
| `nsdm_highlight_query` | query | 高光方案生成 - 查询状态 | — |
| `nsdm_ai_edit_create` | exec | AI 二次修改 - 提交任务 | 异步，poll_query_api: nsdm_ai_edit_query |
| `nsdm_ai_edit_query` | query | AI 二次修改 - 查询状态 | — |

## 子技能索引

| 子技能 | 职责 | 耗时预估 |
|---|---|---|
| sub_skill_01_intent | 接收用户需求 → 调用意图识别 → 推送表单确认 | ~10s |
| sub_skill_02_drama_analysis | 提交剧情解析任务 → 异步轮询等待完成 | 动态：最长素材时长(min)×11，详见子技能说明 |
| sub_skill_03_clip_generate | 提交剪辑方案生成任务 → 异步轮询等待完成 | ~3-10 min |
| sub_skill_04_highlight | 提交高光方案生成任务 → 异步轮询等待完成 | ~1-3 min |
| sub_skill_05_ai_edit | 接收用户修改需求 → 提交 AI 修改任务 → 轮询等待 | ~30s-2 min |

## 意图判别

| 输入类型 | 模式 |
|---|---|
| 描述混剪需求 + @ 素材 | 从 sub_skill_01 开始完整流程 |
| 描述混剪需求但未 @ 素材 | 引导用户通过 @ 功能选择素材后再开始 |
| 要求修改已生成的剪辑方案 | 使用 sub_skill_05_ai_edit |
| 查询任务状态 | 调用对应的 query API |
| 要求一键出片 | 端到端串行执行全部步骤 |

## 端到端流程

```
1. 用户描述需求 + 通过对话框 @ 功能选择素材
   （若未 @ 素材，AI 引导用户先选择素材再继续）
2. → 从 <bizContext> 提取 material_ids
3. → 调用 nsdm_parse_intent 意图识别，返回 episode_list + tasks[]
4. → ask_user_interact 推送表单让用户确认/修改参数
5. → 用户确认后，调用 nsdm_drama_analysis_create 提交剧情解析
6. → register_async_poll 等待剧情解析完成
7. → 调用 nsdm_clip_generate_create 提交剪辑方案（内部自动拿剧情解析结果）
8. → register_async_poll 等待剪辑方案完成
9. → 调用 nsdm_highlight_create 提交高光方案生成
10. → register_async_poll 等待高光方案完成
11. → 向用户展示最终方案，询问是否需要修改
12. → 如需修改，调用 nsdm_ai_edit_create 循环修改
```

总耗时：约 5-20 分钟（视素材数量和集数）。

## 用户表单交互协议（ask_user_interact）

本技能使用 `ask_user_interact` MCP 工具与用户进行结构化表单交互（如 sub_skill_01 的配置确认）。

### 调用方式

```python
ask_user_interact(
    interaction_type="nsdm_clip_review",   # 交互类型标识
    title="表单标题",
    tabs=[...],                             # Tab 页签列表（最多 5 个）
    context={}                              # project_id 等由系统自动注入
)
```

调用后 **立即返回** `{"status": "success"}`，本轮 turn 结束。用户在前端填写表单后，数据作为下一条 chat 消息送回。

### Tab 结构

```
{
  "key": "task_1",            // tab 唯一标识
  "label": "任务一",          // tab 标签文字
  "description": "说明文字",  // 可选
  "fields": [...]             // 表单字段（1-12 个）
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
  "interaction_type": "nsdm_clip_review",
  "action": "confirm",
  "data": {
    "task_1": {
      "clip_count": 3,
      "duration": {"min": 3, "max": 8},
      "paid_episode": 4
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
