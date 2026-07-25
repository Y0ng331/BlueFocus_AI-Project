---
name: avp_skill_creator
description: 创建自定义心影平台业务技能包 — 从需求分析到发布上线
---

# AVP Skill Creator

帮助用户创建符合心影平台规范的自定义业务技能包（skill）。创建的 skill 供 Claude Agent 执行 SaaS 平台的 Agentic 业务流程。

> **!! 重要 !!**
>
> 1. 本技能以 wildcard 模式运行（api.json = ["*"]），所有已注册 API 均可调用
> 2. 创建的 skill 不会创建新 API — 只从平台已有 API 中选择组合
> 3. 生成的 SKILL.md 是给 Claude Agent 读取并执行的操作手册，必须清晰、无歧义
> 4. **生成前必须 Read `knowledge/skill_spec.md`**，严格遵循编写规范

## 流程概览

```
sub_skill_01_explore   — 需求分析 + API 浏览筛选
  └→ sub_skill_02_design  — 设计结构 + 数据流 + 异步策略
       └→ sub_skill_03_generate — 按规范生成文件到 workspace
            └→ sub_skill_04_test  — 激活测试 + API 验证
                 └→ sub_skill_05_publish — 发布到宿主机
```

## 核心工具

| 工具 | 用途 |
|---|---|
| `list_api_categories` | 浏览 API 分类列表 |
| `browse_apis` | 按分类查看可用 API 详情 |
| `blue_query_api_docs` | 查询 API schema（生成 SKILL.md 时的参数参考） |
| `blue_exec_api` | 测试 API 调用（wildcard 模式） |
| `publish_skill` | 发布 skill 到宿主机持久目录 |
| `ask_user_interact` | 收集用户需求、确认设计方案 |
| `Write` | 将 skill 文件写入 workspace |
| `activate_skill` | 激活 workspace 中的 skill 进行测试 |

## 子技能索引

| 子技能 | 职责 | 产出 |
|---|---|---|
| `sub_skill_01_explore` | 需求分析 + API 分类浏览 + 候选筛选 | 候选 API 列表 + 流程草案 |
| `sub_skill_02_design` | 设计结构 + 数据流 + 异步策略 | 用户确认的设计方案 |
| `sub_skill_03_generate` | 按规范生成全套 skill 文件 | workspace 中的完整 skill 目录 |
| `sub_skill_04_test` | 激活新 skill 并验证 API 流程 | 测试通过 + 修复记录 |
| `sub_skill_05_publish` | 发布到宿主机并验证可发现性 | skill 上线可用 |

## 生成质量标准

创建的 skill 必须满足以下质量标准（参考 `nana-short-video-mix` 作为标杆）：

1. **Claude 可直接执行** — SKILL.md 是操作手册，Claude 读取后无需额外解释即可按步骤执行
2. **无歧义** — 每个参数的来源、每个条件的判断都有明确说明
3. **无误导** — 不使用 session.state、Python 伪代码、编程术语等可能误导 AI 的表述
4. **异步策略合理** — 动态轮询参数有计算规则，delay_minutes 避免无效查询
5. **有示例** — 关键 API 提供请求/响应 JSON 示例
6. **表单规范** — ask_user_interact 用 YAML 声明式格式描述
