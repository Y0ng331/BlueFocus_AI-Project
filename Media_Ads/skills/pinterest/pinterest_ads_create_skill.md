# Pinterest 广告创建子技能

- **子技能ID**: pinterest_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "Pinterest"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 Pinterest 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- Pinterest API v5: https://developers.pinterest.com/docs/api/v5/introduction

## 创建层级结构
```
Campaign → Ad Group → Ad (Pin Promotion)
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 Pinterest Ads API v5 字段规范：
   - Campaign 层级：`name`, `objective_type`, `status`, `daily_spend_cap`, `lifetime_spend_cap`, `start_time`, `end_time`
   - Ad Group 层级：`name`, `campaign_id`, `billable_event`, `bid_in_micro_currency`, `budget_in_micro_currency`, `targeting_spec` (含 GEO, AGE_BUCKET, GENDER, INTEREST, KEYWORD)
   - Ad (Pin) 层级：`name`, `ad_group_id`, `creative_type`, `pin_id`, `destination_url`, `tracking_urls`
3. 金额字段使用 micro currency 格式
4. 时间格式：ISO 8601

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 调用 Pinterest API 创建 Campaign → 获取 campaign_id
3. 使用 campaign_id 创建 Ad Group → 获取 ad_group_id
4. 创建/关联 Pin → 获取 pin_id
5. 使用 ad_group_id + pin_id 创建 Ad
6. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
