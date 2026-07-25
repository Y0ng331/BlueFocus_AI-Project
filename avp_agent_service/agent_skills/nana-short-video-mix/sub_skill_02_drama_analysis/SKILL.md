# sub_skill_02_drama_analysis — 火山云剧情解析

## 目标

根据用户确认的素材列表，提交火山云剧情分析任务，异步等待完成。剧情解析结果会被后续剪辑方案生成步骤自动使用。

## 前置条件

- sub_skill_01 完成，用户已确认配置
- 已知 `material_ids` 和 `episode_list`（来自 sub_skill_01 的 parse_intent 返回）

## 步骤

### 1. 提交剧情解析任务

```
blue_exec_api:
  api_code: nsdm_drama_analysis_create
  params:
    project_id: <当前 project_id>
    material_ids: <用户确认的 material_ids>
    enable_flash_detection: true
```

响应返回 `data.tasks[]`，每个包含 `base_task_id` 和 `sub_task_id`。

> 当素材数超过 10 个时，API 自动分批创建多个任务，`tasks` 数组会包含多条记录。

### 2. 动态计算轮询参数并注册

剧情解析是多视频**并行**处理，耗时取决于最长的那条素材。解析速度比约 **1:11**（1秒视频需要约11秒解析时间）。

**计算规则：**

从 episode_list 中找到时长最长的素材（`duration_min` 最大值），按 1:11 比例估算解析耗时：

- `预估分钟 = 最长素材时长(分钟) × 11`
- `delay_minutes = 预估分钟 × 0.8 向下取整`（延迟启动，在预计完成时间的 80% 处开始轮询）
- `delay_minutes` 下限 2 分钟，上限 60 分钟
- `poll_interval = 180`（3 分钟一次）
- `max_polls = 5~20`（覆盖剩余不确定时间 + 余量）

> **!! 必须展示计算结果 !!** 注册轮询前，在对话中明确告知用户动态计算的预估时间，例如：
> "最长素材约 X 分钟，预计解析耗时约 **Y 分钟**（1:11 比率，并行处理），将在 Z 分钟后开始轮询。"
> 禁止使用静态文案（如"约 2-5 分钟"），必须展示实际计算值。

**示例：** 素材最长 1 分钟 → 预估 11 分钟 → delay_minutes = 8 → 延迟 8 分钟后开始轮询，每 3 分钟查一次，max_polls = 5

```
register_async_poll:
  query_api_code: nsdm_drama_analysis_query
  query_params:
    base_task_ids: [<所有返回的 base_task_id>]
  completion_config:
    field: "data.processing_task_count"
    op: "eq"
    value: 0
  poll_interval: 180
  delay_minutes: <动态计算值>
  max_polls: <动态计算值>
  context_message: "剧情解析任务进行中，预计 {预估分钟} 分钟完成..."
```

### 3. 轮询完成后

检查返回结果中 `data.data_info_list` 每条记录的 `status`：

- 全部 `SUCCESS` → 向用户通报完成，自动进入下一步（剪辑方案生成）
- 存在 `FAIL` → 向用户报告失败的任务，询问是否重试

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|
| `nsdm_drama_analysis_create` | 提交剧情解析任务 |
| `nsdm_drama_analysis_query` | 查询任务状态（轮询） |

## 注意事项

- 剧情解析结果存储在平台 DB 中，后续剪辑方案生成时根据 material_ids 自动获取
- AI 不需要手动传递 `master_analysis`，剪辑方案生成 API 内部会自动拼接
- 每 10 个素材一批，超过 10 个会自动拆分为多个子任务
- 单次 API 调用内多视频并行解析，总耗时取决于最长素材而非素材总时长
- 轮询超时后应向用户通报并建议手动查询
