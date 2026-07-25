# Google 广告创建子技能

- **子技能ID**: google_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "Google"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 Google Ads 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- Google Ads API Fields v22: https://developers.google.com/google-ads/api/fields/v22/ad_group

## 创建层级结构
```
Campaign → Ad Group → Ad (Ad Group Ad + Ad Creative)
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 Google Ads API 字段规范：
   - Campaign 层级：`campaign.name`, `campaign.advertising_channel_type`, `campaign.bidding_strategy_type`, `campaign_budget.amount_micros`, `campaign.status`, `campaign.start_date`, `campaign.end_date`, `campaign.geo_target_type_setting`
   - Ad Group 层级：`ad_group.name`, `ad_group.type`, `ad_group.cpc_bid_micros`, `ad_group.status`, `ad_group.target_cpa_micros`
   - Ad 层级：`ad_group_ad.ad.responsive_search_ad`, `ad_group_ad.ad.responsive_display_ad`, `ad_group_ad.ad.final_urls`, `ad_group_ad.ad.headlines`, `ad_group_ad.ad.descriptions`
3. 校验枚举值合法性（如 advertising_channel_type: SEARCH, DISPLAY, SHOPPING, VIDEO, PERFORMANCE_MAX 等）
4. 金额字段必须使用 micros 格式（实际金额 × 1,000,000）
5. 日期格式：YYYY-MM-DD

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 创建 Campaign Budget → 获取 budget_resource_name
3. 创建 Campaign（关联 budget）→ 获取 campaign_resource_name
4. 创建 Ad Group → 获取 ad_group_resource_name
5. 创建 Ad Group Ad（含 Creative）
6. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
- 常见错误：
  - `INVALID_ARGUMENT`: 检查字段格式（特别是 micros 转换）
  - `BIDDING_ERROR`: 检查 bidding_strategy_type 与 campaign type 是否兼容
  - `BUDGET_ERROR`: 检查预算是否满足最低要求
  - `target_cpa_error`: 参见 `docs/troubleshooting/target_cpa_error_guide.md`
