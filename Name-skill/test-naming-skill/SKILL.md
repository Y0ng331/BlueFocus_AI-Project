---
name: test-naming
description: 广告命名助手（测试版）— 解析素材文件名，按客户规范生成 Campaign/Ad Group/Ad 三级命名
author: BlueFocus
tool: naming_tool.py
---

# 广告命名助手（测试版）

## 概述

将设计师素材文件名自动解析，结合投放参数，按客户命名规范生成 Campaign / Ad Group / Ad 三级命名。

**新客户接入 = 在 `clients/` 目录下放一个 Excel 文件，无需改代码。**

---

## 文件结构

```
test-naming-skill/
├── SKILL.md                    ← 本文件（Agent 操作手册）
├── naming_tool.py              ← 通用命名引擎（动态读取 Excel 规范）
├── 素材命名规则.xlsx            ← 设计师文件命名规则（输入格式定义）
├── generate_excels.py          ← Excel 生成脚本（可删除）
└── clients/                    ← 客户命名规范目录
    └── test-广告命名规范.xlsx
```

### 文件关系

| 文件 | 角色 | 说明 |
|------|------|------|
| `素材命名规则.xlsx` | **输入规则** | 设计师文件名的字段顺序和含义，用于解析 |
| `clients/*.xlsx` | **输出规则** | 各客户的 Campaign/Ad Group/Ad 命名规范 |
| `naming_tool.py` | **通用引擎** | 读取 Excel → 解析文件名 → 拼接命名 → 导出 |

---

## 素材文件名格式

分隔规则：`__`（双下划线）分区域，`_`（单下划线）分字段。

```
区域1（14字段）__区域2（2字段）__区域3（3字段）__
```

示例：
```
i-2670987352_time_TH_BAU_agency_爆款衍生_hookhigh_BA_DTPL_nonshot_douyin_ELHA_电动剃须刀_BlueXXX__V5619_S__AIHook-Pain_SKU-BD_HotSong__
```

---

## CLI 用法

```bash
# 查看可用客户
python naming_tool.py list

# 解析文件名
python naming_tool.py parse "i-2670987352_time_TH_BAU_agency_爆款衍生_hookhigh_BA_DTPL_nonshot_douyin_ELHA_电动剃须刀_BlueXXX__V5619_S__AIHook-Pain_SKU-BD_HotSong__"

# 查看客户模板（需要用户补充哪些字段）
python naming_tool.py template test

# 生成命名
python naming_tool.py generate test '{"语言":"TH","人群":"Broad","出价方式":"tCPA","创建时间":"20260709","创建人":"Agency-Blue","自定义标签":"测试批次1"}' '["i-2670987352_time_TH_BAU_agency_爆款衍生_hookhigh_BA_DTPL_nonshot_douyin_ELHA_电动剃须刀_BlueXXX__V5619_S__AIHook-Pain_SKU-BD_HotSong__"]'

# 导出 Excel
python naming_tool.py export '[{"original_filename":"xxx","campaign_name":"...","ad_group_name":"...","ad_name":"..."}]'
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

在 `clients/` 下新建 Excel 文件，确保包含以下列：

| 必须列 | 含义 |
|--------|------|
| 项目 | 客户/项目名称 |
| 层级 | campaign / ad group / ad |
| 字段 | 字段名称 |
| 字段类型 | 素材信息 / 优化输入 / 固定值 |
| 和下一个字段的分隔符 | `_`、`&`、`-`、`无` 等 |

| 推荐列 | 含义 |
|--------|------|
| 素材命名生成表对应字段名 | 对应素材文件名中的哪个字段（中文） |
| 枚举值 | 可选值范围 |
| 字段说明 | 字段用途描述 |
| 举例 | 示例值 |

工具会自动识别列结构并加载规则。
