# Moloco 广告创建子技能

- **子技能ID**: moloco_ads_create_skill
- **父技能ID**: adswin_root_skill
- **触发条件**: `active_media == "Moloco"` 时，由 adswin_root_skill 在 7.0 校验与创建阶段调用

## 技能说明
负责 Moloco 平台的广告创建前置校验、接口请求与纠错自愈。

## 官方 API 文档
- Moloco Cloud DSP API: https://developer.moloco.cloud/reference/dspapi_listadaccounts-1

## 创建层级结构
```
Campaign → Ad Group → Creative
```

## 前置校验规范
1. 读取 state 中存储的广告创建结构 JSON
2. 对齐 Moloco DSP API 字段规范
3. 校验必填字段完整性
4. 校验枚举值合法性

## 创建执行流程
1. 按 Campaign Name 进行 Group By
2. 调用 Moloco API 创建 Campaign → 获取 campaign_id
3. 使用 campaign_id 级联创建 Ad Group → 获取 ad_group_id
4. 使用 ad_group_id 级联创建 Creative
5. 所有 SDK 调用必须携带 `context={"table_id": table_id, "record_id": record.record_id}`

## 纠错自愈
- 非常用字段报错：查询 `docs/troubleshooting/` 目录，尝试自动修正（上限 2 次）
- 常用字段报错：立即中断，将报错翻译为业务大白话告知用户
