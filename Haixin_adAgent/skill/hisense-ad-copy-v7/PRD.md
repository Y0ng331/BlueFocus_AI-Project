# 海信广告文案生成 Skill — PRD

## 1. 产品概述

基于 Claude Code Skill 构建的广告文案自动生成系统。用户上传历史文案参考 + 新投放需求 Excel，由 LLM 在 Skill 编排下批量输出符合各平台规范的广告文案，最终交付飞书云文档。

## 2. 目标用户

蓝色光标媒介投放团队，负责海信海外市场数字广告投放。

## 3. 输入 / 输出

| 项目 | 说明 |
|------|------|
| **输入 1** | 过往文案参考 Excel（多市场、多产品的历史广告文案） |
| **输入 2** | 新投放需求 Excel（含 IG / Google-SEM / TikTok 等 Sheet） |
| **输出** | 飞书云文档（主交付物）+ 对话内结构化文案展示 |

### 输出规格

| 平台 | 每产品输出 | 字段与字符限制 |
|------|-----------|---------------|
| Instagram | 1 条 primary_text + 5 headlines + 5 descriptions + CTA | primary_text ≤125, headline ≤40, description ≤30 |
| Google SEM | 7–15 headlines + 4 descriptions + display_paths + business_name | headline ≤15（禁感叹号）, description ≤45 |
| TikTok | ad_caption + CTA | ad_caption ≤150, cta ≤20 |

## 4. 系统架构

与代码版本的 LangGraph 7 节点 StateGraph 不同，Skill 版本将编排逻辑交给 SKILL.md 中的自然语言指令，由 LLM 按步骤执行，辅以 Python 脚本处理确定性任务：

```
SKILL.md（6 步工作流，LLM 顺序执行）

Step 0: 确认任务复杂度（简单/复杂）
Step 1: 确认语言偏好
Step 2: 解析需求文件 ← scripts/parse_requirements.py
Step 3: 加载参考文案 ← scripts/match_reference.py + references/*.md
Step 4: LLM 生成文案（按平台 prompt 规范）
Step 5: 校验输出    ← scripts/validate_output.py
Step 6: 创建飞书云文档
```

## 5. 与代码版本的关键差异

| 维度 | 代码版本（LangGraph） | Skill 版本 |
|------|---------------------|-----------|
| **编排方式** | StateGraph 代码定义节点与边 | SKILL.md 自然语言指令 + LLM 自主执行 |
| **并行生成** | 三平台并行（Fan-out/Fan-in） | 顺序生成（依赖 LLM 逐步执行） |
| **LLM 调用** | langchain_openai → 蓝标中继 API | Claude 原生能力（Skill 宿主模型） |
| **review + fix** | 独立节点，条件循环修复 | 合并到 Step 5 校验脚本，硬截断即修复 |
| **参考文案存储** | 运行时从 Excel 解析 | 预处理为 Markdown 文件（references/） |
| **输出方式** | 本地 Excel + 飞书电子表格 | 飞书云文档（Markdown 表格格式） |
| **多语言检测** | 代码内简单映射 | 脚本支持多优先级检测链（字段→内容→文件名→默认） |
| **平台覆盖** | IG / Google-SEM / TikTok | IG / Google-SEM / TikTok / Facebook |
| **交互性** | 命令行一次性运行 | 对话式，Step 0–1 与用户确认后再执行 |

## 6. 模块说明

### 6.1 SKILL.md（核心编排）
定义完整工作流、平台 prompt 规范、风格指南、字符限制速查表。是 Skill 的"大脑"，替代了代码版本中 LangGraph 的节点定义与 Prompt 模板。

### 6.2 scripts/parse_requirements.py
解析需求 Excel，提取各平台产品配置 + 自动检测目标语言。对应代码版本的 `load_data` 节点。

### 6.3 scripts/match_reference.py
按语言→市场代码映射，自动匹配历史参考文案并构建 LLM 上下文。对应代码版本中 `generate_*` 节点内的参考文案加载逻辑。

### 6.4 scripts/validate_output.py
字符硬截断 + 格式校验 + 问题报告生成。合并了代码版本的 `review` 和 `fix` 两个节点的功能。

### 6.5 references/（静态参考文案）
将历史文案预处理为 Markdown 格式，按平台拆分（IG / SEM / 通用历史文案），供 LLM 直接读取。代码版本中这部分是运行时从 Excel 动态解析的。

## 7. 技术栈

| 组件 | 技术 |
|------|------|
| 编排框架 | Claude Code Skill（SKILL.md） |
| LLM | Claude（Skill 宿主模型） |
| 数据处理脚本 | Python（pandas, openpyxl） |
| 输出交付 | 飞书云文档 |

## 8. 运行方式

在 Claude Code 对话中触发：

> 用户：请帮我生成海信广告文案（附上需求 Excel）

Skill 自动激活，按 Step 0→6 顺序与用户交互并完成生成。
