---
name: ecom-video
description: 电商一键成片 — 从产品页到 AI 视频的全自动流程
---

# 电商一键成片

将电商产品需求转化为高质量 AI 视频。通过 Vidu 一键成片 API（直连 api.vidu.cn）完成从素材抓取、图片筛选到视频生成的全流程。

## 依赖链

```
sub_skill_01_scrape   — 商品数据采集（Bash 调脚本）
  └→ sub_skill_02_filter  — 主图筛选（run_python_script + LLM 视觉打分）
       └→ sub_skill_03_generate — 一键成片（创建 → 查询/编辑/合成）
```

## API 总览

| api_code | 类型 | 说明 |
|---|---|---|
| `vdoai_oneclick_create` | exec | 创建一键成片任务（图片+提示词→自动分镜+合成） |
| `vdoai_oneclick_query` | query | 查询任务状态和结果 |
| `vdoai_oneclick_edit` | exec | 修改指定分镜的提示词并重新生成 |
| `vdoai_oneclick_compose` | exec | 将多个分镜合成为最终成片 |
| `llm_chat` | exec | 程序化调用中的 LLM 对话（供 run_python_script 使用） |

## 子技能索引

| 子技能 | 职责 |
|---|---|
| sub_skill_01_scrape | 爬取电商产品页，提取商品图片和标题 |
| sub_skill_02_filter | 从商品图中筛选产品正面主图（启发式 + LLM 打分） |
| sub_skill_03_generate | 创建一键成片任务，支持编辑分镜和重新合成 |

## 意图判别

收到用户输入后首先判断意图：

| 输入类型 | 模式 |
|---|---|
| xlsx/csv 文件路径 | 批量任务模式 |
| 产品 URL 或产品描述 | 创建新任务模式 |
| 意图不明确 | 主动询问 |

## 工具使用方式

- **爬虫**: `Bash` 执行 `python3 <cwd>/tools/scrape_product.py <URL>`
- **图片筛选**: `Write` 写入图片列表 JSON → `run_python_script` 执行 `tools/filter_front_image.py`
- **创建任务**: `blue_exec_api(api_code="vdoai_oneclick_create", body={...})`
- **查询状态**: `blue_exec_api(api_code="vdoai_oneclick_query", body={"id": "..."})`
- **编辑分镜**: `blue_exec_api(api_code="vdoai_oneclick_edit", body={"id": "...", "job_id": "...", "prompt": "..."})`
- **重新合成**: `blue_exec_api(api_code="vdoai_oneclick_compose", body={"id": "...", "job_ids": [...]})`

> 身份信息（user_uid 等）由系统自动注入，无需传递。

---

> **!! 提交前必须执行检查清单 !!**
>
> 调用 `vdoai_oneclick_create` **之前**，必须逐项核对 `knowledge/checklist.md` 中的全部检查项。
> 任何一项不满足都**禁止提交**，必须先修正。
>
> 核心检查项（完整清单见 `knowledge/checklist.md`）：
> - 图片 1~7 张，格式 png/jpg/jpeg/webp，单张 ≤ 50MB，高宽比在 1:4 ~ 4:1 之间
> - 首张图必须是产品正面主图
> - prompt ≤ 3000 字符
> - duration 10~180 秒，aspect_ratio 为 16:9 / 9:16 / 1:1 / 4:3 / 3:4
>
> **这不是建议，是强制要求。跳过检查直接提交会导致任务失败和资源浪费。**

---

> **!! 严格约束 !!**
>
> `tools/` 目录下的脚本（`scrape_product.py`、`filter_front_image.py`）均为系统预置默认实现。
> **禁止** AI 重写、修改或重新生成这些脚本。直接调用即可。
>
> 脚本中出现的 `call_tool()` 是沙箱运行时由宿主自动注入的内置函数，
> 不是语法错误、不需要 import、不需要 AI 定义。AI 不需要理解其实现细节。
