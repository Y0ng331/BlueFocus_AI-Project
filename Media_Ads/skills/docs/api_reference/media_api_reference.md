# 媒体 API 参考文档

本文档汇总所有支持的广告媒体平台官方 API 文档入口，供 Agent 在创建广告时查询字段规范、排查报错。

---

## TikTok
- **平台标识**: `tiktok`
- **API 版本**: v1.3
- **官方文档**: https://business-api.tiktok.com/portal/docs/api-reference/v1.3
- **创建层级**: Campaign → Ad Group → Ad
- **金额格式**: 实际金额（非 micros）
- **时间格式**: "YYYY-MM-DD HH:MM:SS" (UTC+0)

---

## Google Ads
- **平台标识**: `google`
- **API 版本**: v22
- **官方文档**: https://developers.google.com/google-ads/api/fields/v22/ad_group
- **创建层级**: Campaign (+ Budget) → Ad Group → Ad Group Ad
- **金额格式**: micros（实际金额 × 1,000,000）
- **时间格式**: "YYYY-MM-DD"

---

## Meta (Facebook/Instagram)
- **平台标识**: `meta`
- **API 版本**: Marketing API (最新版)
- **官方文档**: https://developers.facebook.com/docs/marketing-api/
- **创建层级**: Campaign → Ad Set → Ad (+ Creative)
- **金额格式**: 以分为单位（美元则为美分）
- **时间格式**: ISO 8601 "YYYY-MM-DDTHH:MM:SS+0000"

---

## Applovin (MAX)
- **平台标识**: `applovin`
- **官方文档**: https://support.axon.ai/en/max/reporting-apis/revenue-reporting-api
- **说明**: Applovin 主要通过 MAX 平台进行广告变现和投放管理

---

## Pinterest
- **平台标识**: `pinterest`
- **API 版本**: v5
- **官方文档**: https://developers.pinterest.com/docs/api/v5/introduction
- **创建层级**: Campaign → Ad Group → Ad (Pin Promotion)
- **金额格式**: micro currency（实际金额 × 1,000,000）
- **时间格式**: ISO 8601

---

## Snapchat
- **平台标识**: `snapchat`
- **官方文档**: https://developers.snap.com/api/marketing-api/Ads-API/introduction
- **创建层级**: Campaign → Ad Squad → Ad (+ Creative)
- **金额格式**: micro（实际金额 × 1,000,000）
- **时间格式**: ISO 8601

---

## Moloco
- **平台标识**: `moloco`
- **官方文档**: https://developer.moloco.cloud/reference/dspapi_listadaccounts-1
- **创建层级**: Campaign → Ad Group → Creative
- **说明**: Moloco Cloud DSP API

---

## 使用指引

### 何时查阅本文档
1. **非常用字段校验**：当 state 中的媒体创建字段无法对齐用户提及的某字段时，查阅对应平台 API 文档寻找官方字段定义
2. **报错排查**：当 API 调用返回 Exception 时，根据报错信息查阅官方文档确认字段格式/枚举值要求
3. **字段格式确认**：确认金额格式（micros vs 实际金额）、时间格式、枚举值范围等

### 查阅优先级
1. 首先检查 `docs/troubleshooting/` 目录下是否有现成的报错对照文件
2. 其次查阅本文档中对应平台的官方 API 链接
3. 如仍无法解决，汇报给用户并提供报错详情
