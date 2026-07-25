# 海信广告文案生成 Skill — PRD v2

## 1. 产品概述

基于 Claude Code Skill 构建的广告文案自动生成系统。用户上传投放需求 Excel，Skill 自动解析产品信息、匹配历史参考文案、按平台规范批量生成广告文案，最终交付飞书云文档。

## 2. 目标用户

蓝色光标媒介投放团队，负责海信海外市场数字广告投放。

## 3. 输入 / 输出

| 项目 | 说明 |
|------|------|
| **输入** | 新投放需求 Excel（含 IG / Google-SEM / TikTok 等 Sheet，定义产品、受众、主题、促销等） |
| **输出** | 飞书云文档（按平台分区，含字符数标注） |

### 输出规格

| 平台 | 每产品输出 | 字符限制 |
|------|-----------|---------|
| Instagram | 1 primary_text + 5 headlines + 5 descriptions + CTA | primary_text ≤125, headline ≤40, description ≤30 |
| Google SEM | 7–15 headlines + 4 descriptions + display_paths + business_name | headline ≤15（禁感叹号）, description ≤45 |
| TikTok | ad_caption + CTA | ad_caption ≤150, cta ≤20 |
| Facebook | 同 IG 结构 | 同 IG |

## 4. 工作流程

```
Step 0  确认任务复杂度（简单 / 复杂）
Step 1  确认语言偏好
Step 2  解析需求文件        ← parse_requirements.py
Step 3  加载历史参考文案     ← match_reference.py + references/
Step 4  按平台 Prompt 规范生成文案
Step 5  字符校验 + 自动截断  ← validate_output.py
Step 6  输出飞书云文档
```

## 5. 核心模块

### 5.1 SKILL.md（编排层）

Skill 的核心入口，以自然语言定义完整工作流、各平台 Prompt 规范、风格指南和字符限制速查表。LLM 按步骤顺序执行，在 Step 0–1 与用户确认后再进入自动流程。

### 5.2 parse_requirements.py（需求解析）

- 解析需求 Excel 中 IG / Google-SEM / TikTok 各 Sheet，提取产品型号、主题、促销信息、落地页等字段
- 解析 Copy 模板 Sheet（FBIG Copy / SEM Copy / Tiktok Copy），提取产品列表与字段行映射
- 多优先级语言自动检测：用户指定 → Excel 字段 → 单元格内容扫描 → 文件名/Sheet名推断 → 默认 UK English

### 5.3 match_reference.py（参考文案匹配）

- 按语言→市场代码映射（Italian→IT, French→FR 等），自动选择对应市场的历史参考文案
- 回退链：目标市场 → UK → US → 任意可用市场
- 支持按平台精简参考上下文（IG/TikTok 侧重 Display 文案，SEM 侧重 Callout）

### 5.4 validate_output.py（校验层）

- 硬截断：超限文案在词边界智能截断，不破坏语义
- SEM 专项：自动移除感叹号
- 问题报告：生成字符超限汇总供人工参考
- 支持单条校验（validate_copies）和批量校验（validate_batch）

### 5.5 references/（静态参考文案）

| 文件 | 内容 |
|------|------|
| hisense_historical_copies.md | 多市场多产品线历史文案 |
| hisense_ig_reference.md | IG 平台文案参考（4 款产品） |
| hisense_sem_reference.md | SEM 平台文案参考（4 款产品） |

## 6. 平台风格规范

| 平台 | 风格 |
|------|------|
| Instagram | 视觉感强，emoji + hashtag，年轻有活力 |
| Google SEM | 稳重专业，突出产品优势与促销，严禁感叹号 |
| TikTok | 短促有力，流行标签，Z 世代语言 |
| Facebook | 友好亲切，适度 emoji，突出用户利益 |

通用规则：emoji ≤3/条，hashtag 2–4 个，品牌词保持原样（Hisense / FIFA World Cup 2026™）。

## 7. 技术栈

| 组件 | 技术 |
|------|------|
| 编排框架 | Claude Code Skill（SKILL.md） |
| LLM | Claude（Skill 宿主模型） |
| 数据处理 | Python（pandas, openpyxl） |
| 输出交付 | 飞书云文档 |

## 8. 运行方式

在 Claude Code 对话中触发：

> 用户：请帮我生成海信广告文案（附上需求 Excel）

Skill 自动激活，经 Step 0–1 与用户交互确认后，自动完成解析→生成→校验→交付全流程。
