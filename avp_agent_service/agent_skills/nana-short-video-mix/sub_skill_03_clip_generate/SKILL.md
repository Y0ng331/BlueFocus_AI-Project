# sub_skill_03_clip_generate — 剪辑方案生成

## 目标

根据用户确认的任务配置和已完成的剧情解析结果，提交剪辑方案生成任务，异步等待完成。

## 前置条件

- sub_skill_02 完成，剧情解析 SUCCESS
- 已知用户确认的 tasks 配置（来自 sub_skill_01）

## 步骤

### 1. 提交剪辑方案生成

如果只有 1 个 task，直接调用一次。如果有多个 task，逐个调用 API，每次传入对应 task 的参数：

```
blue_exec_api:
  api_code: nsdm_clip_generate_create
  params:
    project_id: <当前 project_id>
    material_ids: <task.material_ids>
    generate_count: <task.clip_count>
    min_duration: <task.duration_min>
    max_duration: <task.duration_max>
    master_analysis: {}
    paywall_episode: "<task.paid_episode>"
```

> `master_analysis` 传空对象 `{}`，API 内部会根据 material_ids 从 DB 自动获取剧情解析结果并拼接。

响应返回 `data.tasks[].base_task_id`。

### 2. 注册异步轮询

```
register_async_poll:
  query_api_code: nsdm_clip_generate_query
  query_params:
    base_task_ids: [<所有返回的 base_task_id>]
  completion_config:
    field: "data.processing_task_count"
    op: "eq"
    value: 0
  poll_interval: 30
  max_polls: 40
  context_message: "剪辑方案生成中，预计 3-10 分钟完成..."
```

### 3. 轮询完成后

检查 `data.data_info_list` 状态：

- 全部 `SUCCESS` → 从响应中获取 `output_json_url`，使用 preview 模式展示结果，然后进入下一步
- 存在 `FAIL` → 向用户报告失败，询问是否重试

### 4. 预览剪辑方案（preview 模式）

方案生成完成后，使用 `ask_user_interact` 的 `preview` 模式向用户展示剪辑方案中的关键片段：

```
ask_user_interact:
  interaction_type: "nsdm_clip_preview"
  title: "剪辑方案预览"
  mode: "preview"
  tabs:
    # 每个 scheme 一个 tab
    - key: "scheme_{scheme.id}"
      label: "方案{scheme.id}"
      description: "预估时长: {scheme.estimated_duration}"
      fields:
        # 完整方案数据（output_json_url）
        - key: "output_json"
          type: "media_info"
          label: "完整方案数据"
          value:
            url: "{output_json_url}"
            name: "方案{scheme.id} JSON"
            media_type: "json"
        # 展示 timeline 中的关键片段（AdCTA 和首尾片段）
        - key: "seg_{index}"
          type: "media_info"
          label: "{segmentType}: {plot_summary}"
          value:
            url: "{segment.Url}"
            name: "片段{index} ({startTime}-{endTime})"
            media_type: "video"
        # 方案规划摘要
        - key: "planning"
          type: "info"
          content: "{scheme.planning_process}"
  context: {}
```

> preview 模式不阻塞本轮，展示后可继续输出文字说明或进入下一步。


## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `nsdm_clip_generate_create` | 提交剪辑方案生成任务 |
| `nsdm_clip_generate_query` | 查询任务状态（轮询） |

## 输出格式

剪辑方案生成结果包含 `schemes[]`，每个 scheme 包含：
- `id` — 方案序号
- `planning_process` — LLM 规划过程描述
- `estimated_duration` — 预估时长
- `timeline[]` — 时间线片段列表（含 Vid, Url, startTime, endTime, segmentType, plot_summary）

`segmentType` 取值：
- `AdStory` — 正常剧情片段
- `AdCTA` — 付费卡点（含 `reason` 字段说明）

## 注意事项

- `paywall_episode` 参数为字符串类型（如 `"4"`）
- 如有多个 task，每个 task 独立提交，各自产生方案
- 剪辑方案结果会被高光生成步骤作为 `clip_plans` 输入
- 轮询超时（约 20 分钟）后应向用户通报

### 失败处理

如果剪辑方案生成返回 FAIL，常见原因及处理：

| 原因 | 判断依据 | 处理方式 |
|------|----------|----------|
| 成片时长 > 素材总时长 | task 的 duration_max 大于对应 material_ids 素材时长之和 | 建议用户缩短成片时长（设为素材总时长的 80% 以内） |
| 素材过短无法生成方案 | 单集素材 <30 秒 | 建议用户增加素材或降低 clip_count |
| 偶发性错误 | 无明显参数问题 | 直接重试一次 |

向用户报告失败时，**同时给出具体的修正建议**（如"素材总时长仅 58 秒，建议将成片时长改为 0.5-0.8 分钟"），而不是只说"失败了要不要重试"。
