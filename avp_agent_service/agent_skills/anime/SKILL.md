---
name: anime
description: 漫剧生产全流程
---

# 漫剧生产

## 目标

将外部剧本数据经过数据同步、文字分镜生成、提示词与资产标签优化，最终批量导入 AIGC 并导出混剪工程。

## 依赖链

```
sub_skill_data_sync
  └→ sub_skill_description
       └→ sub_skill_prompt_tags  （与 sub_skill_description 完成后并行）
            └→ sub_skill_import
```

## 子技能索引

| 子技能 | 职责 |
|---|---|
| sub_skill_data_sync | 同步外部数据源至心影 |
| sub_skill_description | 提交并轮询文字分镜生成任务 |
| sub_skill_prompt_tags | 生成视频提示词 & 资产标签匹配 |
| sub_skill_import | 批量 AIGC 派发、进度轮询、导出混剪工程 |
