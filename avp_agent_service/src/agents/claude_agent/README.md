# claude_agent 模块

将 Claude Code SDK 包装为 Google ADK `BaseAgent`，使其可作为 root_agent 的子代理参与多 Agent 编排。

## 模块结构

```
claude_agent/
├── claude_agent.py       # 核心：生命周期管理、SDK 调用、状态桥接
├── claude_adaptor.py     # 纯转换层：Claude SDK 消息 → ADK Event
├── cc_observer.py        # 观测器：工具调用链路记录到 DB（纯观测，不含安全策略）
├── cc_tool_config.py     # 工具配置：tools / allowed_tools / disallowed_tools 单一 source of truth
├── security_guard.py     # 安全策略：路径沙箱、敏感路径拦截、Bash 重定向
├── process_manager.py    # 进程管理：CLI PID 文件、进程树 kill
├── tool_call_ctx.py      # 兼容导入层（实际定义在 src/common/tool_call_ctx.py）
├── system_prompt.py      # 系统提示词（独立维护，避免改动核心逻辑）
└── README.md
```

## 设计思路

### 核心问题：两套 Agent 框架的桥接

项目使用 Google ADK 做顶层编排，但需要引入 Claude 的 Agentic 能力（工具调用、多轮推理）。
Claude Agent SDK 通过启动 Claude Code CLI 子进程来运行，与 ADK 的 `BaseAgent` 接口完全不同。

**解决方案**：`ClaudeSubAgent` 继承 ADK `BaseAgent`，在 `_run_async_impl` 中启动 Claude SDK 子进程，
将 Claude 的流式消息实时转换为 ADK `Event` 并 yield，对上层 ADK Runner 完全透明。

```
ADK Runner
  └─ root_agent (Gemini)
       └─ transfer_to_agent("claude_agent")
            └─ ClaudeSubAgent._run_async_impl()
                 ├─ ClaudeSDKClient(options) — 启动 CLI 子进程
                 ├─ client.query(prompt)     — 发送用户请求
                 └─ client.receive_response()
                      └─ Claude2AdkAdaptor   — 逐条转换为 ADK Event yield 出去
```

### 关键设计决策

**1. 每个 ADK Session 一个独立工作目录（cwd）**

Claude Code CLI 以 cwd 为锚点管理 session 数据和文件读写。
并发 session 共享 cwd 会导致文件冲突和 session 数据混乱。

```
{SESSION_DIR_BASE}/
├── {adk_session_id_1}/    ← session 1 的 cwd
├── {adk_session_id_2}/    ← session 2 的 cwd
└── ...
```

`SESSION_DIR_BASE` 通过 `conf/config.conf → [claude_model].claude_sdk_session_dir` 配置，
支持 `~` 展开（`os.path.expanduser`），默认回退到 `{PROJECT_CWD}/cc_sessions/`。

**2. Session Resume（会话续接）**

Claude SDK 支持 `resume=session_id` 恢复之前的对话上下文。
`claude_session_id` 存储在 ADK `session.state` 中，跨请求持久化。

首次调用时 Claude 返回 `SystemMessage(subtype="init")` 携带 session_id，
捕获后写入 state，后续请求自动带上 resume。

**3. ADK 对话历史注入（首次调用）**

首次调用 Claude（无 resume）时，用户可能已经和 Gemini 对话了多轮。
`_extract_session_history()` 从 ADK session.events 提取前序对话文本，
注入到 prompt 中，避免 Claude 缺乏上下文。

**4. 事件转换的职责分离**

`Claude2AdkAdaptor` 是纯函数工具类，无 IO、无状态、无副作用：
- `ThinkingBlock` → `thought=True` 的 Event（前端显示为思考过程）
- `TextBlock` → 正常文本 Event（前端显示为回答）
- `ToolUseBlock` → 工具调用通知（`thought=True`，作为进度推送）
- `AskFollowupQuestion` → 特殊处理，作为正常文本展示（含选项列表）
- `ResultMessage` → `turn_complete=True` 的终结 Event

**5. 中断机制**

用户可通过 HTTP 接口触发中断，流程：
```
HTTP /interrupt → Redis SET interrupt_{session_id}
                       ↓
_monitor_interrupt (每 0.5s 轮询 Redis)
                       ↓
                  client.interrupt() → 终止 CLI 子进程
```
`finally` 块中兜底调用 `interrupt()`，防止 run.py 删 Redis key 导致监听遗漏。

**6. MCP 工具注入**

通过 `mcp_servers` 参数注入内部 MCP Server（`blue_api_mcp_server`），
提供 `list_skills` / `activate_skill` / `blue_query_api_docs` / `blue_exec_api` / `register_async_poll` / `cancel_async_poll` 六个工具，
使 Claude 可以按需激活业务技能、调用后端 API、并注册异步轮询任务。

**7. 观测层（CcObserver）**

通过 Claude SDK 的 hooks 机制（PreToolUse / PostToolUse）记录每次工具调用到数据库。
核心 trick：`think_before` 桥接 — AssistantMessage 中 ThinkingBlock 和 ToolUseBlock
是顺序排列的，Observer 在 `observe_assistant_message` 中按 `tool_use_id` 建立
思考内容→工具调用的映射（`think_map`），在 hook 回调时取出并关联写入 DB。

