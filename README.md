# BlueFocus AI 实习项目集

蓝色光标实习期间参与开发的 AI 产品项目合集，涵盖智能广告创编、数据分析报告自动化、Agent 自进化等方向。

## 项目概览

| 项目 | 描述 | 技术栈 |
|------|------|--------|
| [adk_claude_report](./adk_claude_report/) | 爆款创意中心智能报告助手 | ADK + Claude SDK + MCP Server |
| [keeta-competitor-report-DemoPlus](./keeta-competitor-report-DemoPlus/) | Keeta 中东竞品创意分析周报（完整版） | Python + LLM |
| [keeta-competitor-report-NEW](./keeta-competitor-report-NEW/) | Keeta 竞品报告（更新维度版） | Python + LLM |
| [evolver](./evolver/) | AI Agent 自进化引擎 | Node.js + Git + EvoMap |
| [Data_alart_skill](./Data_alart_skill/) | 智能数据监控告警（自然语言→代码） | Python Code Generation |
| [avp_agent_service](./avp_agent_service/) | AVP 多 Agent 服务框架 | ADK + FastAPI + Claude SDK |
| [Haixin_adAgent](./Haixin_adAgent/) | 海信广告文案批量生成 | LangGraph + OpenAI |
| [Media_Plan](./Media_Plan/) | 智能媒体计划生成 | ADK Skill + MCP |
| [Media_Ads](./Media_Ads/) | 多平台广告创建 Skills | ADK Skills + MCP |
| [Name-skill](./Name-skill/) | 广告命名规范 Skill | Python Tool |
| [test_GameVideo](./test_GameVideo/) | 游戏视频创意模板匹配 | LangGraph + Gemini |
| [report_new](./report_new/) | 广告数据分析 Agent | LangGraph + Gemini |
| [Ziduan_media](./Ziduan_media/) | 广告平台字段对齐 Agent | Python + LLM |

## 技术架构

项目主要基于以下技术栈构建：

- **Agent 框架**: Google ADK (Agent Development Kit)、LangGraph
- **LLM**: Claude (via Anthropic SDK)、Gemini 2.5、DeepSeek-V3、GPT-4o
- **协议**: MCP (Model Context Protocol) — Skill 以 MCP Server 形式暴露工具
- **部署**: FastAPI + Docker

### 核心设计模式

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Root Agent │────▶│  Sub-Agent   │────▶│  MCP Server │
│  (Gemini)   │     │  (Claude)    │     │  (Tools)    │
└─────────────┘     └──────────────┘     └─────────────┘
       │                                        │
       ▼                                        ▼
 需求收集/路由                            实际工具执行
```

## 重点项目介绍

### 1. 爆款创意中心智能报告助手 (adk_claude_report)

基于 1200 条真实广告素材数据，通过 ADK + Claude Agent 实现：
- 多维度素材筛选（平台/国家/语言/曝光量/时长）
- Gemini Vision 视觉分析（图片/视频创意解读）
- 结构化报告生成与迭代修改
- MCP 协议暴露工具，可接入任何支持 MCP 的框架

### 2. Keeta 竞品创意分析周报 (keeta-competitor-report)

自动化生成中东市场外卖应用竞品分析报告：
- 5章固定模板 + 16个 AI 标注维度
- 多渠道覆盖（Meta/Google/TikTok/IronSource）
- Markdown → Word 双格式输出

### 3. AI Agent 自进化引擎 (evolver)

让 AI Agent 能够自主分析运行时历史、发现失败/低效模式，并自动编写改进：
- GEP 协议（Genes, Capsules, Events）实现可审计进化
- 多策略支持（balanced/innovate/harden/repair-only 等）
- Git stash 安全回滚机制

### 4. 智能数据监控告警 (Data_alart_skill)

用户用自然语言描述监控需求，Agent 生成完整可执行的 Python 监控代码：
- 支持 22+ 广告指标（CPC/CPM/ROI/CTR 等）
- 多条件组合（同比变化/连续天数/标准差异常）
- 生成代码可直接 cron 调度运行

## 环境要求

- Python 3.10+
- Node.js 18+ (evolver)
- 相关 API Key（Claude / Gemini / OpenAI 兼容接口）

## 注意事项

- 公司内部数据（广告素材、客户信息、API 密钥）已脱敏或移除
- 部分项目为原型/MVP 阶段，代码仅供参考
- 训练脚本中的服务器路径需根据实际环境修改

## License

本仓库代码仅供学习参考，不可用于商业用途。
