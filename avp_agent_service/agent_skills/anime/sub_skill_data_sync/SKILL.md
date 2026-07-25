# sub_skill_data_sync — 数据同步

将外部数据源（飞书等）拉取至心影，为后续工作流准备数据。

## 步骤

1. `anime_query_binded_data` — 查询项目绑定的外部数据源，获取 source_id / copy_id
2. `anime_sync_to_xinying` — 将指定数据源拉取至心影（传 copy_id）

## 可选

- `anime_sync_to_external` — 处理完成后将结果回写至外部数据源（传 source_id）
