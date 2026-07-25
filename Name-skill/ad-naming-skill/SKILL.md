---
name: ad-naming
description: 广告命名助手 — 解析素材文件名，按客户规范生成 Campaign/Ad Group/Ad 三级命名
author: BlueFocus
tool: naming_tool.py
---

# 广告命名助手

## 概述

将设计师素材文件名自动解析，结合投放参数，按客户命名规范生成 Campaign / Ad Group / Ad 三级命名。

**新客户接入 = 在 `clients/` 目录下放一个 Excel 文件，无需改代码。**

---

## 文件结构

```
ad-naming-skill/
├── SKILL.md                ← 本文件（Agent 操作手册）
├── naming_tool.py          ← 通用命名引擎（动态读取 Excel 规范）
├── 素材命名新规则.xlsx      ← 设计师文件命名规则（输入格式定义）
└── clients/                ← 客户命名规范目录
    ├── lazada-广告命名规范.xlsx
    └── (新客户直接加 Excel)
```

### 文件关系

| 文件 | 角色 | 说明 |
|------|------|------|
| `素材命名新规则.xlsx` | **输入规则** | 设计师文件名的字段顺序和含义，用于解析 |
| `clients/*.xlsx` | **输出规则** | 各客户的 Campaign/Ad Group/Ad 命名规范 |
| `naming_tool.py` | **通用引擎** | 读取 Excel → 解析文件名 → 拼接命名 → 导出 |

---

## CLI 用法

```bash
# 查看可用客户
python naming_tool.py list

# 解析文件名
python naming_tool.py parse "i-xxx_time_TH_BAU_...mp4"

# 查看客户模板（需要用户补充哪些字段）
python naming_tool.py template lazada

# 生成命名
python naming_tool.py generate lazada '{"语言":"TH","人群":"Broad",...}' '["文件名.mp4"]'

# 导出 Excel
python naming_tool.py export '[{...结果JSON...}]'
```

---

## 执行流程

### Step 1：接收素材文件名

用户粘贴一个或多个文件名（换行分隔）。

- 有文件名 → 进入 Step 2
- 没有 → 询问用户提供

### Step 2：解析文件名

```bash
python naming_tool.py parse "文件名1" "文件名2"
```

展示解析结果表格让用户确认。

### Step 3：确认客户

```bash
python naming_tool.py list
```

询问用户选择客户。

### Step 4：查看需补充字段

```bash
python naming_tool.py template <client>
```

列出需要用户提供的投放字段（含枚举值参考）。

### Step 5：收集参数 & 生成命名

用户提供完字段后：

```bash
python naming_tool.py generate <client> '<params_json>' '<filenames_json>'
```

展示生成结果。

### Step 6：导出 Excel

用户确认后：

```bash
python naming_tool.py export '<results_json>'
```

---

## 新客户接入指南

在 `clients/` 下新建 Excel 文件，确保包含以下列（列名可有差异，工具会模糊匹配）：

| 必须列 | 含义 |
|--------|------|
| 层级 | campaign / ad group / ad |
| 字段 | 字段名称 |
| 和下一字段分隔符 | 字段间的连接符（`_`、`&`、`-`、`无`） |

| 推荐列 | 含义 |
|--------|------|
| 字段类型 | 素材信息 / 优化输入 / 固定值 |
| 素材命名生成表对应字段名 | 对应素材文件名中的哪个字段 |
| 枚举值 | 可选值范围 |
| 字段说明 | 字段用途描述 |
| 是否必填 | true/false |
| 举例 | 示例值 |

工具会自动识别列结构并加载规则。
