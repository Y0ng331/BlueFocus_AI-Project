# 爆款创意中心 — 智能报告 Skill PRD

## 1. 产品定位

基于 MCP 协议的广告素材分析 Skill。通过自然语言对话完成素材筛选、AI 视觉分析、报告生成与多轮迭代修改。以 MCP Server 形式独立交付，可接入任何支持 MCP 协议的 Agent 框架。

## 2. 核心能力

| 能力 | 说明 |
|------|------|
| 多维度筛选 | 按平台/国家/广告主/语言/曝光量/时长等条件筛选 1200+ 条真实广告素材 |
| AI 视觉分析 | Gemini 2.5 Flash 对素材图片进行结构化内容分析（创意标签、画面风格、营销卖点、情感基调等） |
| 智能报告生成 | Claude 基于分析数据撰写完整报告（数据概览、表现分析、关键洞察、优化建议） |
| 多轮迭代修改 | 用户可反复要求修改报告内容，不限轮次 |
| 报告导出 | Markdown / JSON / 飞书云文档（TODO） |

## 3. 系统架构

```
任意 Agent 框架（ADK / LangChain / 直接 Anthropic SDK）
        │
        ▼
   Claude (Anthropic SDK, tool_use agent loop)
        │
        ▼ stdio
   MCP Server (report-tools)
   ├── pull_materials    — 素材筛选（真实数据，支持追加）
   ├── preview_materials — 素材预览摘要
   ├── analyze_materials — Gemini 视觉分析（限流+进度+重试）
   ├── generate_report   — 报告框架生成
   ├── modify_report     — 报告迭代修改
   └── export_report     — 报告导出
```

**交付边界**：
- ✅ MCP Server 实现（`mcp_server_impl.py`）
- ✅ Skill 提示词（`system_prompt.py`）
- ✅ 测试脚本（工具级 + 对话级）
- ❌ ADK 编排层（上游框架负责）
- ❌ FastAPI / Session 管理（上游服务负责）

## 4. 数据说明

| 维度 | 内容 |
|------|------|
| 数据源 | `output_all.json`（1200 条），可通过 `USE_LIVE_API=true` 切换实时 API |
| 平台 | tiktok(205)、applovin(206)、admob(242)、kwai(105) 等 16 个 |
| 地区 | BRA(140)、USA(140)、FRA(66) 等 20+ 国家 |
| 广告主 | kwai.com(82)、www.temu.com(67)、Crick AI(18) 等 |
| 曝光量 | 2 ~ 481,458 |
| 视频时长 | 0 ~ 1,540 秒 |
| 单次返回上限 | `limit` 参数，默认 400，可设为任意值 |

## 5. 用户流程

```
用户: "帮我分析 tiktok 平台的高曝光素材"
  │
  ├─ [1] pull_materials(platform=tiktok, sort_by=impression)
  │      → 返回该平台全部素材（如 tiktok 有 205 条）
  ├─ [2] preview_materials → 展示 TOP10 摘要，用户确认
  ├─ [3] analyze_materials → Gemini 逐条视觉分析（10次/分钟，进度条）
  ├─ [4] generate_report → Claude 撰写完整报告
  │
  ├─ 用户: "把结论改详细一点"
  ├─ [5] modify_report → 修改指定章节
  │
  ├─ 用户: "加入 Temu 做竞品对比"
  ├─ [6] pull_materials(advertiser=temu, append=true) → 追加数据到缓存
  ├─ [7] Claude 综合两批数据生成竞品分析
  │
  └─ 用户: "导出"
     [8] export_report(format=markdown) → 完成
```

## 6. 工具设计

### 6.1 pull_materials

| 参数 | 类型 | 说明 |
|------|------|------|
| platform | string | 平台（支持中英文：抖音→tiktok） |
| country | string | 国家代码/中文（巴西→BRA） |
| advertiser | string | 广告主（模糊匹配） |
| language | string | 语言代码/中文（日语→ja） |
| min/max_impression | int | 曝光量范围 |
| min/max_duration | int | 时长范围（秒） |
| sort_by | enum | impression / heat / duration / days |
| sort_order | enum | desc / asc |
| limit | int | 返回数量上限（默认 400） |
| **append** | bool | **true=追加到缓存**（多次拉取场景），false=覆盖（默认） |

### 6.2 analyze_materials

| 特性 | 说明 |
|------|------|
| 分析引擎 | Gemini 2.5 Flash（OpenAI 兼容格式） |
| 图片策略 | 下载→base64→data URL（解决外部访问限制） |
| 限流 | 10 次/分钟，6 秒间隔 |
| 进度输出 | 写入 `.analyze_progress.json`，客户端实时读取 |
| JSON 容错 | 解析失败自动重试一次，仍失败降级保留原文 |
| 输出 Schema | Video Analysis（时间切片）+ Video Attributes（整体属性） |
| 默认行为 | 分析全部已拉取素材（top_n=0） |

### 6.3 generate_report / modify_report

- 流程标记工具：返回框架/确认信号
- 实际报告内容由 Claude 在对话中完整输出给用户
- modify 支持：modify_section / add_section / delete_section / update_conclusion

### 6.4 export_report

| 格式 | 状态 |
|------|------|
| markdown | ✅ |
| json | ✅ |
| feishu_doc | TODO |

## 7. 交付物

```
src/claude_agent/
├── system_prompt.py         # Skill 提示词（角色+SOP+语义规则+输出约束）
├── mcp_server_impl.py       # MCP Server 实现（6 个工具，真实逻辑）
└── mcp_server.py            # MCP Server 启动配置

测试脚本/
├── test_mcp_client.py       # 工具级测试（逐个验证）
├── test_mcp_chat.py         # 对话级测试（Claude + MCP 完整流程）
└── test_claude_report.py    # 独立测试（不依赖 MCP，直接 Anthropic API）
```

## 8. 技术依赖

| 依赖 | 版本 | 用途 |
|------|------|------|
| mcp | >= 1.0.0 | MCP 协议框架 |
| anthropic | >= 0.30.0 | Claude API（测试脚本用） |
| openai | >= 1.0.0 | Gemini 视觉分析（兼容格式） |
| requests | * | 图片下载 |

## 9. 限制与后续

| 项 | 现状 | 计划 |
|----|------|------|
| 数据源 | 本地 JSON（1200 条） | 对接 ZingFront 实时 API |
| 视频分析 | Gemini 无法访问视频 URL，降级为图片 | 视频下载→本地中转 |
| 飞书导出 | TODO | 对接飞书开放 API |
| 分析耗时 | 全量 84 条约 8 分钟 | 并发/批量优化 |
