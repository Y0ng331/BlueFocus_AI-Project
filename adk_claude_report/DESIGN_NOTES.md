# ADK + Claude Code SDK 融合方案 — 设计笔记

## 1. 项目背景

**痛点**：原有 ADK agent 只能跟进到"创建报告"步骤，用户提出修改时无法对报告做优化。

**解决方案**：ADK 负责理解/收集用户需求，Claude Code SDK 负责执行（拉取素材、生成报告、迭代修改）。

---

## 2. 心影 AVP 方案参考

通过分析 `D:\Math毕设\BlueFocus\avp_agent_service` 仓库（分支 `feat/claude-sdk-agent-integration`），发现心影团队的实现方式：

### 核心架构

```
root_agent (Gemini)
├── blueneo_main_agent    → 漫剧
├── mix_project_agent_v3  → 混剪
├── claude_agent          → 通用执行（Claude Code SDK）
└── claude_skill_creator_agent → 技能创建
```

### 关键技术点

| 技术 | 说明 |
|------|------|
| `claude-agent-sdk` 包 | pip 包 `>=0.1.59`，启动 Claude Code CLI 子进程 |
| `ClaudeSubAgent` | 继承 ADK `LlmAgent`，重写 `_run_async_impl` |
| `Claude2AdkAdaptor` | 纯转换层：Claude SDK 消息 → ADK Event |
| MCP Server | 通过 MCP 协议暴露业务工具（list_skills, blue_exec_api 等） |
| Session Resume | `claude_session_id` 存入 ADK session.state，跨请求持久化 |
| 独立 cwd | 每个 ADK session 一个独立工作目录，避免并发冲突 |
| 历史注入 | 首次路由至 Claude 时，从 ADK session.events 提取前序对话注入 prompt |

### 关键文件位置（avp_agent_service）

- `src/agents/claude_agent/claude_agent.py` — ClaudeSubAgent 核心
- `src/agents/claude_agent/claude_adaptor.py` — 消息转换
- `src/agents/claude_agent/cc_tool_config.py` — 工具配置
- `src/agents/claude_agent/system_prompt.py` — 系统提示词
- `src/agents/claude_agent/adk_cc_context.py` — 上下文传递
- `src/agents/claude_agent/security_guard.py` — 安全策略
- `src/agents/root_agent.py` — 注册 claude_agent 为 sub_agent

---

## 3. 我们的实现（adk_claude_report）

### 项目结构

```
adk_claude_report/
├── main.py
├── conf/config.conf
├── src/
│   ├── app.py                    # FastAPI
│   ├── actions/run.py            # SSE/Sync 端点（ADK Runner 统一驱动）
│   ├── adk/
│   │   ├── root_agent.py         # Gemini root_agent + sub_agents=[claude_report_agent]
│   │   ├── state_tools.py        # 4 个表单收集工具
│   │   └── form_schema.py        # 表单 Pydantic 模型
│   └── claude_agent/
│       ├── claude_agent.py       # ClaudeSubAgent（核心）
│       ├── claude_adaptor.py     # Claude SDK → ADK Event
│       ├── system_prompt.py      # 报告助手提示词
│       ├── mcp_server.py         # MCP Server 配置
│       └── mcp_server_impl.py    # 4 个 skills 实现（mock）
└── requirements.txt
```

### Skills（= MCP 工具）

| Skill | 功能 | 状态 |
|-------|------|------|
| `pull_materials` | 根据筛选条件拉取素材 | Mock |
| `generate_report` | 生成结构化分析报告 | Mock |
| `modify_report` | 修改报告章节/结论 | Mock |
| `export_report` | 导出为 markdown/json/表格 | Mock |

### 数据流

```
1. 用户发消息 → FastAPI /api/run/stream
2. ADK Runner 启动 root_agent (Gemini)
3. Gemini 收集表单，写入 session.state["request_form"]
4. Gemini transfer_to_agent("claude_report_agent")
5. ClaudeSubAgent._run_async_impl() 启动 Claude Code CLI 子进程
6. Claude 通过 MCP 调用 skills，生成/修改报告
7. Claude SDK 消息 → Claude2AdkAdaptor → ADK Event → SSE 输出
8. 后续用户消息通过 resume 机制保持 Claude 对话连续性
```

