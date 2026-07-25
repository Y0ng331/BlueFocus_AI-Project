# sub_skill_description — 文字分镜生成

异步生成文字分镜，需轮询等待完成。

## 步骤

1. `anime_description_submit` — 提交分镜生成任务，返回 task_id
2. `anime_description_status` — 轮询任务状态，每 5s 一次，直到 status=completed

## 注意

- completed 后从 result.episode_list 取剧集列表
- 下游 sub_skill_prompt_tags 依赖本阶段完成
