---
name: media-plan
description: 智能媒体计划生成 — 基于账户结构数据和行业基准，生成灵活维度的媒体投放计划
author: BlueFocus
---

# 智能媒体计划 Skill

## 概述

本 Skill 根据用户投放需求，查询历史账户结构数据和行业基准数据，由 AI 分析后生成结构化媒体投放计划。
输出格式随用户指定维度灵活调整，不限于固定表格结构。

## 执行流程

### Step 1：确认需求完整性

确保以下必填字段已收集完毕：
- `purpose`: 品牌推广(branding) 或 效果投放(performance)
- `category`: 行业类目（E-commerce / Game / APP）
- `media_list`: 投放媒体平台列表（Google / TikTok / Meta / Snapchat）
- `country_codes`: 投放国家列表（ISO 2字母代码）
- `start_time`: 投放开始时间。支持多种格式：
  - 精确日期：2026-03-15
  - 月份：2026-03（等同于该月第一天）
  - 自然语言：需解析为具体日期（如"Q3"→"2026-07-01"，"下半年"→"2026-07-01"）
- `end_time`: 投放结束时间（格式同上）
- `total_budget`: 总预算（数字，单位为货币）
- `kpi_field`: 核心KPI指标（cpc/cpa/cpi/roas/ctr/cpm）

可选字段（影响策略建议和输出结构）：
- `kpi_per_phase`: 按阶段指定不同KPI。key为阶段名，value为该阶段的kpi字段。如 {"Testing Phase": "cpc", "Scaling Phase": "cpi", "Sprint Phase": "roas"}
- `custom_phases`: 用户自定义阶段划分。每项包含 name/months/budget_ratio。如用户说"测试1个月15%，放量3个月55%，冲刺2个月30%"。若未提供则系统按投放时长自动划分。
- `app_name`: App名称或ID
- `mmp`: 归因平台（AppsFlyer / Adjust / Singular / Branch / Kochava）
- `optimization_goal`: 优化目标（INSTALL / PURCHASE / ROAS / RETENTION / EVENT）
- `event_name`: 优化事件名（如 purchase、level_complete、add_to_cart）
- `creative_direction`: 素材/创意方向描述
- `ad_account_ids`: 广告账户ID列表
- `custom_dimensions`: 用户额外指定的拆分维度，如人群、产品线、场景等

若缺少必填字段，返回缺失字段列表，让 Agent 向用户追问。

### Step 2：查询账户结构数据

调用 `query_account_structure` 工具：
- 传入: country_codes, media_list, category, purpose
- 返回: 该条件下 TOP 账户的历史投放数据（各媒体各广告类型的消耗比例、绩效指标）

该数据用于了解市场中的"最佳实践"预算分配方式。

### Step 3：查询行业基准

调用 `query_benchmark` 工具：
- 传入: country_codes, media_list, category, kpi_field
- 若用户指定了 `kpi_per_phase`（多个阶段用不同KPI），需分别查询每种KPI的benchmark
- 返回: 对应维度组合的行业平均 KPI 指标

该数据用于预估各渠道/广告类型的预期绩效。

### Step 4：生成媒体计划

调用 `generate_media_plan` 工具：
- 传入: 完整需求 requirements + 查询到的 account_data + benchmark_data
- 返回: 预算分配方案 + 预期绩效 + 渲染指引

**关键规则**：
- 默认维度层级：国家 > 阶段 > 广告类型
- 若有多个媒体，维度为：国家 > 阶段 > 媒体 > 广告类型
- 若用户指定了 `custom_dimensions`，在默认维度基础上追加
- 阶段划分优先使用用户的 `custom_phases`，否则系统按时长自动划分
- 每个阶段可以有不同的KPI（通过 `kpi_per_phase` 指定）
- 业务字段（app_name/mmp/optimization_goal/event_name/creative_direction）不影响预算数值计算，但会影响策略文案
- 输出为 Markdown 表格，列由维度和指标组成
- 每个维度值对应明确的预算数额和占比

### Step 5：输出与展示

将生成的媒体计划以以下结构输出：
1. **计划概览**：总预算、投放周期、核心KPI、目标市场、App信息（若有）
2. **专家分析**：为什么这样分配（决策逻辑，结合数据说明）
3. **详细分配表**：按维度层级展开的 Markdown 表格，每个阶段标注该阶段的KPI及预期值
4. **预期效果**：基于 benchmark 的绩效估算
5. **执行建议**：归因设置、素材方向、账户分配等（基于业务字段）

### Step 6：迭代修改

用户可随时提出修改需求，例如：
- 调整某个媒体/国家/阶段的预算比例
- 修改阶段划分（增减阶段、调整时长）
- 切换某阶段的KPI
- 增加新的拆分维度
- 删除某个维度
- 整体缩放预算
- 更换优化目标或素材方向

每次修改重新调用 `generate_media_plan`，传入更新后的 requirements。

## 输出规范

- 金额保留整数，比例保留1位小数（如 40.0%）
- 表格使用 Markdown 格式
- 语言跟随用户（中文/英文）
- 自定义维度若无历史数据支撑，标注"基于经验分配"
- 每个阶段的表格列可以不同（因KPI不同），清晰标注各阶段KPI名称和预期值
- 若用户提供了业务字段，在策略说明中融入对应建议（归因窗口、素材方向、账户规划等）

## 注意

- 如用户需求明确（一句话包含所有必要信息），直接执行全流程，不要逐一追问
- 如缺少关键字段，简洁追问（一次最多问2-3个字段）
- 用户修改需求时，只重新生成被影响的部分
- 自定义阶段的 months 之和应等于投放总月数，budget_ratio 之和应等于1.0；系统会自动校正不一致的情况
