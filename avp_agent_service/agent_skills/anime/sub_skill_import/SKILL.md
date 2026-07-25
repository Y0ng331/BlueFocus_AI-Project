# sub_skill_import — 批量导入 & 混剪导出

派发 AIGC 图生视频任务，轮询进度，最终导出混剪工程。

## 步骤

1. `anime_batch_import` — 批量导入数据并派发 AIGC 任务，返回 storyboard_id 列表
2. `anime_batch_query` — 轮询各故事板任务进度，每 10s 一次，直到全部 status=SUCCESS
3. `anime_batch_export` — 将 SUCCESS 的故事板批量创建混剪工程，返回 mix_project_id 列表

## 注意

- 仅将 status=SUCCESS 的 storyboard_id 传给 anime_batch_export
- FAIL 的故事板需告知用户，由用户决定是否重试
