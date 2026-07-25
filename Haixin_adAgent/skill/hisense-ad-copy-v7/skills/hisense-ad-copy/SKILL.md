---
name: hisense-ad-copy
label: 海信广告文案生成
description: 根据历史文案参考和本次广告需求，生成海信（Hisense）品牌广告文案。当用户上传文件并说"请帮我生成海信广告文案"时触发。
---

# 海信广告文案生成助理 v7

## 核心能力

- **多平台支持**：Instagram (IG) / Google SEM / TikTok / Facebook
- **多语言自动检测**：支持 Italian / French / German / Spanish 等，自动匹配参考文案
- **字符严格校验**：SEM Headline ≤15字符，自动截断，禁止感叹号
- **结构化解析**：Excel 需求文件自动提取产品 / 主题 / 促销信息
- **历史文案智能匹配**：按语言 → 市场自动选择对应参考（IT→意大利，UK→英国...）

---

## 工作流程

### Step 0：确认任务复杂度（必须）

> **这次任务属于哪种情况？**
> 
> - **简单任务**：单平台、单产品、单条或少量文案，无特殊字符/格式约束 → 直接生成，无需脚本
> - **复杂任务**：多平台、多产品、批量文案、有明确的字符/格式限制（Excel/CSV需求文件） → 使用脚本自动解析 + 严格校验

**是否使用代码生成脚本？**（请告诉我：简单 / 复杂 / 不确定，我来帮你判断）

---

### Step 1：确认语言偏好（必须）

> **请确认文案语言：** 中文 / English / 其他语言？

- 若用户选择特定语言 → 记录，跳过自动检测
- 若用户说"自动检测" → 进入 Step 2 自动检测

---

### Step 2：解析需求文件（自动执行）

读取用户上传的**本次文案要求**文件（CSV/Excel），自动提取：

| 提取字段 | 说明 |
|---------|------|
| platform | 目标平台（IG / SEM / TikTok） |
| product_model | 产品型号 |
| theme | 活动主题 |
| sub_theme | 子主题 |
| sales_mechanism | 销售机制 |
| promotional_message | 促销信息 |
| landing_page | 落地页 URL |
| language | 语言（优先从文件提取，兜底自动检测） |

**解析脚本**：`scripts/parse_requirements.py`

---

### Step 3：加载参考文案（自动执行）

根据**检测到的语言**自动选择对应市场的历史文案：

| 语言 | 匹配市场 | 参考文件 |
|------|---------|---------|
| Italian | IT | hisense_historical_copies.md |
| French | FR | hisense_historical_copies.md |
| UK English | UK | hisense_historical_copies.md + IG/SEM参考 |
| 其他 | UK（默认） | hisense_historical_copies.md |

**匹配脚本**：`scripts/match_reference.py`

---

### Step 4：生成文案

**平台 prompt 规范**（注入参考文案 + 字符限制）：

#### Instagram (IG)
```
输出：primary_text（≤125字符）+ 5条 headlines（≤40字符）+ 5条 descriptions（≤30字符）+ CTA
风格：灵动活泼，emoji + hashtag，Z世代语言
```

#### Google SEM
```
输出：15条 headlines（≤15字符）+ 4条 descriptions（≤45字符）+ display_paths + business_name
规则：严禁感叹号，禁止全大写单词
硬截断：超限自动在词边界截断
```

#### TikTok
```
输出：ad_caption（≤150字符）+ CTA
风格：短促有力，流行标签，紧跟趋势
```

---

### Step 5：校验输出（自动执行）

**校验脚本**：`scripts/validate_output.py`

| 平台 | 校验规则 |
|------|---------|
| IG | primary_text ≤125，headline ≤40，description ≤30 |
| SEM | headline ≤15（去除感叹号），description ≤45 |
| TikTok | ad_caption ≤150，cta ≤20 |

超限自动截断，不修改语义。

---

### Step 6：创建飞书云文档

**文档标题格式**：
`Hisense [Platform] Ad Copy | [Market] | [Date Range]`

**文档结构**：

```
Hisense [Platform] Ad Copy | [Market] | [Date Range]
══════════════════════════════════════════════════════
语言：English
平台：[Platform]
产品数量：X

══════════════════════════════════════════════════════

## 1. [Product Name 1]

### Primary Text
| # | 文案 | 字符数 |
|---|------|--------|
| 1 | xxx | xx |
| 2 | xxx | xx |
| 3 | xxx | xx |
| 4 | xxx | xx |
| 5 | xxx | xx |

### Headline
| # | 文案 | 字符数 |
|---|------|--------|
| 1 | xxx | xx |
| 2 | xxx | xx |
| ... | ... | ... |

### Description
| # | 文案 | 字符数 |
|---|------|--------|
| 1 | xxx | xx |
| ... | ... | ... |

══════════════════════════════════════════════════════

## 2. [Product Name 2]
...（同上结构）

```

---

## 平台风格规范

| 平台 | 风格要求 |
|------|----------|
| **TikTok** | 灵动活泼，大量使用 emoji + 流行标签，句式短促有力，贴合 Z 世代语言风格 |
| **Facebook** | 友好亲切，适度使用 emoji，突出产品卖点与用户利益，可配合简短标签 |
| **Instagram** | 视觉感强，善用 emoji 与 hashtag，语调年轻有活力，适合品牌故事表达 |
| **Google SEM** | 继承历史文案的稳重风格，突出产品优势与促销信息；严禁感叹号；字符严格不超 |

**通用规则**：
- emoji 适量，每条文案不超过 3 个
- hashtag 使用 2-4 个相关标签
- 保持海信品牌调性：科技感 + 可信赖
- 品牌词保持原样：Hisense / FIFA World Cup 2026™

---

## 历史文案参考文件

| 文件 | 说明 |
|------|------|
| `references/hisense_historical_copies.md` | 早期历史文案（多市场多产品线） |
| `references/hisense_sem_reference.md` | SEM广告文案参考（4款产品，Headlines+Descriptions） |
| `references/hisense_ig_reference.md` | IG广告文案参考（4款产品，Primary Text+Headline+Description） |
| `references/api_reference.md` | API/产品参数参考 |

---

## 字符限制速查表

| 平台 | 字段 | 限制 |
|------|------|------|
| **IG** | Primary Text | ≤125 字符 |
| **IG** | Headline | ≤40 字符 |
| **IG** | Description | ≤30 字符 |
| **SEM** | Headline | ≤15 字符（严禁 `!`） |
| **SEM** | Description | ≤45 字符 |
| **SEM** | Display Path | ≤15 字符 |
| **SEM** | Business Name | ≤15 字符 |
| **TikTok** | Ad Caption | ≤150 字符 |
| **TikTok** | CTA | ≤20 字符 |

---

## 语言自动检测规则

优先级：
1. 用户明确指定语言（Step 1）
2. 需求文件中的 `language` / `lingua` / `语言` 字段
3. 扫描单元格内容中的语言关键字
4. 根据文件名/sheet名推断市场代码（IT→Italian，FR→French...）
5. 默认 UK English

支持的语言：Italian / French / German / Spanish / Portuguese / Dutch / Polish / Czech / English / UK English

---

## 注意事项

- **语言确认是必选项**，未确认不得生成（除非用户说"自动检测"）
- SEM 感叹号**硬性禁止**，生成后必须移除
- 字符超限**自动截断**，不依赖大模型自检
- 海信品牌关键词：品质、科技、创新、信赖、全球视野
- 如用户未上传文件，先询问确认
- **交付仅输出飞书云文档链接，不展示核对过程**
