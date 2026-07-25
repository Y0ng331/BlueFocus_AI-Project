# Snapchat 广告创建子技能

- **子技能ID**: snapchat_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "Snapchat"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 Snapchat 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- Snapchat Marketing API: https://developers.snap.com/api/marketing-api/Ads-API/introduction

## 创建层级结构
```
Campaign → Ad Squad → Ad (Creative)
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 Snapchat Ads API 字段规范：
   - Campaign 层级：`name`, `objective`, `status`, `daily_budget_micro`, `start_time`, `end_time`
   - Ad Squad 层级：`name`, `type`, `placement_v2`, `billing_event`, `bid_micro`, `daily_budget_micro`, `optimization_goal`, `targeting` (含 geos, demographics, interests)
   - Ad (Creative) 层级：`name`, `creative_id`, `type`, `status`
3. 金额字段使用 micro 格式（实际金额 × 1,000,000）
4. 时间格式：ISO 8601

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 调用 Snapchat API 创建 Campaign → 获取 campaign_id
3. 使用 campaign_id 创建 Ad Squad → 获取 ad_squad_id
4. 创建 Creative → 获取 creative_id
5. 使用 ad_squad_id + creative_id 创建 Ad
6. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
