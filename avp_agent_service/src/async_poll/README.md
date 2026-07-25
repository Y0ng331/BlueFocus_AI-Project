# async_poll — AI 驱动的异步任务轮询引擎

解决 Claude SDK agent 调用长时间异步 API 时连接超时断开的问题。AI 提交异步任务后，通过 MCP 工具 `register_async_poll` 注册轮询策略并立即退出，系统后台自动轮询 query API，条件命中后复用回调机制唤醒 AI 继续工作。

## 目录结构

```
src/async_poll/
├── __init__.py       # 导出 async_task_poller 单例、AsyncTaskPoller 类
├── condition.py      # 完成条件评估器（dot-path 取值 + 多操作符 + 组合逻辑）
├── poller.py         # 后台轮询引擎（Timer + ThreadPool + Redis 分布式锁）
└── README.md
```

## 核心架构

```
AI turn:
  blue_exec_api("vdoai_oneclick_create", ...)
    ↓
  register_async_poll(query_api_code, completion_config, ...)
    ├─ fail-fast: 立即调用 query API 验证可达性
    ├─ 条件已满足 → 直接返回 already_completed
    └─ 写入 CcAsyncPoll 表 → 返回 poll_id → AI 结束 turn

后台:
  AsyncTaskPoller (threading.Timer, 10s 间隔)
    ├─ Redis scheduler_lock (NX+EX) → 多 worker 只有一个扫描
    ├─ 查 DB: status='polling' AND next_poll_time <= now
    └─ ThreadPoolExecutor(8) 并行执行:
         ├─ Redis task_lock (NX+EX) → 防重复 poll
         ├─ raw_query_api() → evaluate(completion_config, response)
         │   ├─ 条件命中 → status='completed' → _inject → 唤醒 AI
         │   ├─ 次数耗尽 → status='timeout' → _inject → 通知 AI
         │   └─ 未命中 → 更新 next_poll_time，继续轮询
         └─ 释放 task_lock
```

## 三级异步策略

| 优先级 | 条件 | 行为 |
|--------|------|------|
| 1 | `callback_enabled=true` | 不轮询，等外部回调 |
| 2 | 有 `async_poll_hint` 或已知配对 query API | 调用 `register_async_poll` 注册后台轮询 |
| 3 | 用户明确要求 | `blue_api_wait` 手动轮询（兜底） |

## 条件评估器 (condition.py)

支持 dot-notation 路径取值和多种操作符：

```python
# 单条件
{"field": "data.state", "op": "eq", "value": "success"}

# OR 组合
{"any_of": [
    {"field": "data.state", "op": "eq", "value": "success"},
    {"field": "data.state", "op": "eq", "value": "failed"}
]}

# AND 组合
{"all_of": [条件1, 条件2]}
```

操作符: `eq`, `ne`, `in`, `not_in`, `exists`, `contains`

## 多 worker 安全

- **scheduler_lock** (`async_poll:scheduler_lock`, TTL=8s): 保证同一时刻只有一个 worker 执行 DB 扫描
- **task_lock** (`async_poll:lock:{poll_id}`, TTL=60s): 保证同一任务不被多个 worker 重复执行
- DB 为唯一 source of truth，锁仅用于避免重复工作

## DB 连接池安全

`_do_poll` 分三阶段执行，避免 HTTP 调用期间占用 DB 连接：

1. **读取阶段**: 打开 DB session → 读取任务字段到 `task_data` dict → 关闭
2. **HTTP 阶段**: 调用 `raw_query_api()`，不持有 DB 连接
3. **更新阶段**: 打开新 DB session → 评估条件 → 更新状态 → 关闭

## 数据模型

`CcAsyncPoll` 表（DDL: `src/sql/insert_cc_async_poll.sql`）:

| 字段 | 说明 |
|------|------|
| `poll_id` | 唯一标识（UUID） |
| `session_id` | 关联的 ADK session |
| `query_api_code` | 轮询的 query API |
| `query_params` | 查询参数 (JSONB) |
| `completion_config` | 完成条件 (JSONB) |
| `poll_interval` | 轮询间隔（秒），范围 [10, 600] |
| `max_polls` | 最大轮询次数，范围 [1, 300] |
| `status` | polling / completed / failed / timeout / cancelled |
| `next_poll_time` | 下次轮询时间（partial index 加速） |

## MCP 工具

| 工具 | 说明 |
|------|------|
| `register_async_poll` | AI 注册异步轮询任务，含 fail-fast 预检 |
| `cancel_async_poll` | AI 取消轮询任务（需 session 匹配） |

## 生命周期

- **启动**: `app.py` FastAPI startup → `async_task_poller.start()`
- **运行**: 每 10s 扫描一次，ThreadPool 并行执行
- **停止**: FastAPI shutdown → `async_task_poller.stop()`
