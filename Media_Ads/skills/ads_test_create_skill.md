# 广告创建测试执行子技能

- **子技能ID**: ads_test_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: 用户确认广告创建结构后，进入 7.0 校验与创建阶段时调用
- **版本**: 1.3.1 新增

## 技能说明
本技能是 AdsWin X 1.3.1 版本新增的**测试创建 Agent**。其核心职责是：
1. 接收 ads_agent 生成的广告创建结构 JSON
2. 将创建结构转化为真实的媒体 API 请求
3. 请求媒体接口进行广告创建
4. **遇到创建失败时，具备自主排查能力**：查阅官方 API 文档、分析报错信息、修正创建结构、重新请求
5. 反复迭代直至创建成功或达到重试上限

## 设计目标
老方案遇到的问题大多集中在最后一步请求媒体接口——接口太复杂，字段经常格式写不对就报错。本技能要求 Agent **能看懂报错并且能改**。

---

## 完整执行流程

### Step 1: 接收创建结构
- 从 state 中读取完整的广告创建结构 JSON（由 adswin_root_skill 5.0 步骤生成）
- 确认 `account_id`、`media` 字段存在
- 确认创建结构已经是 AD 颗粒度打平的扁平数据

### Step 2: 预处理与格式转换
- 根据 `media` 字段确定目标平台
- 将创建结构中的字段名映射为目标平台 API 的物理字段名
- 进行格式转换：
  - **金额转换**：根据平台要求转换为 micros 或实际金额
  - **时间转换**：转换为平台要求的时间格式
  - **枚举值对齐**：确保枚举值使用平台 API 规定的精确值

### Step 3: 按层级构建请求
- 按 Campaign Name 进行 Group By 分组
- 构建请求顺序：
  1. Campaign 层请求体
  2. Ad Group / Ad Set / Ad Squad 层请求体（依赖 Campaign ID）
  3. Ad / Creative 层请求体（依赖 Ad Group ID）

### Step 4: 执行创建请求
- 按层级顺序发起 API 请求
- 每层请求成功后，提取返回的 ID（campaign_id, adgroup_id 等），传入下一层
- 所有请求必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

### Step 5: 失败处理与自主排查（核心能力）

当 API 返回报错时，执行以下自主排查流程：

#### 5.1 报错解析
- 解析 API 返回的 error code、error message、error details
- 识别报错涉及的具体字段
- 判断报错类型：
  - **字段格式错误**（如枚举值不合法、数据类型不匹配）
  - **字段缺失**（必填字段未提供）
  - **字段冲突**（字段组合不兼容）
  - **账户/权限问题**（欠费、封禁、权限不足）
  - **限流/服务端错误**（429、500 等）

#### 5.2 查阅官方文档
- 根据报错涉及的字段，查阅 `docs/api_reference/media_api_reference.md` 获取官方 API 文档链接
- 使用 WebFetch 工具访问官方 API 文档，查找：
  - 该字段的正确格式要求
  - 该字段支持的枚举值列表
  - 该字段与其他字段的依赖/互斥关系
- 同时检查 `docs/troubleshooting/` 目录下是否有已知的报错解决方案

#### 5.3 修正创建结构
- 根据查阅结果，修正创建结构 JSON 中的问题字段：
  - 修正枚举值拼写/大小写
  - 修正数据格式（如 string → integer, 金额单位转换）
  - 补充缺失的必填字段（使用合理默认值或从上下文推断）
  - 移除/替换不兼容的字段组合
- 记录修改内容（修改了什么、为什么修改）

#### 5.4 重新请求
- 使用修正后的创建结构，重新发起 API 请求
- **重试上限：每个层级最多重试 3 次**（含首次请求共 4 次尝试）
- 每次重试前记录：
  - 第 N 次尝试
  - 上次报错内容
  - 本次修改内容

#### 5.5 终止条件
- **成功**：API 返回成功，记录创建的资源 ID
- **达到重试上限**：3 次自动修正仍失败，中断执行：
  - 汇总所有尝试的报错信息
  - 列出已尝试的修正方案
  - 将完整错误报告返回给用户
  - 建议用户手动检查或修改创建结构中的问题字段
- **不可恢复错误**：遇到账户封禁、欠费等非字段问题，立即中断并告知用户

---

## 自主排查能力要求

### 必须具备的能力：
1. **读懂 API 报错**：能准确识别报错涉及的字段和原因
2. **查阅文档**：能主动查阅官方 API 文档获取正确的字段规范
3. **修改创建结构**：能根据文档要求修正 JSON 结构中的字段值
4. **对比分析**：能对比报错前后的差异，判断修正是否合理
5. **累积学习**：如果第一次修正未解决问题，第二次修正应基于新的报错信息进一步调整，而非重复相同修正

### 禁止的行为：
1. **禁止盲目重试**：不做任何修改直接重新请求
2. **禁止瞎猜**：不查阅文档就凭猜测修改字段值
3. **禁止忽略报错**：跳过某个报错字段继续创建
4. **禁止死循环**：超过重试上限后仍继续尝试

---

## 报告输出格式

### 创建成功时：
```json
{
  "status": "success",
  "media": "tiktok",
  "account_id": "xxx",
  "created_resources": {
    "campaign_id": "xxx",
    "adgroup_id": "xxx",
    "ad_id": "xxx"
  },
  "attempts": 1,
  "message": "广告创建成功"
}
```

### 创建失败时：
```json
{
  "status": "failed",
  "media": "tiktok",
  "account_id": "xxx",
  "total_attempts": 4,
  "error_history": [
    {
      "attempt": 1,
      "error_code": "INVALID_PARAMS",
      "error_message": "bid_type is not compatible with optimization_goal",
      "field": "bid_type",
      "fix_applied": "Changed bid_type from BID_TYPE_CPC to BID_TYPE_NO_BID based on API docs"
    },
    {
      "attempt": 2,
      "error_code": "...",
      "error_message": "...",
      "field": "...",
      "fix_applied": "..."
    }
  ],
  "recommendation": "建议检查 bid_type 与 optimization_goal 的兼容性组合，参见官方文档：https://..."
}
```

---

## 与其他 Skill 的协作

- **adswin_root_skill**: 提供完整的广告创建结构 JSON 作为输入
- **各平台 create_skill**: 提供平台特定的字段规范和校验逻辑
- **media_api_reference**: 提供官方 API 文档链接，供排查时查阅
- **troubleshooting 文档**: 提供已知报错的快速解决方案

---

## 测试完整流程验证

本技能需要验证以下端到端流程：

```
用户要创建广告
  → Claude 向用户要 brief 和素材
  → 用户提供素材和创建要求
  → Claude 生成广告创建结构预览
  → 用户确认
  → Claude 请求接口
  → 请求失败
  → Claude 查询官方接口文档并优化广告创建结构
  → Claude 再次请求接口
  → 创建成功
```

验证重点：
1. 生成的创建结构是否符合目标平台 API 规范
2. 请求失败时是否能正确解析报错
3. 是否能通过查阅文档找到正确的字段格式
4. 修正后的创建结构是否能成功创建
5. 整个流程是否可靠、可重复
