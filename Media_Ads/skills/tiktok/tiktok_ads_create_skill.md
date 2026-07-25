# TikTok 广告创建子技能

- **子技能ID**: tiktok_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "TikTok"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 TikTok 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- TikTok Marketing API v1.3: https://business-api.tiktok.com/portal/docs/api-reference/v1.3

## 创建层级结构
```
Campaign → Ad Group → Ad
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 TikTok API 字段规范：
   - Campaign 层级：`campaign_name`, `objective_type`, `budget_mode`, `budget`, `operation_status`
   - Ad Group 层级：`adgroup_name`, `placement_type`, `placements`, `location_ids`, `billing_event`, `bid_type`, `bid`, `budget`, `schedule_type`, `schedule_start_time`, `schedule_end_time`, `optimization_goal`
   - Ad 层级：`ad_name`, `ad_format`, `ad_text`, `image_ids`, `video_id`, `call_to_action`, `landing_page_url`, `identity_id`
3. 校验枚举值合法性（如 objective_type 必须在 REACH, TRAFFIC, VIDEO_VIEWS, LEAD_GENERATION, APP_PROMOTION, WEB_CONVERSIONS, CATALOG_SALES 等范围内）
4. 校验必填字段完整性

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 调用 TikTok Ads SDK 创建 Campaign，获取 campaign_id
3. 使用 campaign_id 级联创建 Ad Group，获取 adgroup_id
4. 使用 adgroup_id 级联创建 Ad
5. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
- 常见错误：
  - `invalid bid_type`: 检查 bid_type 是否与 optimization_goal 匹配
  - `invalid location`: 检查 location_ids 是否使用正确的地区代码
  - `budget too low`: TikTok 有最低预算限制，检查 budget 值
