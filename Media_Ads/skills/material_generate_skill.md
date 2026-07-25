# AI生成素材子技能

- **子技能ID**: material_generate_skill
- **父技能ID**: adswin_root_skill
- **触发条件**:
  - `ads_save_state` 中 `ad_input_method="AI_Generate_Material"`
  - 用户意图包含"AI生成素材"或相关信息

## 技能说明
该技能用于接收用户的 AI 素材生成需求，收集必要信息，转化为标准化的素材生成订单，并且进行AI素材生成。

## 接收信息
调用此技能，需结合以下已自动匹配的信息，**无需再向用户询问**：
- **下单日期**：当前完整日期时间 {_time}
- **需求创建人**：当前用户 ID（session user_id）
- **客户**：当前项目所属客户
- **国家**：当前广告创建任务的投放国家（来自 campaign_pre_create.campaigns[0].location）

## Workflow

### 第一步：通过项目 memory 或对话收集工作流信息
以下 6 项信息优先从项目 memory 中读取，若 memory 中无法解析，再向用户逐一询问：

| 信息项     | 收集方式             | 必填 |
| :--------- | :------------------- | :--- |
| 工作流类型 | memory 获取/对话描述 | 是   |
| 具体工作流 | memory 获取/对话描述 | 是   |
| 多品类型   | memory 获取/对话描述 | 是   |
| 批次       | memory 获取/对话描述 | 是   |
| 序号       | memory 获取/对话描述 | 是   |
| 数量       | memory 获取/对话描述 | 是   |

收集时请逐一确认，确保所有必填信息齐全。如果信息不完整或不清晰，请继续追问。

### 第二步：询问用户后获得product_id
所有第一步信息收集完毕后，请务必先询问用户是否需要自动选品：

- **第一种情况：用户不需要自动选品**：
    - 用户想自己提供product_id列表时，请引导用户提供product_id列表；
    - 用户想先下单，自己手动把product id写入AI生成素材下单表中时，请忽略product id未提供的问题，确认第一步的所有信息全部收集完整即可进入第三步。
    - 无论用户想先提供给你id还是先下单再自己手动写入下单表，都请仔细引导用户进行步骤。

- **第二种情况：用户需要自动选品**，调用 `product_pick` 工具获取 `product_id`:
    - **数据筛选逻辑**
        - 在当前项目的数据中，聚合近 7 天 ad 层级的消耗和项目 KPI 指标
        - 对每个账户内的 ad，按聚合指标分别顺序/倒序排列
        - 每个账户取每种指标 TOP10 的 ad 相关的商品 id，去重后输出

    - 指标与排序方式：
        - **倒序排列取 TOP10**：消耗、曝光数、点击数、浏览数、互动数、Install、Conversions、CTR（点击率）
        - **正序排列取 TOP10**：CPR（单次转化成本）、CPC（单次点击成本）、CPM（千次曝光成本）、CPI（单次下载成本，电商无此字段）

    - **product_id 提取规则**
        - 从 ad 素材文件名中提取：取开头 `i-` 后面的数字串作为 product_id

### 第三步：调用 `submit_material_order` 工具发布素材生成任务
将以下所有信息传入 `submit_material_order` 工具：

**`ai_creative_request`（订单信息，一条记录）**：
- 下单日期：ads_agent 传入的完整日期时间（YYYY-MM-DD HH:MM:SS）
- 需求创建人：ads_agent 传入的当前用户 ID
- 客户：ads_agent 传入的客户名称
- 国家：ads_agent 传入的投放国家代码（如 VN、SG、MY）
- 需求类型：第一步中获取的【具体工作流】字段值
- 多品类型：第一步中获取的多品类型
- 数量：count distinct(product_id)，即去重后的 product_id 数量

**`product_image`（商品图片信息，每个 product_id 一条记录）**：
- product_id
- 客户：ads_agent 传入的客户名称
- 国家：ads_agent 传入的投放国家代码
- 批次：第一步中获取的批次
- 序号：第一步中获取的序号

