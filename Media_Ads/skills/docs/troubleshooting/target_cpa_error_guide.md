# Target CPA 报错指南

## 常见报错场景

### Google Ads
- **报错**: `BiddingError.INVALID_BID_STRATEGY_FOR_CAMPAIGN_TYPE`
- **原因**: TARGET_CPA 策略不适用于当前 Campaign 类型
- **解决**:
  - SEARCH Campaign → 支持 TARGET_CPA
  - DISPLAY Campaign → 支持 TARGET_CPA
  - VIDEO Campaign → 建议使用 MAXIMIZE_CONVERSIONS
  - SHOPPING Campaign → 使用 TARGET_ROAS 或 MAXIMIZE_CONVERSION_VALUE

- **报错**: `BiddingError.INVALID_BID_TOO_LARGE`
- **原因**: target_cpa_micros 值过大
- **解决**: 检查是否误将实际金额当作 micros 传入（应 × 1,000,000）

### TikTok
- **报错**: `bid value is invalid`
- **原因**: bid 值不在合理范围内
- **解决**:
  - 检查 bid 是否为正数
  - 检查 bid 是否超过 daily_budget
  - 确认 bid_type 与 optimization_goal 兼容

### Meta
- **报错**: `(#100) bid_amount is not valid for the selected optimization_goal`
- **原因**: bid_amount 与 optimization_goal 不兼容
- **解决**:
  - LINK_CLICKS → 支持 bid_amount
  - IMPRESSIONS → 支持 bid_amount
  - APP_INSTALLS → 建议使用 lowest_cost 而非固定 bid

## 字段兼容性矩阵

| 平台 | 出价策略 | 适用目标 |
|------|----------|----------|
| Google | TARGET_CPA | CONVERSIONS |
| Google | TARGET_ROAS | CONVERSION_VALUE |
| Google | MAXIMIZE_CONVERSIONS | 通用 |
| TikTok | BID_TYPE_CUSTOM | CPA, AEO, VO |
| TikTok | BID_TYPE_NO_BID | REACH, VIDEO_VIEWS |
| Meta | LOWEST_COST | 通用 |
| Meta | COST_CAP | APP_INSTALLS, CONVERSIONS |
