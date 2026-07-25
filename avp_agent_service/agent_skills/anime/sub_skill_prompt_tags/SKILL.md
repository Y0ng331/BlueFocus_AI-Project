# sub_skill_prompt_tags — 提示词 & 资产标签

文字分镜完成后，对分镜内容做提示词生成和资产匹配。两个 API 互相独立，可并行调用。

## 步骤

- `anime_prompt_workflow` — 根据分镜描述生成视频提示词
- `anime_assets_workflow` — 识别视觉元素，匹配角色/道具/环境资产库，补全标签

## 注意

- 两者均依赖 sub_skill_description 完成（系统自动校验）
- 下游 sub_skill_import 需两者都完成后才可执行
