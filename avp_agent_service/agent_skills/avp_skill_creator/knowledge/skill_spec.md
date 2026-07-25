# 心影平台 Skill 规范参考

本文档是创建 skill 时的规范参考。所有生成的 skill 必须遵循以下约定。

## 目录结构

```
{skill_name}/
├── SKILL.md                    # 主引导文档（必须）
├── api.json                    # API 白名单（必须）
├── sub_skill_01_xxx/           # 子技能 1
│   └── SKILL.md
├── sub_skill_02_xxx/           # 子技能 2
│   └── SKILL.md
├── knowledge/                  # 参考资料（可选）
│   └── *.md
└── tools/                      # 预置脚本（可选）
    └── *.py
```

## 命名规范

- skill 名称：小写字母 + 连字符，如 `mix-project`、`nana-short-video-mix`
- sub_skill 目录：`sub_skill_` 前缀 + 数字编号 + 语义后缀，如 `sub_skill_01_intent`
- 按数字编号顺序即为执行顺序

## api.json 格式

JSON 数组，仅包含 api_code 字符串：

```json
["api_code_1", "api_code_2", "api_code_3"]
```

- 不含其他元数据
- 这个文件是服务端白名单，不会被 Claude 直接看到
- 只能引用已在 `cc_agent_api_registry` 数据库中注册的 api_code

## 主 SKILL.md 格式

```markdown
---
name: {skill_name}
description: 一句话描述
author: 作者名
---

# 标题

简短说明这个 skill 做什么。

> **!! 关键行为约束 !!**
>
> 1. 所有 API 均为平台内部接口，通过 `blue_exec_api` 调用
> 2. 异步任务使用 `register_async_poll` 注册轮询
> 3. 用户确认环节使用 `ask_user_interact` 推送交互表单

## 依赖链

(用 ASCII 树形图表示 sub_skill 之间的依赖)

## API 总览

| api_code | 类型 | 说明 | 异步策略 |
|---|---|---|---|

## 子技能索引

| 子技能 | 职责 | 耗时预估 |
|---|---|---|

## 端到端流程

(编号步骤列表，描述完整的用户交互流程)

## 用户表单交互协议（如涉及 ask_user_interact）

(描述表单格式和响应处理)
```

### YAML Frontmatter 规则

- 只需 `name`、`description`、`author` 字段
- `description` 用于 `list_skills` 返回的技能列表展示
- 只有主 SKILL.md 需要 frontmatter，sub_skill 的 SKILL.md 不需要

---

## Sub-skill SKILL.md 格式

```markdown
# sub_skill_xx_xxx — 描述

## 目标

（一句话说明这个 sub_skill 做什么）

## 前置条件

- 说明需要哪些数据（从上一步返回 / 从用户输入获取等）

## 步骤

### 1. 步骤名

（说明 + API 调用模板）

### 2. 步骤名

...

## 涉及的平台 API

| api_code | 调用场景 |
|---|---|

## 注意事项

- 约束条件
- 错误处理
```

---

## !! 编写规则（强制） !!

### 禁止事项

1. **禁止 Python 伪代码** — 不要用 Python f-string、list comprehension、函数调用语法写示例。Claude 会误以为需要执行 Python 代码。

2. **禁止 "遍历" / "循环" 等编程术语** — 改用自然语言描述，如"如果有多个 task，逐个调用 API"。

3. **禁止模糊动词** — "记住"、"保存到内存"、"缓存" 等。改用明确的数据流向描述。

4. **禁止要求安装外部 CLI 工具** — 不支持 `apt install`、`brew install`、`npm install -g` 等安装特定软件的指令。平台不支持 CLI 模式。可以使用 Linux/macOS 内置的 bash 能力（curl、wget、jq、awk、sed、grep 等）。

### Skill 的输入来源

用户提交的 skill 素材通常包含：
- Python 脚本（数据处理、API 调用逻辑）
- 公网 HTTP endpoint（第三方服务接口）
- 流程描述文档
- 平台已注册的 api_code

Skill Creator 的工作是将这些素材**组装为平台规范格式**，使 Claude Agent 能按 SKILL.md 执行。

### API 调用模板写法（正确格式）

使用 YAML 风格的声明式描述：

```
blue_exec_api:
  api_code: nsdm_drama_analysis_create
  params:
    project_id: <当前 project_id>
    material_ids: <用户确认的 material_ids>
    enable_flash_detection: true
```

**错误写法**（禁止）：
```python
blue_exec_api(api_code="nsdm_drama_analysis_create", body={
  "project_id": session.state.project_id,
  "material_ids": session.state.material_ids,
})
```

### 参数来源描述

用自然语言标注参数从哪来：

