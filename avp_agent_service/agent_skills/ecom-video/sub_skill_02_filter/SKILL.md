# sub_skill_02_filter — 主图筛选

从商品图列表中筛选适合 Vidu 视频生成的产品正面主图。使用启发式评分 + LLM 智能打分两阶段筛选。

---

> **!! 严格约束 !!**
>
> `tools/filter_front_image.py` 是系统预置的默认实现脚本。
>
> **禁止** AI 做以下任何操作：
> - 重写、修改、复制或重新生成此脚本
> - 尝试理解或补全脚本中的 `call_tool()` 函数定义
> - 认为 `call_tool()` 是未定义的函数或语法错误
>
> `call_tool()` 是沙箱运行时由宿主进程自动注入的内置函数，
> 在 `run_python_script` 执行环境中合法可用，不需要 import 或定义。
>
> AI 唯一需要做的是：**准备输入 JSON → 直接调用 `run_python_script` 执行此脚本**。

---

## 工具

使用 `run_python_script` 执行默认筛选脚本：

### 步骤

1. 将 sub_skill_01_scrape 的输出（或图片 URL 列表）写入 JSON 文件：

```python
# 方式 A: 直接传入 scrape_product 的完整输出
# images_input.json = {"url": "...", "images": ["https://...", ...], ...}

# 方式 B: 只传图片数组
# images_input.json = ["https://...", "https://...", ...]
```

2. 调用 `run_python_script` 执行（直接使用预置脚本，不要重写）：

```
run_python_script(script_path="<cwd>/tools/filter_front_image.py <cwd>/images_input.json")
```

> `<cwd>` 为 activate_skill 后的工作目录，实际路径由系统注入。

## 输出

```json
{
  "filtered_images": ["https://...", "https://...", ...],
  "original_count": 12,
  "filtered_count": 5
}
```

## 筛选策略

### 阶段 1 — 启发式 URL 关键词评分（本地）

- **排除词**（命中 -30 分）: `banner`, `hero`, `lifestyle`, `size_chart`, `packaging`, `logo` 等
- **优先词**（命中 +20 分）: `_front`, `_main`, `_primary`, `product_`, `detail` 等
- 编号靠前的图额外加分（`_1.`, `/1_`, `-1.`）
- 取评分 > 0 的前 10 张进入阶段 2

### 阶段 2 — LLM 智能打分（沙箱内置能力）

- 当候选图 > 3 张时自动触发
- 脚本内部通过沙箱运行时内置函数调用 LLM 进行语义判断
- LLM 判断每张图是否为产品正面展示图
- LLM 失败时自动回退到阶段 1 的启发式结果

## 注意事项

- 脚本为系统预置默认实现，**直接执行，禁止重写**
- 脚本中的 LLM 调用由沙箱运行时自动处理，AI 无需关心其内部机制
- 最终输出最多 7 张图片
- 第一张图应为产品正面主图（Vidu 对首张图权重最高）
