# sub_skill_01_explore — 需求分析 + API 浏览

## 目标

了解用户要创建什么 skill，浏览平台已有 API 资源，筛选出候选 api_code 列表。

## 步骤

### 1. 收集用户需求

通过对话了解：
- 业务场景描述（这个 skill 要做什么）
- 目标用户（谁会使用这个 skill）
- 预期的操作流程（大致步骤）
- 是否涉及异步任务（需要等待的长时操作）
- 是否需要用户确认环节（参数配置、方案确认等）

如果需求比较复杂（3 个以上配置项），使用 `ask_user_interact` 推送表单一次性收集。

### 2. 查阅规范文档

**必须 Read `knowledge/skill_spec.md`**，了解最新的 skill 编写规范，确保后续生成的文件符合标准。

### 3. 浏览 API 分类

```
list_api_categories()
```

向用户展示所有可用的 API 分类及数量，帮助定位相关的 API 资源。

### 4. 按分类加载 API 详情

根据用户业务场景可能涉及的分类，逐类加载：

```
browse_apis(category="相关分类名")
```

每个 API 返回：api_code、类型（query/exec）、描述、依赖链（depends_on）、是否支持回调、配对的 poll_query_api。

### 5. 用 blue_query_api_docs 深入了解候选 API

对初步筛选的候选 API，逐个查询详细 schema：

```
blue_query_api_docs:
  api_code: "候选 api_code"
```

关注：
- 必填/选填参数及其类型
- 哪些参数由系统自动注入（如 project_id、user_uid）
- 返回值结构（用于设计下一步的参数传递）
- 是否有 async_poll_hint（异步轮询提示）

### 6. 筛选候选 API

与用户一起从浏览结果中挑选出需要的 api_code，注意：
- 确认 depends_on 链路完整（如果选了 A，A 依赖 B，B 也要选上）
- 标注每个 API 的类型和异步策略
- 区分哪些是核心流程 API，哪些是辅助 API
- 确认配对的 query API 也加入（如 xxx_create 配 xxx_query）

### 7. 验证 API 可用性（可选）

对关键 API 做简单测试调用（wildcard 模式下所有 API 可用），确认 API 可达、返回格式符合预期。

## 产出

- 候选 api_code 列表（含类型、描述、异步策略、依赖关系）
- 初步的流程草案（哪些步骤串行、哪些涉及异步等待、哪些需要用户确认）
- 各 API 的参数 schema 概要（来自 blue_query_api_docs）
