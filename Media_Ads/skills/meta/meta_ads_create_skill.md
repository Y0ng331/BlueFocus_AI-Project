# Meta 广告创建子技能

- **子技能ID**: meta_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "Meta"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 Meta (Facebook/Instagram) 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- Meta Marketing API: https://developers.facebook.com/docs/marketing-api/

## 创建层级结构
```
Campaign → Ad Set → Ad (Creative)
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 Meta Marketing API 字段规范：
   - Campaign 层级：`name`, `objective`, `status`, `special_ad_categories`, `buying_type`, `bid_strategy`, `daily_budget`, `lifetime_budget`
   - Ad Set 层级：`name`, `targeting` (含 geo_locations, age_min, age_max, genders, interests), `billing_event`, `optimization_goal`, `bid_amount`, `daily_budget`, `start_time`, `end_time`, `status`
   - Ad 层级：`name`, `creative` (含 title, body, image_hash/video_id, link_url, call_to_action_type), `status`
3. 校验枚举值合法性（如 objective: OUTCOME_AWARENESS, OUTCOME_TRAFFIC, OUTCOME_ENGAGEMENT, OUTCOME_LEADS, OUTCOME_APP_PROMOTION, OUTCOME_SALES）
4. targeting 字段的嵌套结构校验
5. 时间格式：ISO 8601 (YYYY-MM-DDTHH:MM:SS+0000)

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 调用 Meta Marketing API 创建 Campaign → 获取 campaign_id
3. 使用 campaign_id 创建 Ad Set → 获取 adset_id
4. 创建 Ad Creative → 获取 creative_id
5. 使用 adset_id + creative_id 创建 Ad
6. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
- 常见错误：
  - `(#100) Invalid parameter`: 检查字段名和值是否符合 API 规范
  - `(#2635) targeting spec invalid`: 检查 targeting 结构的嵌套格式
  - `(#1487534) Budget is too low`: 检查预算是否满足最低要求
  - `special_ad_categories required`: 必须提供（即使为空数组）
