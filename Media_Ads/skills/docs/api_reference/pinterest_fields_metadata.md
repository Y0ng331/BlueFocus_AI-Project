# Pinterest 广告字段元数据 (tbl_api_metadata)

数据来源: AdsWin X 字段对齐配置与字典底表.xlsx - Pinterest Sheet

共 109 个字段定义

---

| api_field_path | media | field_level | display_name | desc | data_type | allowed_values | is_active | is_mandatory | is_default | is_reference | is_cross_multiply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| campaign.ad_account_id | pinterest | campaign | 广告账户 ID | 广告账户 ID，Path Parameter。格式约束：≤18 字符，正则 ^\d+$ | String (≤18 chars, ^\d+$) |  | true | true | true | false | false |
| campaign.name | pinterest | campaign | Campaign 名称 | Campaign 名称，Request Body 必填 | String |  | true | true | true | false | false |
| campaign.objective_type | pinterest | campaign | 优化目标类型 | 优化目标类型。Request Body 必填。枚举值：AWARENESS=品牌认知, CONSIDERATION=考虑, VIDEO_VIEW=视频播放, WEB_CONVERSIONS=网页转化, CATALOG_SALES=目录销售, WEB_SESSIONS=网页会话 | single_select | AWARENESS, CONSIDERATION, VIDEO_VIEW, WEB_CONVERSIONS, CATALOG_SALES, WEB_SESSIONS | true | true | true | false | true |
| campaign.status | pinterest | campaign | 状态 | 状态。ACTIVE=活跃, PAUSED=暂停, ARCHIVED=归档, DRAFT=草稿, DELETED_DRAFT=已删除草稿 | single_select | ACTIVE, PAUSED, ARCHIVED, DRAFT, DELETED_DRAFT | true | false | true | false | false |
| campaign.lifetime_spend_cap | pinterest | campaign | 总预算 | 总预算（microcurrency）。CBO Campaign 时必填 | Integer |  | true | false | false | false | false |
| campaign.daily_spend_cap | pinterest | campaign | 日预算 | 日预算（microcurrency）。CBO Campaign 时必填 | Integer |  | true | false | false | false | false |
| campaign.order_line_id | pinterest | campaign | 发票行 ID | 发票行 ID | String |  | true | false | false | false | false |
| campaign.tracking_urls | pinterest | campaign | 追踪 URLs | 第三方追踪 URL（含 impression, click, engagement, buyable_button, audience_verification） | Object |  | true | false | false | false | false |
| campaign.start_time | pinterest | campaign | 开始时间 | 开始时间（Unix 秒） | Integer |  | true | false | false | false | false |
| campaign.end_time | pinterest | campaign | 结束时间 | 结束时间（Unix 秒） | Integer |  | true | false | false | false | false |
| campaign.is_ltv_optimized | pinterest | campaign | LTV 优化 | LTV 优化 | Boolean |  | true | false | false | false | false |
| campaign.is_flexible_daily_budgets | pinterest | campaign | 弹性日预算 | 弹性日预算 | Boolean |  | true | false | false | false | false |
| campaign.is_automated_campaign | pinterest | campaign | 自动化 Campaign | 自动化 Campaign | Boolean |  | true | false | false | false | false |
| campaign.default_ad_group_budget_in_micro_currency | pinterest | campaign | 默认 Ad Group 预算 | CBO 转非 CBO 时的默认 Ad Group 预算 | Integer |  | true | false | false | false | false |
| campaign.is_campaign_budget_optimization | pinterest | campaign | 是否 CBO | 是否 CBO（Campaign Budget Optimization）。true 时 lifetime_spend_cap / daily_spend_cap 必填 | Boolean |  | true | false | false | false | false |
| campaign.is_performance_plus | pinterest | campaign | Performance+ 模式 | Performance+ 模式 | Boolean |  | true | false | false | false | false |
| campaign.is_top_of_search | pinterest | campaign | 搜索置顶 | 搜索置顶 | Boolean |  | true | false | false | false | false |
| campaign.bid_options | pinterest | campaign | 出价乘数设置 | 出价乘数设置（age_bucket, app_type, audience, gender, placement, frequency 等） | Object |  | true | false | false | false | true |
| campaign.intended_promotion_type | pinterest | campaign | 推广类型 | 推广类型（如 LEGACY） | String |  | true | false | false | false | false |
| campaign.tracking_urls.impression | pinterest | campaign | 展示追踪 URL | 展示追踪 URL（tracking_urls 子字段） | URL |  | true | false | false | false | false |
| campaign.tracking_urls.click | pinterest | campaign | 点击追踪 URL | 点击追踪 URL（tracking_urls 子字段） | URL |  | true | false | false | false | false |
| ad_group.ad_account_id | pinterest | ad_group | 广告账户 ID | 广告账户 ID，Path Parameter | String (≤18 chars, ^\d+$) |  | true | true | true | false | false |
| ad_group.name | pinterest | ad_group | Ad Group 名称 | Ad Group 名称，Request Body 必填 | String |  | true | true | true | false | false |
| ad_group.campaign_id | pinterest | ad_group | 所属 Campaign ID | 所属 Campaign ID，Request Body 必填 | String |  | true | true | true | true | false |
| ad_group.billable_event | pinterest | ad_group | 计费事件类型 | 计费事件类型。Request Body 必填。枚举值：CLICKTHROUGH=点击, IMPRESSION=展示, VIDEO_V_50_MRC=视频50%播放 | single_select | CLICKTHROUGH, IMPRESSION, VIDEO_V_50_MRC | true | true | true | false | true |
| ad_group.status | pinterest | ad_group | 状态 | Ad Group 状态 | String |  | true | false | true | false | false |
| ad_group.auto_targeting_enabled | pinterest | ad_group | 扩展定向 | 扩展定向（自动扩展受众） | Boolean |  | true | false | false | false | false |
| ad_group.budget_type | pinterest | ad_group | 预算类型 | 预算类型：DAILY=日预算, LIFETIME=总预算, CBO_ADGROUP=CBO Ad Group | single_select | DAILY, LIFETIME, CBO_ADGROUP | true | false | false | false | true |
| ad_group.budget_in_micro_currency | pinterest | ad_group | 预算金额 | 预算（microcurrency）。非 CBO Campaign 时必填 | Integer |  | true | false | false | false | false |
| ad_group.bid_in_micro_currency | pinterest | ad_group | 出价金额 | 出价（microcurrency）。特定 objective/billable_event 组合时必填 | Integer |  | true | false | false | false | false |
| ad_group.bid_multiplier | pinterest | ad_group | 出价乘数 | 出价乘数 | Number |  | true | false | false | false | false |
| ad_group.bid_strategy_type | pinterest | ad_group | 出价策略 | 出价策略：AUTOMATIC_BID=自动出价, MAX_BID=最高出价, TARGET_AVG=目标平均出价 | single_select | AUTOMATIC_BID, MAX_BID, TARGET_AVG | true | false | false | false | true |
| ad_group.pacing_delivery_type | pinterest | ad_group | 投放节奏 | 投放节奏：STANDARD=标准 | single_select | STANDARD | true | false | false | false | false |
| ad_group.start_time | pinterest | ad_group | 开始时间 | 开始时间（Unix 秒） | Integer |  | true | false | false | false | false |
| ad_group.end_time | pinterest | ad_group | 结束时间 | 结束时间（Unix 秒） | Integer |  | true | false | false | false | false |
| ad_group.lifetime_frequency_cap | pinterest | ad_group | 30天频次上限 | 30 天频次上限 | Integer |  | true | false | false | false | false |
| ad_group.placement_group | pinterest | ad_group | 投放位置 | 投放位置：ALL=全部 | single_select | ALL | true | false | false | false | false |
| ad_group.is_creative_optimization | pinterest | ad_group | 素材优化 | 素材优化（自动挑选表现最佳的素材） | Boolean |  | true | false | false | false | false |
| ad_group.targeting_spec | pinterest | ad_group | 定向设置 | 定向设置（包含 AGE_BUCKET, APPTYPE, AUDIENCE_*, GENDER, GEO, INTEREST, LOCALE, LOCATION, SHOPPING_RETARGETING 等子字段） | Object |  | true | false | false | false | true |
| ad_group.optimization_goal_metadata | pinterest | ad_group | 优化目标元数据 | 优化目标元数据。objective_type=WEB_CONVERSIONS 时必填 | Object |  | true | false | false | false | false |
| ad_group.frequency_goal_metadata | pinterest | ad_group | 频次目标 | 频次目标（frequency, timerange=THIRTY_DAY） | Object |  | true | false | false | false | false |
| ad_group.scrollup_goal_metadata | pinterest | ad_group | Scroll-up 目标 | Scroll-up 目标（scrollup_goal_value_in_micro_currency） | Object |  | true | false | false | false | false |
| ad_group.tracking_urls | pinterest | ad_group | 追踪 URLs | 第三方追踪 URL | Object |  | true | false | false | false | false |
| ad_group.targeting_template_ids | pinterest | ad_group | 定向模板 ID 列表 | 定向模板 ID 列表 | String[] |  | true | false | false | false | false |
| ad_group.customer_segment_id | pinterest | ad_group | 客户细分 ID | 客户细分 ID | String |  | true | false | false | false | false |
| ad_group.promotion_id | pinterest | ad_group | 促销 ID（单个） | 促销 ID（单个） | String |  | true | false | false | false | false |
| ad_group.promotion_ids | pinterest | ad_group | 促销 ID（多个） | 促销 ID（多个） | String[] |  | true | false | false | false | false |
| ad_group.promotion_application_level | pinterest | ad_group | 促销应用层级 | 促销应用层级：ITEM=商品级 | single_select | ITEM | true | false | false | false | false |
| ad_group.feed_profile_id | pinterest | ad_group | Feed Profile ID | Feed Profile ID（购物广告使用） | String |  | true | false | false | false | false |
| ad_group.placement_traffic_type | pinterest | ad_group | 流量类型 | 流量类型：ALL=全部 | single_select | ALL | true | false | false | false | false |
| ad_group.is_local_inventory | pinterest | ad_group | 本地库存广告 | 本地库存广告 | Boolean |  | true | false | false | false | false |
| ad_group.local_inventory_radius_in_miles | pinterest | ad_group | 本地库存半径 | 本地库存半径（英里） | Number |  | true | false | false | false | false |
| ad.ad_account_id | pinterest | ad | 广告账户 ID | 广告账户 ID，Path Parameter | String (≤18 chars, ^\d+$) |  | true | true | true | false | false |
| ad.ad_group_id | pinterest | ad | 所属 Ad Group ID | 所属 Ad Group ID，Request Body 必填 | String |  | true | true | true | true | false |
| ad.pin_id | pinterest | ad | Pin ID | 关联的 Pin ID，Request Body 必填 | String |  | true | true | true | false | false |
| ad.creative_type | pinterest | ad | 素材类型 | 素材类型。Request Body 必填。枚举值：REGULAR=常规, VIDEO=视频, SHOPPING=购物, CAROUSEL=轮播, MAX_VIDEO=最大化视频, COLLECTION=合集, IDEA=创意, SHOWCASE=展示, QUIZ=问答 | single_select | REGULAR, VIDEO, SHOPPING, CAROUSEL, MAX_VIDEO, COLLECTION, IDEA, SHOWCASE, QUIZ | true | true | true | false | true |
| ad.name | pinterest | ad | 广告名称 | 广告名称 | String |  | true | false | true | false | false |
| ad.status | pinterest | ad | 状态 | 广告状态 | String |  | true | false | true | false | false |
| ad.destination_url | pinterest | ad | 目标 URL | 目标 URL | URL |  | true | false | false | false | false |
| ad.android_deep_link | pinterest | ad | Android Deep Link | Android 深度链接 | URL |  | true | false | false | false | false |
| ad.ios_deep_link | pinterest | ad | iOS Deep Link | iOS 深度链接 | URL |  | true | false | false | false | false |
| ad.carousel_android_deep_links | pinterest | ad | 轮播 Android Deep Links | 轮播 Android 深度链接 | String[] |  | true | false | false | false | false |
| ad.carousel_ios_deep_links | pinterest | ad | 轮播 iOS Deep Links | 轮播 iOS 深度链接 | String[] |  | true | false | false | false | false |
| ad.carousel_destination_urls | pinterest | ad | 轮播目标 URLs | 轮播目标 URL | String[] |  | true | false | false | false | false |
| ad.click_tracking_url | pinterest | ad | 点击追踪 URL | 点击追踪 URL | URL |  | true | false | false | false | false |
| ad.view_tracking_url | pinterest | ad | 展示追踪 URL | 展示追踪 URL | URL |  | true | false | false | false | false |
| ad.customizable_cta_type | pinterest | ad | CTA 按钮类型 | CTA 按钮类型：LEARN_MORE 等 | String |  | true | false | false | false | false |
| ad.tracking_urls | pinterest | ad | 追踪 URLs | 第三方追踪 | Object |  | true | false | false | false | false |
| ad.disclosure_type | pinterest | ad | 披露类型 | 披露类型：MED_GUIDE=医疗指南 | single_select | MED_GUIDE | true | false | false | false | false |
| ad.disclosure_url | pinterest | ad | 披露 URL | 披露 URL | URL |  | true | false | false | false | false |
| ad.grid_click_type | pinterest | ad | 网格点击类型 | 网格点击类型：CLOSEUP=放大查看 | single_select | CLOSEUP | true | false | false | false | false |
| ad.collections_header_type | pinterest | ad | 合集头部类型 | 合集头部类型：SHOP_THIS_COLLECTION=购买此合集 | single_select | SHOP_THIS_COLLECTION | true | false | false | false | false |
| ad.is_carting | pinterest | ad | 购物车功能 | 购物车功能 | Boolean |  | true | false | false | false | false |
| ad.is_collage_single_destination | pinterest | ad | 拼贴单一目标 | 拼贴单一目标 | Boolean |  | true | false | false | false | false |
| ad.is_collage_accepted_terms | pinterest | ad | 拼贴接受条款 | 拼贴接受条款 | Boolean |  | true | false | false | false | false |
| ad.is_pin_deleted | pinterest | ad | Pin 已删除 | Pin 是否已删除 | Boolean |  | true | false | false | false | false |
| ad.is_removable | pinterest | ad | 可移除 | 是否可移除 | Boolean |  | true | false | false | false | false |
| ad.lead_form_id | pinterest | ad | Lead 表单 ID | Lead 表单 ID | String |  | true | false | false | false | false |
| ad.quiz_pin_data | pinterest | ad | 问答广告数据 | 问答广告数据 | Object |  | true | false | false | false | false |
| ad.collection_items_destination_url_template | pinterest | ad | 合集商品 URL 模板 | 合集商品目标 URL 模板 | String |  | true | false | false | false | false |
| ad_group.ext_features | pinterest | ad_group | 扩展功能 | 扩展功能（enabled: TRENDS 等） | Object |  | true | false | false | false | true |
| ad_group.frequency_goal_metadata.frequency | pinterest | ad_group | 频次 | 频次 | Integer |  | true | false | false | false | true |
| ad_group.frequency_goal_metadata.timerange | pinterest | ad_group | 时间范围 | 时间范围：THIRTY_DAY | String |  | true | false | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata | pinterest | ad_group | 转化标签元数据 | 转化标签元数据 | Object |  | true | true | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.attribution_windows | pinterest | ad_group | 归因窗口 | 归因窗口（click_window_days, engagement_window_days, view_window_days） | Object |  | true | false | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.conversion_event | pinterest | ad_group | 转化事件 | 转化事件：PAGE_VISIT 等 | String |  | true | true | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.conversion_tag_id | pinterest | ad_group | 转化标签 ID | 转化标签 ID | String |  | true | true | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.cpa_goal_value_in_micro_currency | pinterest | ad_group | CPA 目标值 | CPA 目标值 | String |  | true | false | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.is_roas_optimized | pinterest | ad_group | 是否 ROAS 优化 | 是否 ROAS 优化 | Boolean |  | true | false | false | false | true |
| ad_group.optimization_goal_metadata.conversion_tag_v3_goal_metadata.reporting_event | pinterest | ad_group | 报告事件 | 报告事件 | String |  | true | false | false | false | true |
| ad_group.performance_plus_campaign_settings | pinterest | ad_group | Performance+ 设置 | Performance+ 设置 | Object |  | true | false | false | false | true |
| ad_group.performance_plus_campaign_settings.boost_prospecting_ad_group_bid | pinterest | ad_group | 提升拉新出价 | 提升拉新出价 | Boolean |  | true | false | false | false | true |
| ad_group.performance_plus_campaign_settings.pinner_list_exclusions | pinterest | ad_group | 排除用户列表 | 排除用户列表 | String[] |  | true | false | false | false | true |
| ad_group.scrollup_goal_metadata.scrollup_goal_value_in_micro_currency | pinterest | ad_group | Scroll-up 目标值 | 目标值 | String |  | true | false | false | false | true |
| ad_group.targeting_spec.AGE_BUCKET | pinterest | ad_group | 年龄段 | 年龄段 | String[] | 18-24, 25-34, 35-44, 45-54, 55-64, 65+ | true | false | false | false | true |
| ad_group.targeting_spec.APPTYPE | pinterest | ad_group | 设备类型 | 设备类型 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.AUDIENCE_EXCLUDE | pinterest | ad_group | 排除受众 | 排除受众 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.AUDIENCE_INCLUDE | pinterest | ad_group | 包含受众 | 包含受众 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.GENDER | pinterest | ad_group | 性别 | 性别 | String[] | MALE, FEMALE, UNKNOWN | true | false | false | false | true |
| ad_group.targeting_spec.GEO | pinterest | ad_group | 地域包含 | 地域包含 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.GEO_EXCLUDE | pinterest | ad_group | 地域排除 | 地域排除 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.INTEREST | pinterest | ad_group | 兴趣 | 兴趣 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.LOCALE | pinterest | ad_group | 语言区域 | 语言区域 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.LOCATION | pinterest | ad_group | 位置包含 | 位置包含 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.LOCATION_EXCLUDE | pinterest | ad_group | 位置排除 | 位置排除 | String[] |  | true | false | false | false | true |
| ad_group.targeting_spec.MAXIMUM_AGE | pinterest | ad_group | 最大年龄 | 最大年龄 | String |  | true | false | false | false | true |
| ad_group.targeting_spec.MINIMUM_AGE | pinterest | ad_group | 最小年龄 | 最小年龄 | String |  | true | false | false | false | true |
| ad_group.targeting_spec.SHOPPING_RETARGETING | pinterest | ad_group | 购物再营销 | 购物再营销 | Object[] |  | true | false | false | false | true |
| ad_group.targeting_spec.TARGETING_STRATEGY | pinterest | ad_group | 定向策略 | 定向策略：CHOOSE_YOUR_OWN | String[] |  | true | false | false | false | true |
