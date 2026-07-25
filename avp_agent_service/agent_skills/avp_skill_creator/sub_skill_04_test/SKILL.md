# sub_skill_04_test — 激活测试

## 目标

激活 workspace 中的新 skill，验证 API 调用通畅，并检查 SKILL.md 质量是否达标。

## 步骤

### 1. 质量自检（生成后立即执行）

逐个 Read 已生成的 SKILL.md 文件，对照检查清单：

- [ ] 主 SKILL.md 有 YAML frontmatter（name + description + author）
- [ ] api.json 只包含 api_code 字符串数组
- [ ] 没有 Python 伪代码（f-string、list comprehension、函数调用语法）
- [ ] 没有"遍历"、"循环"、"记住"等编程/模糊术语
- [ ] 没有要求安装外部 CLI 工具（apt install、brew install 等）
- [ ] API 调用模板使用 YAML 声明式格式
- [ ] 参数来源用自然语言描述（"<当前 project_id>"、"<上一步返回的 xxx>"）
- [ ] 异步任务有 register_async_poll 配置（含 delay_minutes 和 max_polls 说明）
- [ ] 关键 API 有请求/响应 JSON 示例
- [ ] ask_user_interact 用 YAML 声明式格式描述
- [ ] 脚本依赖仅限 Linux 内置 bash 能力（curl、jq、awk 等）

**发现问题立即用 Write 修复，不要跳过。**

### 2. 激活新 skill

```
activate_skill(skill_names=["{skill_name}"])
```

系统会从 workspace 优先加载（优先级: workspace > 宿主机 > 内置）。

### 3. 验证 SKILL.md 加载

用 `Read` 工具读取复制到 `.claude/skills/` 的文件，确认内容完整。

### 4. 逐 sub_skill 测试 API

按 sub_skill 顺序，逐个测试 API 调用：

1. **先查文档**：对每个要测试的 api_code 调用 `blue_query_api_docs`
2. **query 类 API**: 验证参数格式和返回结构
3. **exec 类 API**: 验证写操作（注意使用测试数据）
4. **depends_on 链路**: 确认前置 API 调用后，后续 API 不报依赖错误
5. **异步策略**: 验证返回值中的 callback_enabled 和 async_poll_hint

### 5. 对照验证

确认 SKILL.md 中的描述与实际 API 行为一致：
- SKILL.md 中的参数名与 blue_query_api_docs 返回的 schema 匹配
- SKILL.md 中的响应结构描述与实际返回值一致
- SKILL.md 中的异步策略（callback/poll）与 API 实际行为一致
- completion_config 中的 field path 在实际 query 返回中存在

### 6. 生成测试报告

汇总测试结果，标注：
- 通过的 API 和 sub_skill
- 发现的问题和修复记录
- SKILL.md 中做了哪些调整

如有问题，用 `Write` 修改对应文件后重新测试。

## 产出

- 全流程测试通过
- SKILL.md 质量达标
- 测试报告（含修复记录）
