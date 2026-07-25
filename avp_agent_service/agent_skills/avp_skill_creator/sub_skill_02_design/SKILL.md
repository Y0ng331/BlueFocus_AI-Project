# sub_skill_02_design — 设计 skill 结构

## 目标

根据候选 API 设计 skill 的目录结构、sub_skill 拆分方案、数据流和异步策略。

## 步骤

### 1. 确定 sub_skill 拆分

根据业务流程的自然阶段拆分 sub_skill，每个 sub_skill 应该：
- 有明确的输入和输出
- 覆盖一个完整的子流程（一次用户交互 or 一个异步任务周期）
- 包含 1-5 个 api_code

命名规范：`sub_skill_01_xxx`、`sub_skill_02_xxx`...（数字编号 + 语义后缀）

**拆分原则：**
- 用户确认/交互环节独立为一个 sub_skill（因为 ask_user_interact 会中断 turn）
- 长时异步任务独立为一个 sub_skill（因为 register_async_poll 会中断 turn）
- 可选/循环步骤独立为一个 sub_skill（如"AI 二次修改"可多轮迭代）

### 2. 设计数据流

明确每个 sub_skill 之间的数据传递方式：

| 来源 | 传递方式 |
|------|----------|
| 前一步 API 的返回值 | 对话上下文中自然可用 |
| 用户确认表单的数据 | 下一轮消息中收到 interaction_response |
| bizContext 中的参数 | 每轮消息自动携带 |
| 需要跨多轮保持的大数据 | 保存为独立文件（如 `data/*.json`）或用 `TodoWrite` 追踪 |

**关键：不依赖 session.state，Claude 在对话上下文中管理所有数据。**

### 3. 设计异步策略

对每个 exec API 确定处理方式：

| 条件 | 策略 |
|------|------|
| `callback_enabled=true` | 回调优先 — 调用后立即结束轮次 |
| 有 `poll_query_api` 配对 | `register_async_poll` — 注册后台轮询 |
| 都没有 | 同步等待返回 |

对于需要 register_async_poll 的任务，设计轮询参数：
- **是否需要 delay_minutes？** — 如果任务预计 >2 分钟才能完成，应设置延迟启动
- **poll_interval 多少？** — 短任务 10-30s，中等 60-180s，长任务 180-300s
- **max_polls 如何确定？** — 是固定值还是需要根据输入数据动态计算？
- **completion_config 用什么字段/条件判断？**

### 4. 设计用户交互

如果 skill 需要用户确认参数（ask_user_interact），设计：
- 在哪个 sub_skill 中触发表单
- 表单包含哪些 tab 和 fields
- 用户确认后如何合并到后续参数
- 用户取消如何处理

### 5. 设计依赖链图

```
sub_skill_01_xxx  — 描述
  └→ sub_skill_02_xxx  — 描述
       └→ sub_skill_03_xxx  — 描述
```

### 6. 用户确认

使用 `ask_user_interact` 展示设计方案，让用户确认：
- sub_skill 拆分是否合理
- 数据流是否清晰
- 异步策略是否符合预期
- 用户交互环节是否合适

## 产出

- skill 目录结构设计
- 每个 sub_skill 的 API 列表和异步策略
- 数据流设计（各步骤间的参数传递）
- 依赖链图
- 用户确认的设计方案
