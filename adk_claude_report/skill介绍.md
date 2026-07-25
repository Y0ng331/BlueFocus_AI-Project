# Skills 介绍

> Skill = MCP 工具。业务视角叫 "skill"，技术上通过 MCP 协议暴露给 Claude Code CLI。

---

## 1. pull_materials — 拉取素材

**功能**：根据用户确认的表单条件从素材库查询数据。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| source_type | string | 素材来源：inner/ecommerce/game/tool |
| filters | object | 筛选条件（time_range, category, platform 等） |
| limit | number | 返回数量，默认 20 |

**输出**：素材列表（标题、播放量、点赞数、标签等）

**工作流中的位置**：表单确认后第一个被调用的工具。返回结果后 Claude 会生成**素材摘要/预览**让用户确认是否是想要的素材，用户确认后才进入分析阶段。

**状态**：Mock（TODO 对接真实素材 API）

---

## 2. preview_materials — 素材预览

**功能**：生成素材摘要/预览，供用户确认是否为目标素材。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| materials | array | pull_materials 返回的素材列表 |
| summary_style | string | 摘要风格：brief/detailed/table |
| top_n | integer | 展示前 N 条素材详情，默认 5 |

**输出**：总体概览（总数、平均播放量、热门标签）+ 逐条预览

**工作流中的位置**：pull_materials 之后，用户确认之前。

**状态**：Mock

---

## 3. analyze_materials — 素材视觉分析（NEW）

**功能**：对素材内容进行 AI 视觉分析（视频/图片），提取创意标签、画面风格、营销卖点等结构化数据。这是将原始视觉素材转化为可量化分析数据的核心 skill。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| materials | array | 用户确认后的素材列表 |
| analysis_dimensions | array | 分析维度：创意标签/画面风格/营销卖点/内容结构/情感基调 |
| detail_level | string | 分析详细程度：brief/standard/detailed |

**输出**：
- 逐条素材的结构化分析结果：
  - `creative_tags` — 创意标签及主要创意类型
  - `visual_style` — 画面风格、色调
  - `selling_points` — 营销卖点、CTA 类型
  - `content_structure` — 内容结构（hook→展示→转化）
  - `emotion_tone` — 情感基调
  - `hook_seconds` — 前几秒吸引点
- 汇总分析：主导风格、共性卖点、平均 hook 时间、结构模式

**核心价值**：这是替代原多 agent 架构中视频分析 agent 的关键 skill。原来需要独立的视频分析 agent + 图片分析 agent 各自处理，现在统一为一个 skill，由 Claude 自主决定分析维度和深度。

**工作流中的位置**：用户确认素材后、生成报告前。分析结果作为 generate_report 的输入数据源。

**状态**：Mock（TODO 对接真实视觉 AI 分析 API，如视频转文字、关键帧提取、图片识别等）

---

## 4. generate_report — 生成报告

**功能**：基于素材分析结果，生成结构化分析报告。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| report_type | string | 报告类型：爆款分析/竞品对比/趋势洞察/效果复盘 |
| materials_summary | string | 素材分析数据摘要 |
| focus_dimensions | array | 用户关注的分析维度 |

**输出**：结构化报告，包含：
- 数据概览
- 表现分析
- 关键洞察
- 优化建议
- 结论

Claude 会根据报告类型和 analyze_materials 的结构化数据调整内容侧重。

**状态**：Mock

---

## 5. modify_report — 修改报告

**功能**：根据用户反馈对报告进行迭代修改。支持多轮调用。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| action | string | 操作类型（见下方） |
| section_title | string | 目标章节标题（部分操作需要） |
| new_content | string | 新内容 |

**支持的操作**：
| action | 说明 |
|--------|------|
| `modify_section` | 修改某章节的内容 |
| `add_section` | 新增一个章节 |
| `remove_section` | 删除一个章节 |
| `update_conclusion` | 更新报告结论 |

**输出**：修改确认 + 新版本号（每次修改 version+1）

**核心价值**：这是解决原有痛点的关键 skill — 支持用户在报告生成后持续对话式修改，不限轮次。

**状态**：Mock

---

## 6. export_report — 导出报告

**功能**：将最终报告导出为指定格式。

**输入参数**：
| 参数 | 类型 | 说明 |
|------|------|------|
| format | string | 导出格式：markdown / json / feishu_doc |

**输出**：
| 格式 | 返回内容 |
|------|----------|
| `markdown` | Markdown 文本内容 |
| `json` | JSON 结构化数据 |
| `feishu_doc` | 飞书云文档链接（TODO 对接飞书开放 API） |

**状态**：Mock（`feishu_doc` 格式待对接飞书开放平台 API）

---

## 工作流总览

```
pull_materials → preview_materials → [用户确认素材] → analyze_materials → generate_report → [用户确认/修改] → modify_report (可多轮) → export_report
```

Claude agent 在整个执行过程中可以：
- 反复调用 `modify_report` 进行多轮修改
- 重新调用 `pull_materials` 拉取不同条件的素材
- 根据用户反馈灵活组合工具调用顺序
- 自主决定 `analyze_materials` 的分析维度和深度