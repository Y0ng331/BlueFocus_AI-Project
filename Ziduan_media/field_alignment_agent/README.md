# 字段对齐 Agent (Field Alignment Agent)

自动化广告平台 API 字段对齐工具，替代人工查阅 API 文档 + Claude 对话的流程。

## 功能

- 自动抓取官方 API 文档（支持 SPA 页面）
- 调用 Claude 分析字段必填性、枚举值、联动逻辑
- 与业务字段列表自动对比，标注缺失字段
- 输出格式化 .docx 文档（与 AdsWin X 格式一致）
- 支持本地文档离线模式

## 安装

```bash
cd field_alignment_agent
pip install -r requirements.txt

# 如需在线抓取 SPA 页面，安装 Playwright 浏览器
playwright install chromium
```

## 配置

1. 设置 API Key:
```bash
# Windows
set ANTHROPIC_API_KEY=sk-ant-your-key-here

# Linux/Mac
export ANTHROPIC_API_KEY=sk-ant-your-key-here
```

2. 编辑 `config.yaml`:
   - 修改 `business_fields` 为你的业务实际使用字段
   - 按需添加新平台配置

## 使用方法

### 基础用法 - 全量对齐 TikTok 字段
```bash
python main.py --platform tiktok --levels campaign,adgroup,ad
```

### 指定单个层级
```bash
python main.py -p tiktok -l campaign
```

### 使用本地文档（离线模式）
```bash
# 先手动将 API 文档内容保存为 .txt 文件
python main.py -p tiktok -l campaign --local-doc campaign=./api_docs/tt_campaign.txt
```

### 指定输出路径
```bash
python main.py -p tiktok -o ./output/tiktok_alignment.docx
```

### Google Ads 对齐
```bash
python main.py -p google_ads -l campaign,ad_group,ad
```

## 输出

- `.docx` 文件：格式化文档，含字段表格 + 联动规则表 + 缺失字段警告
- `.json` 文件：结构化数据，可用于后续程序消费

## 工作流程

```
输入 (平台 + 层级 + 业务字段)
    │
    ▼
[1] 抓取官方 API 文档 (Playwright/缓存/本地文件)
    │
    ▼
[2] Claude 分析 (字段提取 + 对齐 + 联动逻辑)
    │
    ▼
[3] 生成文档 (.docx + .json)
```

## 扩展新平台

在 `config.yaml` 中添加:

```yaml
platforms:
  meta_ads:
    name: "Meta Ads"
    api_doc_base_url: "https://developers.facebook.com/docs/marketing-api"
    endpoints:
      campaign_create: "/reference/ad-campaign-group"
      adset_create: "/reference/ad-campaign"
      ad_create: "/reference/adgroup"
    levels:
      - campaign
      - adset
      - ad
```

然后添加对应的 `business_fields.meta_ads` 即可。

## 离线模式建议

对于无法直接抓取的文档（需要登录、反爬严格等），建议：

1. 手动在浏览器中打开 API 文档页面
2. 全选复制页面文本内容
3. 保存为 `.txt` 文件到 `api_docs/` 目录
4. 使用 `--local-doc` 参数指定

## 文件结构

```
field_alignment_agent/
├── main.py           # 主入口 / CLI
├── fetcher.py        # API 文档抓取模块
├── analyzer.py       # Claude API 分析模块
├── doc_generator.py  # docx 文档生成模块
├── config.yaml       # 配置文件
├── requirements.txt  # Python 依赖
├── README.md         # 本文件
├── .cache/           # 文档缓存 (自动创建)
└── output/           # 输出目录 (自动创建)
```
