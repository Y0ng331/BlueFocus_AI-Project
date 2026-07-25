# AppLovin 广告字段元数据 (tbl_api_metadata)

数据来源: AdsWin X 字段对齐配置与字典底表.xlsx - AppLovin Sheet

共 77 个字段定义

---

| api_field_path | media | field_level | display_name | desc | data_type | allowed_values | is_active | is_mandatory | is_default | is_reference | is_cross_multiply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| campaign.id | applovin | campaign | Campaign ID | Campaign ID（系统生成） | Long |  | true | true | true | false | false |
| campaign.hashed_id | applovin | campaign | 外部 ID | 外部ID（等同于 Reporting API 的 campaign_id_external，等同于 {CAMPAIGN_ID} 宏）。Update 时 Ignored | String |  | true | false | false | false | false |
| campaign.name | applovin | campaign | Campaign 名称 | Campaign 名称 | String |  | true | true | true | false | false |
| campaign.type | applovin | campaign | Campaign 类型 | Campaign 类型。APP/WEB 选择影响后续必填字段 | single_select | APP, WEB | true | true | true | false | true |
| campaign.status | applovin | campaign | 状态 | 状态。Create 时 Ignored（系统默认 LIVE），Update 时控制启停 | single_select | LIVE, PAUSED | true | false | true | false | false |
| campaign.bidding_strategy | applovin | campaign | 出价策略 | 出价策略。APP 仅支持 target_goal_with_cpi_billing（CPI）；WEB 仅支持 auto_bidding_with_cpm_billing（CPM）。Update 时 Forbidden | single_select | target_goal_with_cpi_billing, auto_bidding_with_cpm_billing | true | true | true | false | true |
| campaign.budget | applovin | campaign | 预算设置 | 预算设置（Budget 子对象） | Budget |  | true | true | true | false | false |
| campaign.budget.daily_budget_for_all_countries | applovin | campaign | 每日预算-全局 | 全局每日预算（美元） | Decimal |  | true | true | true | false | false |
| campaign.budget.country_level_budgets | applovin | campaign | 按国家预算 | 按国家设置预算（替代全局）。格式：{country_code: budget} | String |  | true | false | false | false | true |
| campaign.goal | applovin | campaign | 优化目标 | 优化目标设置（Goal 子对象） | Goal |  | true | true | true | false | false |
| campaign.goal.goal_type | applovin | campaign | 优化目标类型 | 优化目标类型。CPI=每次安装(APP only, <$200); CPE=每次事件(<$500); CPP=每次购买(<$500); AD_ROAS=广告ROAS(APP only, >10%); CHK_ROAS=IAP ROAS(>1%); BLD_ROAS=混合ROAS(APP only, >5%) | single_select |  | true | true | true | false | true |
| campaign.goal.goal_value_for_all_countries | applovin | campaign | 优化目标值-全局 | 全局目标值。CPI/CPE/CPP 单位=美元；ROAS 类型单位=百分比 (1=100%) | Decimal |  | true | true | true | false | false |
| campaign.goal.event_target | applovin | campaign | 自定义事件名 | 自定义事件名（仅 CPE 类型时使用） | String |  | true | false | false | false | false |
| campaign.goal.country_level_goals | applovin | campaign | 按国家目标 | 按国家设置目标值（替代全局）。格式：{country_code: goal_value} | String |  | true | false | false | false | true |
| campaign.targeting | applovin | campaign | 定向列表 | 国家/地区定向列表（Targeting 子对象数组） | Targeting[] |  | true | true | true | false | true |
| campaign.targeting.country_code | applovin | campaign | 国家代码 | ISO 3166-1 alpha-2 国家代码（如 US, CN, JP） | String |  | true | true | true | false | true |
| campaign.targeting.region_codes | applovin | campaign | 州代码 | 美国州代码（仅 US 定向时使用） | String[] |  | true | false | false | false | true |
| campaign.targeting.metro_names | applovin | campaign | 大都市区 | 美国大都市区（不可与 region_codes 同用） | String[] |  | true | false | false | false | true |
| campaign.start_date | applovin | campaign | 开始日期 | 开始日期 (ISO 8601 UTC)。Update 时 Forbidden | String |  | true | true | true | false | false |
| campaign.end_date | applovin | campaign | 结束日期 | 结束日期 (ISO 8601 UTC)。不设则持续投放 | String |  | true | false | false | false | false |
| campaign.created_at | applovin | campaign | 创建时间 | 创建时间 (ISO 8601 UTC)，系统管理 | String |  | true | false | false | false | false |
| campaign.platform | applovin | campaign | 平台 | 平台 (APP 专属)。Update 时 Forbidden | single_select | android, ios | true | true | true | false | true |
| campaign.package_name | applovin | campaign | 包名 | 包名 (APP 专属)，如 com.example.app | String |  | true | true | true | false | false |
| campaign.itunes_id | applovin | campaign | iTunes ID | iTunes ID (APP-iOS 专属) | Integer |  | true | false | false | false | false |
| campaign.tracking | applovin | campaign | 追踪设置 | 追踪设置 (APP 专属，Tracking 子对象) | Tracking |  | true | true | true | false | false |
| campaign.tracking.tracking_method | applovin | campaign | 追踪方法 | 归因追踪商。Update 时 Ignored | single_select | ADJUST, APPSFLYER, APSALAR, BRANCH, KOCHAVA, TENJIN | true | true | true | false | false |
| campaign.tracking.click_url | applovin | campaign | 点击追踪 URL | 点击追踪 URL (APP 专属) | URL |  | true | true | true | false | false |
| campaign.tracking.impression_url | applovin | campaign | 展示追踪 URL | 展示追踪 URL (APP 专属) | URL |  | true | true | true | false | false |
| campaign.is_composite_banner_enabled | applovin | campaign | 自动生成 Banner | 自动生成 banner (APP 专属) | Boolean |  | true | false | false | false | false |
| campaign.website_url | applovin | campaign | 目标网页 URL | 目标网页 URL (WEB 专属) | URL |  | true | true | true | false | false |
| campaign.catalog_id | applovin | campaign | Catalog ID | 动态广告目录 ID (WEB 专属) | String |  | true | false | false | false | false |
| campaign.variant_set_id | applovin | campaign | Variant Set ID | 动态广告变体集 ID (WEB 专属) | String |  | true | false | false | false | false |
| campaign.is_dynamic_ads_enabled | applovin | campaign | 启用动态广告 | 是否启用动态广告 (WEB 专属) | Boolean |  | true | false | false | false | false |
| creative_set.id | applovin | creative_set | Creative Set ID | Creative Set ID。Update 时 Required | String |  | true | true | true | false | false |
| creative_set.hashed_id | applovin | creative_set | 外部 ID | 外部ID（等同于 Reporting API 的 creative_set_id，等同于 {CREATIVE_SET_ID} 宏） | String |  | true | false | false | false | false |
| creative_set.name | applovin | creative_set | Creative Set 名称 | Creative Set 名称。Create Required, Update Optional | String |  | true | true | true | false | false |
| creative_set.type | applovin | creative_set | Creative Set 类型 | 类型。Create/Update 均 Required | single_select | APP, WEB | true | true | true | false | true |
| creative_set.status | applovin | creative_set | Creative Set 状态 | 状态。Create Optional, Update Optional (WEB Create Ignored) | single_select | LIVE, PAUSED | true | false | true | false | false |
| creative_set.campaign_id | applovin | creative_set | 所属 Campaign ID | 所属 Campaign ID。Create/Update 均 Required | String |  | true | true | true | false | false |
| creative_set.assets | applovin | creative_set | 素材列表 | 包含的素材列表。Create Required, Update Optional | CreativeSetAsset[] |  | true | true | true | false | true |
| creative_set.version | applovin | creative_set | Creative Set 版本 | 版本。V1=单资产，V2=多资产。Create/Update 均 Ignored（APP 专属） | single_select | V1, V2 | true | false | false | false | false |
| creative_set.countries | applovin | creative_set | 投放国家 | 投放国家（APP 专属） | String[] |  | true | false | false | false | true |
| creative_set.languages | applovin | creative_set | 投放语言 | 投放语言（APP 专属） | Language[] |  | true | false | false | false | true |
| creative_set.product_page | applovin | creative_set | 产品页 | iOS 自定义产品页 / Android 商品详情（APP 专属） | String |  | true | false | false | false | true |
| creative_set.creative_set_url | applovin | creative_set | Creative Set URL | 覆盖 Campaign 级别 URL（WEB 专属） | URL |  | true | false | false | false | false |
| creative_set.assets.id | applovin | creative_set_asset | CreativeSetAsset ID | Asset ID（创建时 Required） | String |  | true | true | true | false | true |
| creative_set.assets.name | applovin | creative_set_asset | CreativeSetAsset 名称 | 素材名称 | String |  | true | true | true | false | false |
| creative_set.assets.status | applovin | creative_set_asset | CreativeSetAsset 状态 | CreativeSetAsset 状态 | single_select | IN_REVIEW, REJECTED, ACTIVE, PAUSED, UNKNOWN | true | false | true | false | false |
| creative_set.assets.type | applovin | creative_set_asset | CreativeSetAsset 类型 | CreativeSetAsset 类型 | single_select | VID_LONG_P, VID_SHORT_P, HOSTED_HTML, IMG_BANNER, IMG_INTER_P | true | true | true | false | true |
| creative_set.assets.url | applovin | creative_set_asset | CreativeSetAsset URL | CreativeSetAsset 素材 URL | URL |  | true | true | true | false | false |
| asset.id | applovin | asset | Asset ID | Asset ID | String |  | true | true | true | false | false |
| asset.name | applovin | asset | 素材名称 | 素材名称 | String |  | true | true | true | false | false |
| asset.asset_type | applovin | asset | 素材类型 | 素材类型。VID_LONG_P=长视频, VID_SHORT_P=短视频, HOSTED_HTML=HTML5, IMG_BANNER=Banner图片, IMG_INTER_P=插页图片 | single_select | VID_LONG_P, VID_SHORT_P, HOSTED_HTML, IMG_BANNER, IMG_INTER_P | true | true | true | false | true |
| asset.resource_type | applovin | asset | 资源类型 | 资源类型 | single_select | IMAGE, VIDEO, HTML | true | true | true | false | false |
| asset.status | applovin | asset | Asset 状态 | Asset 状态。IN_REVIEW=审核中, REJECTED=被拒, ACTIVE=活跃, PAUSED=暂停 | single_select | IN_REVIEW, REJECTED, ACTIVE, PAUSED | true | false | true | false | false |
| asset.url | applovin | asset | 素材 URL | 素材 URL | URL |  | true | true | true | false | false |
| asset.upload_time | applovin | asset | 上传时间 | 上传时间 | String |  | true | false | false | false | false |
| asset.violation_reasons | applovin | asset | 违规原因 | 拒绝原因（REJECTED 时） | String[] |  | true | false | false | false | false |
| asset_upload_detail.id | applovin | asset_upload_detail | AssetUploadDetail ID | Asset ID（上传结果） | String |  | true | true | true | false | false |
| asset_upload_detail.name | applovin | asset_upload_detail | AssetUploadDetail 文件名 | 文件名 | String |  | true | true | true | false | false |
| asset_upload_detail.file_status | applovin | asset_upload_detail | 文件状态 | 文件上传状态 | single_select | PENDING, FAILURE, SUCCESS | true | true | true | false | false |
| asset_upload_detail.resource_type | applovin | asset_upload_detail | 资源类型-上传 | 资源类型（上传结果） | single_select | IMAGE, VIDEO, HTML | true | true | true | false | false |
| asset_upload_detail.url | applovin | asset_upload_detail | 上传后 URL | 上传后 URL | URL |  | true | true | true | false | false |
| asset_upload_detail.uploadTime | applovin | asset_upload_detail | 上传时间-详情 | 上传时间 | String |  | true | false | false | false | false |
| asset_upload_detail.error_message | applovin | asset_upload_detail | 失败原因 | 失败原因 | String |  | true | false | false | false | false |
| asset_upload_summary.total | applovin | asset_upload_summary | 总资产数 | 总资产数 | Integer |  | true | true | true | false | false |
| asset_upload_summary.success | applovin | asset_upload_summary | 成功数 | 成功数 | Integer |  | true | true | true | false | false |
| asset_upload_summary.pending | applovin | asset_upload_summary | 处理中数 | 处理中数 | Integer |  | true | true | true | false | false |
| asset_upload_summary.failed | applovin | asset_upload_summary | 失败数 | 失败数 | Integer |  | true | true | true | false | false |
| catalog.id | applovin | catalog | Catalog ID | 目录 ID（WEB 专属） | String |  | true | true | true | false | false |
| catalog.name | applovin | catalog | 目录名称 | 目录名称 | String |  | true | true | true | false | false |
| catalog.variant_sets | applovin | catalog | 变体集列表 | 变体集列表 | VariantSet[] |  | true | true | true | false | false |
| variant_set.id | applovin | variant_set | Variant Set ID | 变体集 ID | String |  | true | true | true | false | false |
| variant_set.name | applovin | variant_set | 变体集名称 | 变体集名称 | String |  | true | true | true | false | false |
| variant_set.catalog_id | applovin | variant_set | 所属 Catalog ID | 所属目录 ID | String |  | true | true | true | false | false |
| variant_set.total_variants | applovin | variant_set | 变体数 | 产品变体数量 | Integer |  | true | true | true | false | false |
| variant_set.total_items | applovin | variant_set | 商品数 | 唯一商品数量 | Integer |  | true | true | true | false | false |
