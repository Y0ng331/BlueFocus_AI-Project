# tools — MCP 工具层 + ADK 原生工具

为 Agent 提供外部 API 调用、代码执行、技能管理、用户交互等工具能力。

## 目录结构

```
src/tools/
├── blue_api_mcp_server.py   # MCP Server 组装层：声明工具 schema、路由分发
├── blue_api_mcp_impl.py     # MCP 业务逻辑：技能管理、API 调用、异步轮询注册
├── blue_api_client.py       # Blue API HTTP 客户端（认证注入、请求发送）
├── code_executor.py         # 代码执行门面：委托 sandbox provider 执行 Python 脚本
├── safe_code_check.py       # 代码安全校验：静态黑名单 + LLM 护栏
├── memory.py                # ADK 原生工具：memorize / forget（session.state 持久化）
├── user_interaction/        # 用户交互子模块
│   ├── mcp_tools.py         # 通用多 Tab 表单交互 MCP 工具
│   └── DESIGN.md            # 交互协议设计文档
├── anime_tool.py            # ADK 原生工具：漫剧业务工具
├── mix_project_tool.py      # ADK 原生工具：混剪工程工具
├── mix_artwork_tool.py      # ADK 原生工具：混剪素材工具
├── shooting_tool.py         # ADK 原生工具：拍摄工具
├── get_capital_tool.py      # ADK 原生工具：资产查询工具
└── README.md
```

## 两类工具体系

### MCP 工具（Claude sub-agent 使用）

通过 `blue_api_mcp_server.py` 组装为 MCP Server，注入 Claude SDK 的 `mcp_servers` 参数。

| 工具 | 说明 |
|------|------|
| `blue_query_api_docs` | 查询 api_code 的接口文档/schema（本地 DB，不调远程） |
| `blue_exec_api` | 调用远程业务 API（查询数据/创建/更新/删除，支持回调注入） |
| `register_async_poll` | AI 注册异步轮询任务（含 fail-fast 预检） |
| `cancel_async_poll` | AI 取消异步轮询任务 |
| `list_skills` | 列出可用业务技能 |
| `activate_skill` | 激活指定技能（加载 SKILL.md + api.json） |
| `run_python_script` | 在沙箱中执行 Python 脚本 |
| `ask_user_interact` | 通用多 Tab 表单交互（用户确认/输入） |

### ADK 原生工具（Gemini sub-agents 使用）

直接注册到 ADK Agent 的 `tools` 参数，由 Gemini 模型调用。

| 模块 | 工具 |
|------|------|
| `mix_project_tool.py` | 混剪工程 CRUD 操作 |
| `mix_artwork_tool.py` | 混剪素材管理 |
| `anime_tool.py` | 漫剧数据同步、描述生成等 |
| `shooting_tool.py` | 拍摄相关操作 |
| `memory.py` | session 级记忆存取 |

## 关键设计

### API 调用链路

```
MCP tool (blue_exec_api)
  → blue_api_mcp_impl.do_exec_api()
    ├─ BlueApiCallTracker 校验（白名单 + 依赖）
    ├─ blue_api_client.blue_exec_api() → HTTP 请求
    ├─ callback_enabled → 注入 X-Callback-Url 头
    └─ poll_query_api → 附加 async_poll_hint
```

### 异步轮询注册

`register_async_poll` 的 fail-fast 机制：
1. 参数校验 + 范围限制（interval [10,600], max_polls [1,300]）
2. **立即调用 query API** 验证可达性
3. 如果条件已满足 → 返回 `already_completed`
4. 否则 → 写入 `CcAsyncPoll` 表，后台 poller 接管

### 用户交互协议

`ask_user_interact` 工具调用立即返回（非阻塞），前端通过 SSE `function_call` 事件识别交互类型并渲染 UI，用户响应作为普通聊天消息回到下一轮 agent turn。