## Trick 点总结

| Trick | 问题 | 解决方案 |
|-------|------|---------|
| cwd 隔离 | 并发 session 文件冲突 | 每个 ADK session 独立 cwd 目录 |
| cwd 三级回退 | 容器只读文件系统 | 配置路径 → 项目目录 → 系统临时目录 → mkdtemp |
| `expanduser` | 配置中 `~` 路径不展开 | 加载配置时 `os.path.expanduser` |
| resume 失效检测 | cwd 回退后旧 session 数据丢失 | 检测 `cwd_is_fallback` 时主动清除 resume |
| resume 重试 | 任意原因 resume 失败 | except 中清除 resume 自动重试一次 |
| 历史注入 | 首次调用缺乏 ADK 对话上下文 | `_extract_session_history` 提取并注入 prompt |
| think_before 桥接 | hook 回调时无法获取前置思考 | `think_map` 在消息流中预建映射 |
| 中断兜底 | Redis key 被提前删除 | `finally` 中额外调用 `client.interrupt()` |
| env 注入 | Claude 需要业务凭证和上下文 | `_get_avp_env` 从 Redis + session state 组装环境变量 |

## 多实例部署方案

当前设计为单实例部署，以下是支持多实例时需要解决的核心问题和方案。

### 核心挑战：Claude 工作空间（cwd）的共享

Claude Code CLI 将 session 数据（对话历史、PLAN.md、中间文件）存储在 cwd 本地文件系统中。
多实例部署时，同一个 ADK session 的请求可能被路由到不同实例，导致：
- 实例 A 创建的 session 数据，实例 B 的 cwd 中不存在
- resume 找不到 session 文件，报错退出
- PLAN.md 等中间文件状态不一致

### 方案一：共享存储（推荐）

将 `claude_sdk_session_dir` 挂载到共享文件系统（NFS / CephFS / EFS）。

```
# config.conf
[claude_model]
claude_sdk_session_dir = /mnt/shared/cc_sessions/
```

```
┌──────────────┐     ┌──────────────┐
│  Instance A  │     │  Instance B  │
│  cwd = /mnt/ │     │  cwd = /mnt/ │
│  shared/cc/  │     │  shared/cc/  │
│  {session}/  │     │  {session}/  │
└──────┬───────┘     └──────┬───────┘
       │                    │
       └────────┬───────────┘
                │
       ┌────────▼────────┐
       │  NFS / CephFS   │
       │  /mnt/shared/   │
       │   cc_sessions/  │
       └─────────────────┘
```

**优点**：改动最小，只需运维层面挂载共享卷
**注意事项**：
- 文件锁：Claude CLI 可能使用 flock，需确保共享 FS 支持 POSIX 锁
- 性能：NFS 对小文件读写延迟较高，可考虑 tmpfs + 定期同步
- 并发写：同一 session 不应并发执行（已由 ADK `running_session` Redis key 保证互斥）

### 方案二：会话亲和性（Session Affinity）

在负载均衡器层面配置 session 亲和：同一 `session_id` 的请求始终路由到同一实例。

```
# Nginx upstream
upstream avp_backend {
    hash $arg_session_id consistent;
    server instance-a:8000;
    server instance-b:8000;
}
```

或 Kubernetes：
```yaml
# Service 配置 sessionAffinity
sessionAffinity: ClientIP
# 或使用 Istio DestinationRule
trafficPolicy:
  loadBalancer:
    consistentHash:
      httpHeaderName: X-Session-ID
```

**优点**：无需共享存储，每个实例维护自己的本地 cwd
**缺点**：
- 实例重启 / 扩缩容时亲和性断裂，需配合方案三降级
- 不适合频繁扩缩的场景

### 方案三：放弃 Resume（最简降级）

多实例场景下如果 session 数据不可用，直接放弃 resume，每次都创建新 Claude session。
当前代码已实现此降级逻辑（`cwd_is_fallback` 时清除 resume + except 重试）。

**代价**：
- 失去跨请求对话连续性（Claude 每次从头开始）
- 通过 `_extract_session_history` 注入 ADK 历史可部分弥补
- 长程任务依赖 PLAN.md 文件恢复，需确保写入路径一致

### 推荐组合

| 部署规模 | 推荐方案 |
|---------|---------|
| 单实例 / 开发环境 | 当前方案（本地 cwd）即可 |
| 2-3 实例小规模 | 方案二（Session Affinity）+ 方案三（降级兜底） |
| 大规模 / K8s | 方案一（共享存储）为主 + 方案三（降级兜底） |

### 需要配合的改动清单

若实施多实例部署，除 cwd 共享外还需关注：

1. **Redis 互斥锁**：当前 `running_session_{sid}` 已用 Redis，天然支持多实例互斥
2. **MCP Server 实例化**：`create_blue_api_mcp_server()` 每次调用创建新实例，无跨实例共享问题
3. **CcObserver DB 写入**：使用 Postgres，天然支持多实例并发写
4. **Claude CLI 进程管理**：每个实例独立管理自己的 CLI 子进程，无冲突
5. **Interrupt 传播**：Redis key 机制天然跨实例，任一实例均可触发中断
