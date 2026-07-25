# sub_skill_03_generate — 一键成片

通过 Vidu 一键成片 API 创建视频生成任务。系统自动完成分镜拆解和视频合成，支持编辑单个分镜后重新合成。

---

> **!! 关键行为约束 !!**
>
> **异步任务处理优先级**：调用 exec API 后，按以下顺序决定行为：
> 1. `callback_enabled=true` → **已注入回调，禁止轮询**。立即告知用户任务已提交并结束当前轮次。
> 2. 返回包含 `async_poll_hint` 或已知配对查询 API → 调用 `register_async_poll` 注册后台轮询，然后结束轮次。
> 3. 以上都不满足 → 告知用户稍后手动查询，**禁止默认开启轮询循环**。
>
> **禁止使用 `blue_api_wait` 循环轮询本 skill 的任何 API**，一律使用回调或 `register_async_poll`。

---

## API

| api_code | 类型 | 说明 | 异步策略 |
|---|---|---|---|
| `vdoai_oneclick_create` | exec | 创建一键成片任务 | 回调优先，无回调时 register_async_poll |
| `vdoai_oneclick_query` | query | 查询任务状态和结果 | — |
| `vdoai_oneclick_edit` | exec | 修改指定分镜提示词并重新生成 | register_async_poll |
| `vdoai_oneclick_compose` | exec | 将多个分镜合成为最终成片 | register_async_poll |

## 步骤

### 1. 准备提示词

将用户需求转为 prompt（<= 3000 字符）。

**规则**：
- 描述希望视频呈现的视觉效果
- 产品必须以正面主图角度出现
- 如有口播文案，按场景分段

### 2. 检查清单

对照 `knowledge/checklist.md` 逐项检查后再提交。

### 3. 向用户确认

展示图片列表、Prompt、参数，等待用户确认后提交。

### 4. 创建任务

```
blue_exec_api(api_code="vdoai_oneclick_create", body={
    "images": ["url1", "url2", ...],
    "prompt": "<提示词>",
    "duration": 15,
    "aspect_ratio": "16:9"
})
```

参数说明：
- `images`: 图片 URL 或 Base64 数组，1~7 张
- `prompt`: 文本提示词，可选，最多 3000 字符
- `duration`: 成片时长，10~180 秒
- `aspect_ratio`: 可选 `1:1` / `16:9` / `9:16` / `4:3` / `3:4`，默认 `16:9`

> 系统自动注入 `X-Callback-Url` 头（`callback_enabled=true`），Vidu 完成后自动回调。

### 5. 提交成功 → 根据返回决定行为

调用成功后，**按优先级检查**：

**情况 A：有回调（`callback_enabled=true`）→ 立即结束**：

```
视频生成任务已提交！

任务ID：<id>
预计等待时间：视频时长越长等待越久，通常 1~10 分钟

系统已配置自动回调，视频生成完成后会自动通知您结果，请稍候。
```

**到此为止，当前轮次结束。不要继续执行任何操作。**

**情况 B：无回调但有 `async_poll_hint` → 注册后台轮询**：

```python
register_async_poll(
    query_api_code="vdoai_oneclick_query",
    query_params={"id": "<任务ID>"},
    completion_config={
        "any_of": [
            {"field": "data.state", "op": "eq", "value": "success"},
            {"field": "data.state", "op": "eq", "value": "failed"}
        ]
    },
    exec_api_code="vdoai_oneclick_create",
    exec_api_response=<exec返回结果>,
    poll_interval=60,
    max_polls=20,
    context_message="一键成片创建任务，等待 success/failed"
)
```

然后告知用户：
```
视频生成任务已提交！

任务ID：<id>
系统已注册后台自动查询，完成后会自动通知您结果，请稍候。
```

**当前轮次结束。**

**情况 C：都不满足 → 告知用户手动查询**：

```
视频生成任务已提交！任务ID：<id>
请稍后告诉我"查询任务状态"，我会为您查询。
```

### 6. 回调/轮询通知到达 → agent 自动续接

