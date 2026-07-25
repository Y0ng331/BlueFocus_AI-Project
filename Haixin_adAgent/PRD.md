# 海信广告文案生成 Agent — PRD

## 1. 产品概述

基于 LangGraph 构建的广告文案自动生成系统，输入历史文案参考 + 新投放需求，批量输出符合各平台规范的广告文案。

## 2. 目标用户

蓝色光标媒介投放团队，负责海信海外市场数字广告投放。

## 3. 输入 / 输出

| 项目 | 说明 |
|------|------|
| **输入 1** | 过往文案参考 Excel（多市场、多产品的历史广告文案） |
| **输入 2** | 新投放需求 Excel（含 IG / Google-SEM / TikTok 三个 Sheet，定义产品、受众、主题等） |
| **输出** | 本地 `generated_ad_copies.xlsx` + 飞书电子表格（可选），按平台分 Sheet |

### 输出规格

| 平台 | 每产品输出 | 字段 |
|------|-----------|------|
| Instagram | 3 条文案 | primary_text, headline, description, CTA |
| Google-SEM | 15 headlines + 4 descriptions | headline (≤15字符), description (≤90字符) |
| TikTok | 3 条文案 | ad_text, CTA |

## 4. 系统架构

```
LangGraph StateGraph（7 节点，含并行执行）

load_data
    │
    ├── generate_ig ──────┐
    ├── generate_google_sem ──┤  并行
    └── generate_tiktok ──┘
            │
         review
            │
      fix (条件循环)
            │
         export
```

## 5. 节点说明

### 5.1 load_data
解析两份 Excel，提取各平台的产品信息（产品名、受众、主题、链接等），构建结构化数据供后续节点使用。含 TikTok 示例数据检测与 IG 产品回退逻辑。

### 5.2 generate_ig / generate_tiktok
- Prompt 策略：提供同市场历史文案作为风格参考 + 产品信息，要求 LLM 生成 3 条变体文案
- 输出格式：JSON 数组
- 含重试机制（指数退避，最多 3 次）

### 5.3 generate_google_sem
- Prompt 策略：强调字符限制（headline ≤15, description ≤90），提供历史 SEM 文案参考
- 输出格式：JSON（headlines + descriptions）
- 含硬编码字符数校验与截断

### 5.4 review
扫描所有已生成文案，检查：
- SEM headline/description 字符超限
- 文案内容空缺或格式异常
- 输出违规列表供 fix 节点处理

### 5.5 fix（条件循环）
- 对 SEM 字符超限：硬编码按词边界截断 + 去感叹号
- 对内容违规：逐条调用 LLM 修正
- 采用 deepcopy + 增量替换策略，防止数据丢失
- 无违规则跳过

### 5.6 export
优先尝试写入飞书电子表格（通过 Open API），同时始终生成本地 Excel 作为备份。飞书未配置时仅输出本地文件。

## 6. 技术栈

| 组件 | 技术 |
|------|------|
| 编排框架 | LangGraph (StateGraph) |
| LLM 调用 | langchain_openai.ChatOpenAI |
| LLM 服务 | 蓝标中继 API（OpenAI 兼容） |
| 数据处理 | openpyxl, pandas |
| 飞书集成 | 飞书 Open API (REST, requests) |
| 配置管理 | python-dotenv |

## 7. 关键设计决策

1. **并行生成**：三平台文案同时生成，缩短总耗时
2. **风格学习**：以历史文案作为 few-shot 示例，保持品牌调性一致
3. **硬+软校验**：SEM 字符限制用代码硬截断兜底，内容质量用 LLM 审查修复
4. **鲁棒性**：LLM 调用含重试、JSON 解析含容错、TikTok 缺数据自动回退
5. **双通道输出**：飞书电子表格（团队协作）+ 本地 Excel（离线备份），飞书失败自动降级

## 8. 运行方式

```bash
python run.py --ref 文案参考（海信）.xlsx --req GB-Information\ for\ Traffic-oriented\ Ads\ Set-up.xlsx
```

## 9. 飞书集成配置

在 `.env` 中填入以下三项即可启用飞书导出（留空则仅生成本地 Excel）：

```
FEISHU_APP_ID=cli_xxxx
FEISHU_APP_SECRET=xxxx
FEISHU_SPREADSHEET_TOKEN=xxxx   # 从表格 URL 中获取
```

前置步骤：
1. 在飞书开放平台创建企业自建应用
2. 开通「云文档」>「电子表格」权限
3. 创建目标飞书表格，将应用添加为协作者

## 10. 已知限制

- 仅支持英文文案生成（当前需求为 UK 市场）
- TikTok Sheet 若仅含示例数据，自动回退使用 IG 产品列表
- LLM 字符计数不可靠，依赖后处理硬截断保证 SEM 合规