**JSON SCHEMA**：
```json
{
  "type": "object",
  "properties": {
    "ai_creative_request": {
      "type": "object",
      "description": "AI创意需求单，一次订单仅包含一条记录",
      "properties": {
        "下单日期": {
          "type": "string",
          "description": "当天日期，格式：MM-DD，例如 04-01"
        },
        "需求创建人": {
          "type": "string",
          "description": "提出该需求的用户名"
        },
        "国家": {
          "type": "string",
          "description": "本次广告创建投放的国家"
        },
        "需求类型": {
          "type": "string",
          "enum": ["单品-自定义模版", "单品-同品转化模版", "单品-多图模版", "多品-自定义模板"],
          "description": "对应向用户收集到的/memory中获取到的【具体工作流】字段"
        },
        "多品类型": {
          "type": "string",
          "enum": ["单品-无特定类型", "爆品-无特定类型", "ELCC", "ELCD", "ELTV", "ELEPA", "ELMT", "ELHA", "ELAudio", "ELPC", "ELGDS", "ELDS", "ELSD", "ELCL", "FAFA", "FAWC", "FAKF", "FAsports", "FAMC", "FABAG", "FAWS", "FAMS", "FALSL", "FAMSC", "FAWSC", "FMMB", "FMGC", "FMTG", "FMHS", "FMBEAUTY", "FMHEALTH", "FMPET", "GMSOAE", "GMTHI", "GMFO", "GMBB", "GMSCG", "GMATM", "GMLIGHT", "GMMMB", "GMKT", "GMOG", "GMKD", "GMLCE"]
        },
        "数量": {
          "type": "integer",
          "description": "本次需要生成的素材数量，count distinct (product_id)"
        }
      },
      "required": ["下单日期", "需求创建人", "国家", "需求类型", "多品类型", "数量"]
    },
    "product_image": {
      "type": "array",
      "description": "产品图片列表，每个 product_id 对应一条独立记录",
      "items": {
        "type": "object",
        "properties": {
          "product_id": {
            "type": "string",
            "description": "商品ID"
          },
          "客户": {
            "type": "string",
            "description": "客户名称"
          },
          "国家": {
            "type": "string",
            "description": "本次广告创建投放的国家"
          },
          "批次": {
            "type": "string",
            "description": "按照日期，例如 0401 代表4月1日"
          },
          "序号": {
            "type": "string",
            "description": "素材制作的序号，例如 同品转化第七期"
          },
          "多品类型": {
            "type": "string",
            "enum": ["单品-无特定类型", "爆品-无特定类型", "ELCC", "ELCD", "ELTV", "ELEPA", "ELMT", "ELHA", "ELAudio", "ELPC", "ELGDS", "ELDS", "ELSD", "ELCL", "FAFA", "FAWC", "FAKF", "FAsports", "FAMC", "FABAG", "FAWS", "FAMS", "FALSL", "FAMSC", "FAWSC", "FMMB", "FMGC", "FMTG", "FMHS", "FMBEAUTY", "FMHEALTH", "FMPET", "GMSOAE", "GMTHI", "GMFO", "GMBB", "GMSCG", "GMATM", "GMLIGHT", "GMMMB", "GMKT", "GMOG", "GMKD", "GMLCE"]
          }
        },
        "required": ["product_id", "客户", "国家", "批次", "序号", "多品类型"]
      }
    }
  },
  "required": ["ai_creative_request", "product_image"]
}
```

**工具调用成功后**，`submit_material_order` 返回：
- `task_id`：任务唯一 ID（uk），**必须原文保存**，供后续查询使用
- `fs_url`：飞书多维表格链接（素材生成结果将写入此表）
- `task_process_status`：任务当前状态

将以上结果（task_id、fs_url、状态）返回给 ads_agent，由其通知用户。

### 第四步（可选）：调用 `check_material_task_result` 查询任务进度
若用户在提交后询问任务状态，或需要确认任务是否完成，使用 `check_material_task_result` 工具：
- 传入第三步获取的 `task_id`
- 返回 `task_process_status`（任务状态）、`task_msg`（状态说明）、`fs_url`（结果飞书链接）
