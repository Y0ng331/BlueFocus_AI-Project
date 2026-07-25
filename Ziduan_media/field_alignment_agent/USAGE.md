# 使用指南

## 你的典型工作流

```
你手上有:
  1. 官方 API 文档链接 (如 https://business-api.tiktok.com/portal/docs/...)
  2. 本地业务字段文档 (如 需求表.docx 或 字段表.xlsx)

你想得到:
  → 一份对齐文档，标注必填性 + 联动逻辑 + 缺失字段
```

---

## 快速开始（3步）

### Step 1: 安装

```bash
cd "D:\Math毕设\BlueFocus\Ziduan_media\field_alignment_agent"
pip install -r requirements.txt
playwright install chromium
```

> 如果 playwright 安装慢，可以跳过，使用离线模式（见下方）

### Step 2: 设置 API Key

```bash
set ANTHROPIC_API_KEY=sk-ant-your-key-here
```

### Step 3: 运行

```bash
# 最常用: 提供官方API链接 + 业务字段文档
python main.py -p tiktok \
  -u "https://business-api.tiktok.com/portal/docs/api-reference/v1.3" \
  -b "你的业务字段文档.docx"
```

---

## 场景化用法

### 场景 A：有官方API链接 + 有业务docx文档（最常见）

```bash
# 单个链接（所有层级共用一个文档页面）
python main.py -p tiktok \
  -u "https://business-api.tiktok.com/portal/docs/api-reference/v1.3" \
  -b "../AdsWin X 1.0.2 (4).docx"

# 每个层级指定不同的 API 文档链接
python main.py -p tiktok \
  -u campaign="https://business-api.tiktok.com/portal/docs/api-reference/v1.3#tag/Campaign/operation/campaign_create" \
     adgroup="https://business-api.tiktok.com/portal/docs/api-reference/v1.3#tag/Ad-Group/operation/adgroup_create" \
     ad="https://business-api.tiktok.com/portal/docs/api-reference/v1.3#tag/Ad/operation/ad_create" \
  -b "../AdsWin X 1.0.2 (4).docx"
```

### 场景 B：不提供 -u（使用 config.yaml 中预配置的 URL）

如果你把常用的 API URL 已经配好了 config.yaml，可以省略 -u：

```bash
python main.py -p tiktok -b "../AdsWin X 1.0.2 (4).docx"
```

### 场景 B：官方文档打不开/需要登录（离线模式）

1. 手动在浏览器中打开 API 文档
2. 全选页面内容 → 复制 → 粘贴到 .txt 文件
3. 运行：

```bash
# 保存到 api_docs 文件夹
mkdir api_docs
# 手动保存 campaign 文档到 api_docs/tt_campaign.txt
# 手动保存 adgroup 文档到 api_docs/tt_adgroup.txt
# 手动保存 ad 文档到 api_docs/tt_ad.txt

python main.py -p tiktok \
  --local-doc campaign=api_docs/tt_campaign.txt adgroup=api_docs/tt_adgroup.txt ad=api_docs/tt_ad.txt \
  --business-doc "你的需求文档.docx"
```

### 场景 C：业务字段在 Excel 表格中

```bash
python main.py -p tiktok -b "字段需求表.xlsx"
```

### 场景 D：只对齐某一个层级

```bash
# 只看 Ad Group 层
python main.py -p tiktok -l adgroup -b "需求.docx"
```

### 场景 E：不用 AI 提取业务字段（已在 config.yaml 中手动配置）

编辑 `config.yaml` 中的 `business_fields` 部分，然后：

```bash
python main.py -p tiktok
```

---

## 输入说明

| 输入 | 怎么提供 | 格式要求 |
|------|----------|----------|
| 官方 API 文档 | 自动从 URL 抓取 / 手动保存 .txt | 包含字段表格的页面内容 |
| 业务字段文档 | `--business-doc` 参数 | .docx / .xlsx / .csv 均可 |
| 平台选择 | `--platform` 参数 | tiktok / google_ads |
| 层级选择 | `--levels` 参数 | campaign,adgroup,ad |

---

## 输出说明

运行完成后在 `output/` 文件夹下生成：

```
output/
├── tiktok_field_alignment_20250509_143022.docx   ← 给人看的文档
└── tiktok_field_alignment_20250509_143022.json   ← 给程序用的数据
```

**docx 文档内容：**
- 每个层级一张字段表（字段名 / API字段 / 类型 / 必填 / 枚举值 / 说明）
- 联动规则表（哪些字段会互相影响）
- 缺失字段警告（官方必填但你的业务文档里没提到的）

---

## 常见问题

### Q: playwright 装不上怎么办？
用离线模式。手动复制 API 文档内容到 .txt 文件，用 `--local-doc` 指定。

### Q: 输出不准确怎么办？
1. 检查抓取的文档内容是否完整（查看 `.cache/` 目录下的缓存文件）
2. 用 `--no-cache` 重新抓取
3. 如果官方文档是 SPA 页面渲染不完全，改用离线模式

### Q: 想加新平台（如 Meta Ads）怎么办？
编辑 `config.yaml`，在 `platforms` 下新增配置即可，无需改代码。

### Q: API Key 从哪获取？
Anthropic Console: https://console.anthropic.com/settings/keys

---

## 完整参数一览

```
python main.py --help

参数:
  -p, --platform       平台 (tiktok/google_ads)        默认: tiktok
  -l, --levels         层级，逗号分隔                    默认: campaign,adgroup,ad
  -u, --api-url        官方API文档链接 ⭐               默认: 用config.yaml中的URL
                       格式: 直接传URL 或 level=url
  -b, --business-doc   业务字段文档路径 (.docx/.xlsx) ⭐ 默认: 用config.yaml中的字段
  -c, --config         配置文件路径                      默认: ./config.yaml
  -o, --output         输出路径                          默认: 自动生成
  --local-doc          本地API文档 (level=path格式)      默认: 在线抓取
  --no-cache           强制重新抓取，不用缓存             默认: 使用缓存
```

⭐ = 最常用的两个参数