---

## 4. 版本演进

| 版本 | 方案 | 问题 |
|------|------|------|
| v1（旧） | ADK + Anthropic SDK (手写 tool_use loop) | 两阶段独立系统，手动 phase 切换，代码复杂 |
| v2（当前） | ADK + claude-agent-sdk (Claude Code CLI 子进程) | 对齐心影方案，Claude 作为 ADK 子 agent |

---

## 5. 部署要求

1. `npm install -g @anthropic-ai/claude-code` — 安装 Claude Code CLI
2. `claude login` — 认证
3. Google Cloud Vertex AI 访问权限（Gemini）
4. `pip install -r requirements.txt`

---

## 6. 待办 / 后续

- [ ] 替换 mock skills 为真实 API
- [ ] 添加安全策略（路径沙箱、Bash 命令白名单）
- [ ] 添加观测层（工具调用链路写入 DB）
- [ ] 并发控制（Redis 互斥锁）
- [ ] 中断机制（Redis key 触发 client.interrupt()）
- [ ] 多实例部署方案（共享存储 or session affinity）

---

## 7. 关键认知

- **Claude Code CLI ≠ Claude API**：`claude-agent-sdk` 是对 Claude Code CLI 的 Python 封装，启动的是一个完整的 agentic 子进程（有文件读写、工具调用等能力），不是简单的 `messages.create` API 调用
- **Skill = MCP 工具**：业务层叫 skill，技术层通过 MCP 协议暴露给 Claude
- **avp_agent_service 的 .claude 目录**：是团队用 Claude Code CLI 开发代码时留下的（开发工具），运行时通过 `claude-agent-sdk` 包调用 CLI

---

## 8. Session 2 补充（2026-05-09）

### 8.1 架构确认

经与 leader 对齐后确认：
- **ADK 原有架构零改动** — root_agent (Gemini)、4 个表单收集工具（`*_state`）、对话收集流程全部保留
- **唯一的变化**：在 root_agent 下多挂了一个子 agent `claude_report_agent`
- Claude agent 拥有工具，可在执行过程中**多轮迭代**（反复调用 modify_report、重新 pull_materials 等）

### 8.2 Leader 的指导意见

> "现在看起来，只要有skills，接在我们之前的multi_agent架构上就可以。心影做了ADK+claude code sdk融合方案，他们把claude包装成了一个万能的子agent，添加了一堆skill，这样adk的只需要处理并理解用户的需求，后面执行需求可以都交给claude。"

关键点：
- Claude 不是独立系统，而是 ADK 树中的一个**子 agent 节点**
- 与心影方案一致：`transfer_to_agent` 路由，跨 turn 保持在 Claude agent
- 心影的 gitlab 链接对应的就是 `avp_agent_service` 仓库

### 8.3 Skill 更新

- `export_report` 导出格式从 `multidimensional_table`（多维表格）改为 `feishu_doc`（飞书云文档）
- 新增素材预览/摘要确认流程：`pull_materials` 返回后 Claude 会主动生成摘要让用户确认

### 8.4 完整工作流程

```
1. 用户: "帮我分析近7天抖音美妆爆款"
2. root_agent (Gemini): 对话式收集表单信息，展示确认摘要
3. 用户: "确认"
4. root_agent: 写入表单 → transfer_to_agent("claude_report_agent")
5. Claude: 调用 pull_materials → 展示素材摘要/预览，问用户是否确认
6. 用户: "可以" / "不对，换个时间范围"
7. Claude: 确认后调用 generate_report → 展示报告预览
8. 用户: "结论太简单了，加点数据支撑"
9. Claude: 调用 modify_report → 展示新版本（version+1）
10. 用户: "OK，导出"
11. Claude: 调用 export_report(format="feishu_doc") → 返回飞书云文档链接
```

### 8.5 测试方式

```bash
# 前置
npm install -g @anthropic-ai/claude-code
claude login
pip install -r requirements.txt

# 启动
python main.py

# 测试
python test_flow.py          # 同步接口
python test_flow.py stream   # SSE 流式
# 或 curl 手动调用 /api/run/sync
```