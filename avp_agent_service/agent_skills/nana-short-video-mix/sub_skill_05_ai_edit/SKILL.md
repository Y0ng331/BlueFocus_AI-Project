# sub_skill_05_ai_edit — AI 二次修改

## 目标

接收用户对已生成方案的自然语言修改需求，由 LLM 精准修改指定字段，输出新版本 clip_plan。支持多轮迭代修改。

## 前置条件

- sub_skill_04 完成，获得 `preview_timelines`
- 用户提出了修改需求

## 步骤

### 1. 提交 AI 修改任务

```
blue_exec_api:
  api_code: nsdm_ai_edit_create
  params:
    project_id: <当前 project_id>
    clip_plan: <要修改的 clip_plan（preview_timelines 中的某一条）>
    edit_prompt: <用户自然语言修改需求>
    source_version: <当前版本号，首次为 "V1"，迭代递增>
    master_analysis: null
```

响应返回 `data.tasks[].base_task_id`。

### 2. 注册异步轮询

```
register_async_poll:
  query_api_code: nsdm_ai_edit_query
  query_params:
    base_task_ids: [<返回的 base_task_id>]
  completion_config:
    any_of:
      - field: "data.0.status"
        op: "eq"
        value: "SUCCESS"
      - field: "data.0.status"
        op: "eq"
        value: "FAIL"
  poll_interval: 10
  max_polls: 20
  context_message: "AI 正在修改方案..."
```

### 3. 轮询完成后

检查 `data.0.status`：

- `SUCCESS` → 从 `result` 获取 `updated_clip_plan` 和 `new_version`
- `FAIL` → 向用户报告失败

**成功时：**
1. 使用 `ask_user_interact` 的 `preview` 模式展示修改后的方案片段
2. 文字说明修改差异
3. 询问是否满意或继续修改

```
ask_user_interact:
  interaction_type: "nsdm_edit_preview"
  title: "AI 修改结果预览 ({new_version})"
  mode: "preview"
  tabs:
    - key: "edited_plan"
      label: "修改后方案"
      fields:
        # 展示修改涉及的关键片段
        - key: "seg_{index}"
          type: "media_info"
          label: "{segmentType}: {plot_summary}"
          value:
            url: "{segment.Url}"
            name: "片段{index} ({startTime}-{endTime})"
            media_type: "video"
        # 修改说明
        - key: "diff_info"
          type: "info"
          content: "版本: {new_version}\n修改内容: {edit_prompt 的摘要}"
  context: {}
```

### 4. 迭代修改

如用户继续提出修改，以 `updated_clip_plan` 作为新的 `clip_plan`，`new_version` 作为新的 `source_version`，重复步骤 1-3。

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `nsdm_ai_edit_create` | 提交 AI 修改任务 |
| `nsdm_ai_edit_query` | 查询任务状态（轮询） |

## 修改能力范围

LLM 仅修改 `edit_prompt` 明确提及的字段，其余保持不变：

- 转场效果：`highlight_transition`
- 付费卡点：`paywall_episode`
- 时间线调整：增删片段、调整顺序、修改时长
- 片段替换：用其他集数/场景的片段替换

## 注意事项

- 版本号自动递增：V1 → V2 → V3...
- `edit_prompt` 使用自然语言，示例："把高光转场改成闪白效果，付费卡点改为第2集"
- 每次修改只改用户提到的部分，不影响其他字段
- `master_analysis` 可选传入，供 LLM 参考剧情上下文做更好的修改决策