系统回调或后台轮询完成后，会自动唤醒 agent 并注入通知数据。agent 在新的对话轮次中：

- `state=success` → 提取 `signed_url`，**必须将视频下载地址完整返回给用户**（链接 3 分钟有效，提醒用户尽快下载）
- `state=failed` → 提取 `err_msg`，告知原因并询问是否重试

### 7. 编辑分镜（可选）

用户对某个分镜不满意时，可以编辑后重新生成：

1. 先用 `vdoai_oneclick_query` 查看 `job_records`，找到要修改的分镜 `job_id`
2. 调用编辑接口：

```
blue_exec_api(api_code="vdoai_oneclick_edit", body={
    "id": "<任务ID>",
    "job_id": "<分镜ID>",
    "prompt": "<新的提示词>"
})
```

3. **编辑后立即注册后台轮询**（edit 不支持回调）：

```python
register_async_poll(
    query_api_code="vdoai_oneclick_query",
    query_params={"id": "<任务ID>"},
    completion_config={
        "any_of": [
            {"field": "data.state", "op": "eq", "value": "success"},
            {"field": "data.state", "op": "eq", "value": "failed"}
        ]
    },
    exec_api_code="vdoai_oneclick_edit",
    exec_api_response=<edit返回结果>,
    poll_interval=30,
    max_polls=40,
    context_message="编辑分镜 <job_id> 后等待重新生成完成，完成后需进行合成"
)
```

4. 告知用户分镜正在重新生成，系统会自动通知。**结束当前轮次。**

### 8. 重新合成（可选）

轮询/回调通知编辑完成后，需要重新合成最终成片：

1. 用 `vdoai_oneclick_query` 确认所有要合成的分镜都是 `success` 状态
2. 收集各分镜的 job_id：

```
blue_exec_api(api_code="vdoai_oneclick_compose", body={
    "id": "<任务ID>",
    "job_ids": ["job_id_1", "job_id_2", ...]
})
```

3. **合成后立即注册后台轮询**（compose 不支持回调）：

```python
register_async_poll(
    query_api_code="vdoai_oneclick_query",
    query_params={"id": "<任务ID>"},
    completion_config={
        "any_of": [
            {"field": "data.state", "op": "eq", "value": "success"},
            {"field": "data.state", "op": "eq", "value": "failed"}
        ]
    },
    exec_api_code="vdoai_oneclick_compose",
    exec_api_response=<compose返回结果>,
    poll_interval=30,
    max_polls=40,
    context_message="重新合成成片，等待最终视频生成完成"
)
```

4. 告知用户正在合成最终视频，系统会自动通知。**结束当前轮次。**
5. 通知到达后，查询任务获取最终 `signed_url` 返回给用户。

### 9. 回调/轮询兜底（仅异常情况）

仅当回调/轮询超过 5 分钟未通知、用户主动询问进度时，才使用查询接口：

```
blue_exec_api(api_code="vdoai_oneclick_query", body={"id": "<任务ID>"})
```

状态说明：
- `state=success` → **必须将 `signed_url` 完整返回给用户作为下载地址**（3 分钟有效，提醒尽快下载）
- `state=failed` → `err_msg` 为失败原因
- `state=processing` → 仍在处理中，告知用户继续等待
- `state=created` → 刚刚创建，尚未开始处理

## 错误处理

| 情况 | 处理 |
|---|---|
| `vdoai_oneclick_create` 调用失败 | 告知用户失败原因，询问是否调整参数后重试 |
| API 429 限流 | 等待 30s 后重试，最多 3 次 |
| 回调/轮询返回 failed | 读取 err_msg 告知原因，询问是否重试 |
| 回调/轮询超过 5 分钟未通知 | 用户询问时用 `vdoai_oneclick_query` 主动查询 |

## 批量模式

批量任务逐行串行处理，每行执行完整的 sub_skill_01 → 02 → 03 流程。
每个任务提交后同样使用回调或 register_async_poll，等待通知后再提交下一个。