| 写法 | 说明 |
|------|------|
| `<当前 project_id>` | 从 bizContext 中获取 |
| `<用户确认的 material_ids>` | 从前序步骤的用户确认结果获取 |
| `<上一步返回的 base_task_id>` | 从上一个 API 调用的返回值获取 |
| `"固定值"` | 硬编码值，直接使用 |

### 请求/响应示例（推荐）

为关键 API 提供完整的请求和响应 JSON 示例，帮助 Claude 理解实际数据结构：

```json
// 请求示例
{
  "user_message": "帮我把前4集剪成混剪视频",
  "workflow_type": "clip_story",
  "material_ids": [107685, 62515, 62514, 62513],
  "existing_form": {}
}

// 响应示例
{
  "code": 0,
  "status": "success",
  "data": {
    "tasks": [...]
  }
}
```

---

## 异步任务处理写法

### 有回调（callback_enabled=true）

```
调用成功后检查返回结果中是否有 callback_enabled=true：
→ true: 告知用户任务已提交，结束当前轮次，等待系统回调自动唤醒
→ false: 按下方 register_async_poll 逻辑处理
```

### 有轮询配对（register_async_poll）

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
  delay_minutes: <根据预估耗时动态计算>
  max_polls: <动态计算值>
  context_message: "描述当前在做什么..."
```

### 动态轮询参数设计（重要）

对于耗时不固定的异步任务，必须根据实际数据动态计算轮询参数：

- **`delay_minutes`**：任务预计完成时间的 80% 处开始轮询，避免无效查询
- **`poll_interval`**：短任务 10-30s，中等任务 60-180s，长任务 180-300s
- **`max_polls`**：覆盖预估剩余时间 + 余量，设置合理上下限

**示例（剧情解析，解析速度比 1:11）：**

```
预估分钟 = 最长素材时长(分钟) × 11
delay_minutes = 预估分钟 × 0.8（向下取整，下限2，上限60）
poll_interval = 180（3分钟一次）
max_polls = 5~20
```

**SKILL.md 中的描述方式：**

用自然语言说明计算逻辑，不要写 Python 代码：

> 从 episode_list 中找到时长最长的素材，按 1:11 比例估算解析耗时。
> delay_minutes 设为预估时间的 80%，poll_interval 设为 3 分钟，max_polls 下限 3 上限 20。

### 多条件完成判定

```
completion_config:
  any_of:
    - field: "data.0.status"
      op: "eq"
      value: "SUCCESS"
    - field: "data.0.status"
      op: "eq"
      value: "FAIL"
```

### 同步 API

直接处理返回结果，不需要轮询。

---

## 用户交互表单（ask_user_interact）

### 调用格式

```
ask_user_interact:
  interaction_type: "业务标识"
  title: "表单标题"
  tabs:
    - key: "tab_1"
      label: "页签名"
      fields:
        - key: "field_name", type: "number", label: "显示名",
          value: 默认值, min: 1, max: 20, required: true
  context: {}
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
| `media_info` | 多媒体资源 URL | — | `accept`, `preview` |

### 约束

- 每个 turn **只能调用一次** `ask_user_interact`
- 调用后本轮结束，不要在同一 turn 继续调其他工具
- `context` 中 `project_id`、`user_uid` 等由系统自动注入，无需手动传

### 用户响应格式

```json
{
  "interaction_response": true,
  "interaction_type": "业务标识",
  "action": "confirm",
  "data": { "tab_key": { "field_key": value } }
}
```

---

## 数据流设计原则

### 跨 sub_skill 数据传递

Claude 工作在对话上下文中，sub_skill 之间的数据传递是自然的：

- 上一个 API 的返回值自动在对话上下文中可用
- 不需要显式"保存"或"加载"操作
- 在 SKILL.md 中用自然语言描述数据来源即可

**正确写法：**
> 前置条件：sub_skill_02 完成，已获得剪辑方案结果（schemes 列表）

**错误写法：**
> 前置条件：session.state.nsdm_clip_plans 已设置

### 长程任务的数据持久化

对于可能跨越多轮（因异步轮询中断）的数据，Claude 通过 `TodoWrite` 追踪进度，大体量数据落盘为独立文件。SKILL.md 不需要关心这个细节。

---

## knowledge/ 目录

放置参考资料，如：
- 检查清单（checklist）
- 业务规则文档
- 数据格式说明

文件会在 `activate_skill` 时复制到 session workspace，Claude 可通过 `Read` 工具查看。

## tools/ 目录

放置预置的 Python 脚本，如数据处理脚本。

规则：
- 脚本通过 `run_python_script` 或 `sandbox_bash` 执行
- 可使用 `call_tool()` 回调 API
- SKILL.md 中需要标注"不要修改此脚本"（如果脚本是固定逻辑）
