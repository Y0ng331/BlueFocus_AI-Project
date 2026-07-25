# sub_skill_05_publish — 发布 skill

## 目标

将测试通过的 skill 发布到宿主机持久目录，使其可被后续 session 使用。

## 步骤

### 1. 确认用户同意发布

告知用户：
- skill 将发布到宿主机的用户私有目录
- 发布后其他 session 可以通过 `list_skills` 发现并 `activate_skill` 激活
- 其他用户无法看到你的 skill（按 user_uid 隔离）

### 2. 发布

```
publish_skill(skill_name="{skill_name}")
```

系统将 `{session_cwd}/agent_skills/{skill_name}/` 复制到 `avp_agent_skills/{user_uid}/{skill_name}/`。

### 3. 验证发布

```
list_skills()
```

确认返回的列表中包含刚发布的 skill，且 `source` 为 `"user"`。

### 4. 告知用户

发布成功后告知用户：
- skill 名称和描述
- 在新 session 中如何使用（`activate_skill` → 按 SKILL.md 操作）
- 如需修改，可重新运行 skill_creator 覆盖发布

## 产出

- skill 发布到宿主机
- 用户收到使用指引
