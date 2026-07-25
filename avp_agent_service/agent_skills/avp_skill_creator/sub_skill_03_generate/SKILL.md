# sub_skill_03_generate — 生成 skill 文件

## 目标

按照心影平台规范生成完整的 skill 文件到当前 session workspace。

## 规范参考

详见 `knowledge/skill_spec.md`，**生成前必须先 Read 该文件**。

## 步骤

### 1. 生成 api.json

用 `Write` 工具写入：

```
Write({session_cwd}/agent_skills/{skill_name}/api.json)
内容: ["api_code_1", "api_code_2", ...]
```

> 只包含 api_code 字符串，不含其他元数据。

### 2. 生成主 SKILL.md

必须包含：
- YAML frontmatter: `name`、`description`、`author`
- 关键行为约束 blockquote
- 依赖链图（ASCII 树形）
- API 总览表（api_code / 类型 / 说明 / 异步策略）
- 子技能索引表（含耗时预估）
- 端到端流程（编号步骤）
- 用户表单交互协议（如涉及 ask_user_interact）

### 3. 生成每个 sub_skill 的 SKILL.md

每个 sub_skill 的 SKILL.md 必须包含：

- 标题（`# sub_skill_xx_xxx — 描述`）
- 目标（一句话）
- 前置条件（自然语言描述数据来源，**禁止引用 session.state**）
- 步骤（编号列表）
- API 调用模板（**YAML 风格声明式，禁止 Python 函数调用语法**）
- 请求/响应 JSON 示例（关键 API 必须提供）
- 异步任务的 register_async_poll 配置（含动态参数计算规则）
- 涉及的平台 API 表格
- 注意事项

**!! 编写质量检查清单 !!**

生成每个 SKILL.md 后，逐条检查：

- [ ] 没有 `session.state` 引用
- [ ] 没有 Python 伪代码（f-string、list comprehension、函数调用语法）
- [ ] 没有"遍历"、"循环"、"记住"等编程/模糊术语
- [ ] 参数来源用自然语言描述（如"<当前 project_id>"、"<上一步返回的 xxx>"）
- [ ] 异步任务有合理的轮询策略（含 delay_minutes 说明）
- [ ] 关键 API 有请求/响应 JSON 示例
- [ ] ask_user_interact 用 YAML 声明式格式（非 Python 代码）
- [ ] 数据流描述清晰，Claude 无需额外指令即知从哪获取数据

### 4. 生成辅助文件（可选）

- `knowledge/` 目录：放置参考文档、检查清单等
- `tools/` 目录：放置预置的 Python 脚本

### 5. 检查文件完整性

用 `Glob` 确认所有文件已写入：

```
Glob({session_cwd}/agent_skills/{skill_name}/**/*)
```

## 产出

完整的 skill 目录结构写入 `{session_cwd}/agent_skills/{skill_name}/`
