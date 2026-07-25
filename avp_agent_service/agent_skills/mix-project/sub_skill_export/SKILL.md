# sub_skill_export — 视频导出

预览备片并导出为成片或剪映草稿，依赖链由系统自动校验。

## 依赖链

```
preview_mix_artwork
  └→ get_candidate_list
       ├→ export_to_final_video
       └→ export_to_capcut
```

## 步骤

1. `preview_mix_artwork` — 预览混剪备片（必须最先调用）
2. `get_candidate_list` — 获取备片列表，取 candidate_id 列表
3. 按需选择导出方式：
   - `export_to_final_video` — 导出成片（传 candidate_list + project_id）
   - `export_to_capcut` — 导出剪映草稿（传 candidate_list + capcut_draft_root）
