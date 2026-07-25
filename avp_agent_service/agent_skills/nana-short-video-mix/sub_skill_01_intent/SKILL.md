# sub_skill_01_intent — 意图识别与表单确认

## 目标

接收用户自然语言需求和素材列表，调用意图识别 API 解析为结构化任务配置，通过 `ask_user_interact` 推送 Review Mode 表单让用户确认或修改参数。

## 前置条件

- 用户提供了自然语言需求描述
- 用户通过对话框 **@mention** 选择了素材（`material_ids` 通过 `<bizContext>` 传入）

## 步骤

### 0. 检查素材是否就绪

从当前消息的 `<bizContext>` 中检查是否包含 `material_ids`：

- **有 `material_ids`** → 直接进入步骤 1
- **无 `material_ids`** → 引导用户上传素材后再继续：

> 请先在对话框中通过 **@ 功能**选择您要混剪的短剧素材，然后再告诉我您的混剪需求。
>
> 操作方式：在输入框中输入 `@`，从弹出的素材列表中选择对应的短剧集数。

收到用户带素材的消息后，从 `<bizContext>` 中提取 `material_ids` 继续。

### 1. 调用意图识别 API

```
blue_exec_api:
  api_code: nsdm_parse_intent
  params:
    project_id: <当前 project_id>
    user_message: <用户自然语言输入>
    workflow_type: "clip_story"
    material_ids: <bizContext 中的 material_ids>
    existing_form: {}
```

> 首次调用 `existing_form` 传空对象 `{}`。修改需求时传入上次返回的完整 tasks JSON。

**调用示例：**

```json
{
  "user_message": "帮我把前4集剪成每条10分钟左右的混剪视频，每批剪3条，付费卡点设在每批最后一集",
  "workflow_type": "clip_story",
  "material_ids": [107685, 62515, 62514, 62513],
  "existing_form": {}
}
```

**API 内部逻辑：**

1. 根据 `material_ids` 查询素材详情（名称、时长、集数、CDN URL）
2. 构建 `episode_list`（按集数排序）
3. 调用 LLM 将 `user_message` + `episode_list` 解析为结构化 `tasks[]`
4. 校验兜底（clip_count 限 1-20、duration 合理性、material_ids 过滤无效值）

**响应结构：**

```json
{
  "code": 0,
  "status": "success",
  "data": {
    "session_name_suggestion": "前4集混剪",
    "workflow_type": "clip_story",
    "material_source_type": "episode",
    "episode_list": [
      {
        "material_id": 62513,
        "vid": "v0d0a7g10000...",
        "episode_index": 1,
        "duration_min": 23.5,
        "material_name": "第1集-霸总回归",
        "cdn_url": "https://cdn.example.com/xxx.mp4"
      }
    ],
    "tasks": [
      {
        "task_index": 1,
        "task_name_suggestion": "第1-4集混剪",
        "episode_range": {"start": 1, "end": 4},
        "material_ids": [62513, 62514, 62515, 107685],
        "clip_count": 3,
        "duration_min": 8,
        "duration_max": 12,
        "paid_episode": 4,
        "intro_type": "ai_recommend",
        "ending_type": null,
        "logo_cta_config": null,
        "subtitle_config": null,
        "highlight_transition": "none"
      }
    ]
  }
}
```

### 2. 预览素材信息（preview 模式）

意图识别返回 `episode_list` 后，**先**使用 `ask_user_interact` 的 `preview` 模式向用户展示识别到的素材信息：

```
ask_user_interact:
  interaction_type: "nsdm_material_preview"
  title: "已识别素材列表"
  mode: "preview"
  tabs:
    - key: "materials"
      label: "素材预览"
      fields:
        # 为每个素材生成一个 media_info 字段
        - key: "ep_{episode_index}"
          type: "media_info"
          label: "{material_name}"
          value:
            url: "{cdn_url}"
            name: "{material_name}"
            media_type: "video"
          description: "时长: {duration_min} 分钟"
  context: {}
```

> `preview` 模式不阻塞，调用后可继续推送表单。

### 3. 推送确认表单（form 模式）

使用 `ask_user_interact` 将 API 返回的 `tasks[]` 渲染为可编辑表单。每个 task 对应一个 tab：

```
ask_user_interact:
  interaction_type: "nsdm_clip_review"
  title: "{data.session_name_suggestion} - 混剪配置确认"
  tabs:                          # 每个 task 一个 tab
    - key: "task_{task.task_index}"
      label: "{task.task_name_suggestion}"
      description: "集数范围: {task.episode_range.start}-{task.episode_range.end}"
      fields:
        - key: "clip_count", type: "number", label: "成片数量",
          value: task.clip_count, min: 1, max: 20, required: true
        - key: "duration", type: "range", label: "每条成片时长(分钟)",
          value: {min: task.duration_min, max: task.duration_max},
          min_limit: 0.5, max_limit: 30
        - key: "paid_episode", type: "number", label: "付费卡点集数",
          value: task.paid_episode, min: 1
        - key: "intro_type", type: "select", label: "开头类型",
          value: task.intro_type,
          options: [{label: "AI 推荐高光片段", value: "ai_recommend"},
                    {label: "AI 生成开场白", value: "ai_generate"}]
        - key: "highlight_transition", type: "select", label: "高光转场效果",
          value: task.highlight_transition,
          options: [{label: "无转场", value: "none"},
                    {label: "闪白溶解", value: "dissolve_flash_white"},
                    {label: "闪黑溶解", value: "dissolve_flash_black"}]
        - key: "episode_info", type: "info",
          content: 该 task 对应的素材列表（名称+时长），从 data.episode_list 中筛选 material_id 在 task.material_ids 内的条目
  context: {}
```

### 4. 处理用户响应

用户确认后收到 `interaction_response`：

- `action: "confirm"` → 合并用户修改到 tasks 配置，进入下一步（剧情解析）
- `action: "cancel"` → 终止流程

**如果用户在对话中提出修改**（如"成片数量改成5条"），则：
1. 将当前 tasks JSON 作为 `existing_form` 传入
2. 将用户新消息作为 `user_message`
3. 重新调用 `nsdm_parse_intent`
4. 用新返回结果再次推送确认表单

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `nsdm_parse_intent` | 意图识别（首次 + 修改刷新） |

## 注意事项

- 每个 turn 只能调用一次 `ask_user_interact`
- 意图识别是同步接口，通常 <60s 返回
- 表单中 `episode_info` 使用 `info` 类型字段展示只读素材信息
- 用户可能多轮修改需求，每次都需要通过 `existing_form` 传入上次配置以保持上下文
- `episode_list` 由 API 内部查 DB 构建，包含素材时长和 CDN 地址，AI 无需单独查询

### 时长合理性校验（重要）

收到 parse_intent 返回后，**必须校验** task 配置的成片时长是否超出素材实际可用时长：

- 计算该 task 对应素材的总时长：从 `episode_list` 中筛选 `material_id` 在 `task.material_ids` 内的素材，累加 `duration_min`
- 如果 `task.duration_max` > 素材总时长，说明配置不合理
- 此时应**自动修正**：将 `duration_max` 调整为素材总时长的 80%（向下取整，保留剪辑余量），`duration_min` 相应下调
- 在推送确认表单时，附加提示告知用户时长已根据素材实际时长调整

**示例：** 素材仅 58 秒（~1 分钟），配置要求成片 8-12 分钟 → 自动修正为 0.5-0.8 分钟，并在表单中提示"已根据素材时长自动调整"
