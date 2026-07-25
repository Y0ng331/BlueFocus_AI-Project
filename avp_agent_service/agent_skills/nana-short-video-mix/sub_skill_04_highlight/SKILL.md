# sub_skill_04_highlight — 高光方案生成

## 目标

接收剪辑方案（clip_plans）和剧情解析内容，由 LLM 为每条方案选出 Top1 高光片段并插入片头，生成带高光的 preview_timelines。

## 前置条件

- sub_skill_03 完成，已获得剪辑方案生成任务的 `base_task_id`
- 剧情解析结果可用（存储在平台 DB，API 内部自动获取）

## 步骤

### 1. 提交高光方案生成任务

```
blue_exec_api:
  api_code: nsdm_highlight_create
  params:
    project_id: <当前 project_id>
    clip_base_task_id: <上一步（剪辑方案生成）返回的 base_task_id>
```

> 服务端根据 `clip_base_task_id` 自动从数据库取出对应的 schemes、master_analysis 和 cdn_urls，无需手动传递这些数据。

**请求示例：**

```json
{
  "project_id": "a2c125128cd74397aa52b45f85f62554",
  "clip_base_task_id": 364911
}
```

响应返回 `data.tasks[].base_task_id` 和 `data.exclude_count`（已排除的去重高光数量）。

### 2. 注册异步轮询

```
register_async_poll:
  query_api_code: nsdm_highlight_query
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
  poll_interval: 15
  max_polls: 20
  context_message: "高光方案生成中，预计 1-3 分钟完成..."
```

### 3. 轮询完成后

检查 `data.0.status`：

- `SUCCESS` → 从 `result` 获取 `preview_timelines` 和 `highlight_records`
- `FAIL` → 向用户报告失败，询问是否重试

### 4. 预览高光结果（preview 模式）

使用 `ask_user_interact` 的 `preview` 模式向用户展示高光片段：

```
ask_user_interact:
  interaction_type: "nsdm_highlight_preview"
  title: "高光方案预览"
  mode: "preview"
  tabs:
    # 每条高光记录一个 tab（或单 tab 多字段）
    - key: "highlights"
      label: "高光片段"
      fields:
        # 完整方案数据（output_json_url）
        - key: "output_json"
          type: "media_info"
          label: "完整高光数据"
          value:
            url: "{output_json_url}"
            name: "高光方案 JSON"
            media_type: "json"
        # 为每个 highlight_record 生成 media_info
        - key: "hl_{index}"
          type: "media_info"
          label: "{highlight_type}"
          value:
            url: "{highlight.Url}"
            name: "{highlight_type} ({duration_sec}秒, 评分{score})"
            media_type: "video"
          description: "选取理由: {reason}"
        # 摘要信息
        - key: "summary"
          type: "info"
          content: "共 {count} 个高光片段，已去重排除 {exclude_count} 个已用片段"
  context: {}
```

> preview 模式不阻塞，展示后继续文字说明并询问用户是否满意。

### 5. 询问用户意见

展示每条方案的摘要：
- 方案编号 + 预估时长
- 高光片段信息（类型、时长、评分、选取理由）
- 询问用户是否满意，或需要 AI 修改

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `nsdm_highlight_create` | 提交高光方案生成任务 |
| `nsdm_highlight_query` | 查询任务状态（轮询） |

## 输出格式

`result.preview_timelines[]` — 每条为完整的 clip_plan，含：
- `scheme_id` — 方案标识
- `paywall_episode` — 付费卡点集数
- `highlight_transition` — 高光转场效果
- `timeline[]` — 时间线（高光片段 + 原有片段）

`result.highlight_records[]` — 每条高光记录：
- `highlight_type` — 高光类型（如"霸总护短反击"）
- `Vid`, `Url`, `startTime`, `endTime` — 高光片段定位
- `duration_sec`, `score` — 时长和评分
- `reason` — 选取理由
- `first_dialogue`, `last_dialogue` — 首尾台词

## 注意事项

- 高光方案会自动去重（已使用的高光片段不会重复选取）
- `exclude_count` 表示本次去重池大小
- 如果用户对高光不满意，可通过 sub_skill_05_ai_edit 修改
