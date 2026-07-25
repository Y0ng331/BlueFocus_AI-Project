# Keeta 竞品素材分析周报 Skill

基于竞品素材投放数据，自动生成 Keeta 竞品分析周报（Markdown + Word）。

## 快速开始

### 1. 安装

```bash
cd keeta-competitor-report
bash setup.sh
```

### 2. 配置

编辑 `.env` 文件，填入 LLM API Key：

```
LLM_API_KEY=your-actual-api-key
```

### 3. 运行

```bash
python run.py --csv <数据文件.csv> --start 2026-04-21 --end 2026-04-27
```

#### 参数说明

| 参数 | 必填 | 说明 |
|------|------|------|
| `--csv` | 是 | CSV 数据文件路径 |
| `--start` | 是 | 报告起始日期（YYYY-MM-DD） |
| `--end` | 是 | 报告结束日期（YYYY-MM-DD） |
| `--output-dir` | 否 | 输出目录，默认当前目录 |
| `--no-llm` | 否 | 不调用 LLM，仅生成纯数据报告 |

#### 输出文件

```
报告_2026-04-21_2026-04-27.md
报告_2026-04-21_2026-04-27.docx
```

## Agent 集成

任何 LLM agent 可通过以下方式集成此 skill：

1. 读取 `SKILL.md` 了解完整的能力规范、输入输出格式和报告模板
2. 通过 shell 命令调用：
   ```bash
   cd /path/to/keeta-competitor-report && python run.py --csv <path> --start <date> --end <date>
   ```
3. 环境变量 `LLM_API_KEY` 需预先配置在 `.env` 文件中

## 环境要求

- Python 3.9+
- 依赖包见 `requirements.txt`

## 报告结构

| 章节 | 内容 | 数据来源 |
|------|------|---------|
| 一、重点信息简报 | 趋势洞察 + 策略重点 + 建议 | LLM 生成 |
| 二、在投素材数据表现 | 品牌×渠道素材量表格 | 纯数据 |
| 三、新上素材分析 | 利益点总结 + 核心方向分析 | LLM + 数据表格 |
| 四、趋势素材观察 | 各方向维度 Top 标签洞察 | LLM 生成 |
| 五、Top 素材创意拆解 | 单条素材创意分析 + 借鉴建议 | LLM 生成 |

详细规范请参阅 [SKILL.md](SKILL.md)。
