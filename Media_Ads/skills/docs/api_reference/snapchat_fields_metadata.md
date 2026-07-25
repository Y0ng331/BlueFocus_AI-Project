# Snapchat 广告字段元数据 (tbl_api_metadata)

数据来源: AdsWin X 字段对齐配置与字典底表.xlsx - Snapchat Sheet

共 143 个字段定义

---

| api_field_path | media | field_level | display_name | desc | data_type | allowed_values | is_active | is_mandatory | is_default | is_reference | is_cross_multiply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| campaign.ad_account_id | snapchat | campaign | 广告账户 ID | 广告账户 ID，URL路径必填 | string |  | true | true | true | false | false |
| campaign.name | snapchat | campaign | 广告系列名称 | 广告系列名称，最大 375 字符 | string |  | true | true | true | false | false |
| campaign.status | snapchat | campaign | 状态 | Campaign 状态 | enum | ACTIVE, PAUSED | true | true | true | false | false |
| campaign.start_time | snapchat | campaign | 开始时间 | 投放开始时间（ISO 8601 格式） | ISO 8601 |  | true | true | true | false | false |
| campaign.measurement_spec | snapchat | campaign | 应用监测规格 | 应用监测规格。包含 APP_INSTALL/DEEP_LINK/STORY(含APP附件)/LENS_APP_INSTALL/LENS_DEEP_LINK 时必填 | object |  | true | false | false | false | false |
| campaign.daily_budget_micro | snapchat | campaign | 日预算 | 每日预算（微货币） | int64 |  | true | false | false | false | false |
| campaign.lifetime_spend_cap_micro | snapchat | campaign | 总预算 | 总预算（微货币） | int64 |  | true | false | false | false | false |
| campaign.end_time | snapchat | campaign | 结束时间 | 投放结束时间（不设则持续投放） | ISO 8601 |  | true | false | false | false | false |
| campaign.objective | snapchat | campaign | 目标(旧) | 旧版目标（2025年前过渡） | enum | BRAND_AWARENESS, APP_CONVERSION, APP_INSTALL, CATALOG_SALES, ENGAGEMENT, LEAD_GENERATION, VIDEO_VIEW, WEB_CONVERSION, PROMOTE_STORIES, PROMOTE_PLACES | true | false | false | false | true |
| campaign.objective_v2_properties | snapchat | campaign | 目标V2属性 | 新版目标属性（推荐） | object |  | true | false | false | false | true |
| campaign.buy_model | snapchat | campaign | 购买模式 | 竞价模式。AUCTION(默认) / RESERVED | enum | AUCTION, RESERVED | true | false | false | false | true |
| campaign.regulations | snapchat | campaign | 监管合规 | 监管合规。房屋/信贷/就业(HCE)广告必须设置 | object |  | true | false | false | false | false |
| campaign.mobile_app_properties | snapchat | campaign | 移动应用属性 | 移动应用属性。SKAdNetwork 注册等移动应用配置 | object |  | true | false | false | false | false |
| campaign.pacing_level | snapchat | campaign | Smart Budget 级别 | Smart Budget 级别。使用 Smart Budgets 时必填 | enum | CAMPAIGN | true | false | false | false | false |
| campaign.shared_properties | snapchat | campaign | 共享属性 | 共享属性。Smart Budget 时必填 | object |  | true | false | false | false | false |
| campaign.objective_v2_properties.objective_v2_type | snapchat | campaign | 目标 V2 类型 | objective_v2_properties 子字段：新版目标类型 | enum | AWARENESS_AND_ENGAGEMENT, SALES, TRAFFIC, APP_PROMOTION, LEADS | true | false | false | false | true |
| campaign.objective_v2_properties.promotion_type | snapchat | campaign | 促销类型 | objective_v2_properties 子字段：促销类型 | enum | PROMOTE_PLACES, PROMOTE_SHOWS, APP_INSTALL, APP_REENGAGEMENT | true | false | false | false | true |
| campaign.mobile_app_properties.skad_network_status | snapchat | campaign | SKAdNetwork 状态 | mobile_app_properties 子字段：SKAdNetwork 注册状态 | enum | ENROLLED, NOT_ENROLLED | true | false | false | false | false |
| campaign.mobile_app_properties.mobile_app_id | snapchat | campaign | Snap App ID | mobile_app_properties 子字段：Snap App ID（skad=ENROLLED 时必填） | string |  | true | false | false | false | false |
| campaign.mobile_app_properties.app_optimization_type | snapchat | campaign | App 优化类型 | mobile_app_properties 子字段：优化类型 | enum | SKAN | true | false | false | false | false |
| ad_squad.campaign_id | snapchat | ad_squad | Campaign ID | 所属 Campaign ID，URL路径必填 | string |  | true | true | true | true | false |
| ad_squad.name | snapchat | ad_squad | 名称 | 名称，最大 375 字符 | string |  | true | true | true | false | false |
| ad_squad.type | snapchat | ad_squad | 类型 | Ad Squad 类型 | enum | SNAP_AD, LENS, FILTER | true | true | true | false | true |
| ad_squad.billing_event | snapchat | ad_squad | 计费事件 | 计费事件，Snapchat 固定为 IMPRESSION | enum | IMPRESSION | true | true | true | false | false |
| ad_squad.bid_micro | snapchat | ad_squad | 出价金额 | 出价（微货币）。最小 10000；USD: 10000-500,000,000；EUR/GBP/AUD: 10000-100,000,000 | int64 |  | true | true | true | false | true |
| ad_squad.bid_strategy | snapchat | ad_squad | 出价策略 | 出价策略 | enum | AUTO_BID, LOWEST_COST_WITH_MAX_BID, TARGET_COST | true | true | true | false | true |
| ad_squad.optimization_goal | snapchat | ad_squad | 优化目标 | 优化目标。注意：bid_strategy 与 optimization_goal 需匹配（如 AUTO_BID 不支持 LEAD_FORM_SUBMISSIONS） | enum | IMPRESSIONS, SWIPES, APP_INSTALLS, VIDEO_VIEWS, VIDEO_VIEWS_15_SEC, USES, STORY_OPENS, PIXEL_PAGE_VIEW, PIXEL_ADD_TO_CART, PIXEL_PURCHASE, PIXEL_SIGNUP, APP_ADD_TO_CART, APP_PURCHASE, APP_SIGNUP, APP_REENGAGE_OPEN, APP_REENGAGE_PURCHASE, LANDING_PAGE_VIEW, LEAD_FORM_SUBMISSIONS | true | true | true | false | true |
| ad_squad.placement_v2 | snapchat | ad_squad | 版位 | 版位设置。AUTOMATIC 或 CUSTOM 配置（自定义需 platforms+snapchat_positions） | object |  | true | true | true | false | true |
| ad_squad.targeting | snapchat | ad_squad | 定向 | 受众定向规格。至少包含 geos（country_code） | object |  | true | true | true | false | true |
| ad_squad.delivery_constraint | snapchat | ad_squad | 投放约束 | 投放类型 | enum | DAILY_BUDGET, LIFETIME_BUDGET, REACH_AND_FREQUENCY | true | true | true | false | true |
| ad_squad.daily_budget_micro | snapchat | ad_squad | 日预算 | 日预算（微货币）。最小 5000000 | int64 |  | true | false | false | false | false |
| ad_squad.lifetime_budget_micro | snapchat | ad_squad | 总预算 | 总预算（微货币） | int64 |  | true | false | false | false | false |
| ad_squad.status | snapchat | ad_squad | 状态 | Ad Squad 状态 | enum | ACTIVE, PAUSED | true | false | true | false | false |
| ad_squad.conversion_window | snapchat | ad_squad | 转化窗口 | 转化窗口。SWIPE_28DAY_VIEW_1DAY(默认) / SWIPE_7DAY | enum | SWIPE_28DAY_VIEW_1DAY, SWIPE_7DAY | true | false | false | false | false |
| ad_squad.pixel_id | snapchat | ad_squad | Pixel ID | Snap Pixel ID | string |  | true | false | false | false | false |
| ad_squad.event_sources | snapchat | ad_squad | 事件源 | 事件源。关联 Snap App ID，用于 App 事件归因/SKAd/App Install State targeting。例：{"MOBILE_APP":["snap_app_id"]} | object |  | true | false | false | false | false |
| ad_squad.skadnetwork_properties | snapchat | ad_squad | SKAdNetwork属性 | SKAdNetwork 注册配置。例：{"enroll_action":"OPT_IN","enable_skoverlay":true} | object |  | true | false | false | false | false |
| ad_squad.start_time | snapchat | ad_squad | 开始时间 | Ad Squad 开始时间 | ISO 8601 |  | true | false | false | false | false |
| ad_squad.end_time | snapchat | ad_squad | 结束时间 | Ad Squad 结束时间 | ISO 8601 |  | true | false | false | false | false |
| ad_squad.pacing_type | snapchat | ad_squad | 节奏类型 | 节奏类型。STANDARD(默认) / ACCELERATED | enum | STANDARD, ACCELERATED | true | false | false | false | false |
| ad_squad.child_ad_type | snapchat | ad_squad | 子广告类型 | 子广告类型 | enum | SNAP_AD, APP_INSTALL, REMOTE_WEBPAGE, DEEP_LINK, STORY, AD_TO_LENS, AD_TO_CALL, AD_TO_MESSAGE, FILTER, LENS, LENS_WEB_VIEW, LENS_APP_INSTALL, LENS_DEEP_LINK, COLLECTION | true | false | false | false | true |
| ad_squad.brand_safety_config | snapchat | ad_squad | 品牌安全 | 品牌安全过滤。例：{"inventory_option":"FULL_INVENTORY"} | object |  | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config | snapchat | ad_squad | 频次控制 | 频次上限。子字段：frequency_cap_config[] (frequency_cap_count, frequency_cap_type=IMPRESSIONS, time_interval, frequency_cap_interval=HOURS/DAYS) | object |  | true | false | false | false | false |
| ad_squad.ad_scheduling_config | snapchat | ad_squad | 广告排期 | 按天/小时排期 | object |  | true | false | false | false | false |
| ad_squad.forced_view_setting | snapchat | ad_squad | 强制观看 | 商业广告设置。强制观看时长 | enum | FULL_DURATION, SIX_SECONDS, NONE | true | false | false | false | false |
| ad_squad.measurement_provider_names | snapchat | ad_squad | 第三方监测 | 第三方监测。例：DOUBLEVERIFY | string |  | true | false | false | false | false |
| ad_squad.roas_value_micro | snapchat | ad_squad | ROAS值 | ROAS 值（微货币）。10000-100000000。MIN_ROAS 策略时必填 | int64 |  | true | false | false | false | false |
| ad_squad.placement_v2.config | snapchat | ad_squad | 版位模式 | placement_v2 子字段：自动或自定义版位 | enum | AUTOMATIC, CUSTOM | true | true | false | false | true |
| ad_squad.placement_v2.platforms | snapchat | ad_squad | 版位平台 | placement_v2 子字段：平台，固定 Snapchat。CUSTOM 时必填 | string[] | SNAPCHAT | true | false | false | false | true |
| ad_squad.placement_v2.snapchat_positions | snapchat | ad_squad | Snapchat 版位列表 | placement_v2 子字段：版位列表。CUSTOM 时必填 | string[] | INTERSTITIAL_USER, INTERSTITIAL_CONTENT, INTERSTITIAL_SPOTLIGHT, INSTREAM, PUBLIC_STORIES_INSTREAM, CHAT_FEED, FEED, CAMERA, POST_CAPTURE_CAROUSEL | true | false | false | false | true |
| ad_squad.placement_v2.inclusion | snapchat | ad_squad | 版位内容包含 | placement_v2 子字段：内容类型包含 | object |  | true | false | false | false | false |
| ad_squad.placement_v2.exclusion | snapchat | ad_squad | 版位内容排除 | placement_v2 子字段：内容类型排除 | object |  | true | false | false | false | false |
| ad_squad.targeting.geos | snapchat | ad_squad | 地理定向 | targeting 子字段：地理定向。至少一个国家，例：[{"country_code":"us"}] | object[] |  | true | true | false | false | true |
| ad_squad.targeting.demographics | snapchat | ad_squad | 人口统计 | targeting 子字段：多国定向时必填（需含 languages） | object |  | true | false | false | false | false |
| ad_squad.targeting.regulated_content | snapchat | ad_squad | 监管内容 | targeting 子字段：监管内容标记。false(默认) / true | boolean |  | true | false | false | false | false |
| ad_squad.targeting.devices | snapchat | ad_squad | 设备定向 | targeting 子字段：设备定向（os_type / connection_type / os_version / carrier / marketing_name） | object |  | true | false | false | false | false |
| ad_squad.targeting.interests | snapchat | ad_squad | 兴趣定向 | targeting 子字段：兴趣定向（SLC / VAC 等） | object |  | true | false | false | false | true |
| ad_squad.targeting.segments | snapchat | ad_squad | 受众分段 | targeting 子字段：自定义受众（segment_id + INCLUDE/EXCLUDE） | object |  | true | false | false | false | false |
| ad_squad.targeting.locations | snapchat | ad_squad | 位置定向 | targeting 子字段：位置定向（categories_loi / circles） | object |  | true | false | false | false | false |
| ad_squad.targeting.auto_expansion_options | snapchat | ad_squad | 定向扩展选项 | targeting 子字段：定向扩展（默认 interest+custom_audience 均 true） | object |  | true | false | false | false | false |
| ad_squad.targeting.app_install_states | snapchat | ad_squad | App 安装状态 | targeting 子字段：App 安装状态定向 | object |  | true | false | false | false | false |
| ad_squad.targeting.demographics.min_age | snapchat | ad_squad | 最小年龄 | demographics 子字段：最小年龄。'13'-'35' | string |  | true | false | false | false | true |
| ad_squad.targeting.demographics.max_age | snapchat | ad_squad | 最大年龄 | demographics 子字段：最大年龄。'13'-'55'（不设=无上限） | string |  | true | false | false | false | true |
| ad_squad.targeting.demographics.gender | snapchat | ad_squad | 性别 | demographics 子字段：性别 | enum | MALE, FEMALE | true | false | false | false | true |
| ad_squad.targeting.demographics.languages | snapchat | ad_squad | 语言列表 | demographics 子字段：多国定向时必填。例：["en","es"] | string[] |  | true | false | false | false | true |
| ad_squad.targeting.demographics.operation | snapchat | ad_squad | 人口操作类型 | demographics 子字段：操作类型 | enum | INCLUDE | true | false | false | false | false |
| ad_squad.targeting.geos.country_code | snapchat | ad_squad | 国家代码 | geos 子字段：国家代码。ISO ALPHA-2 小写 | string |  | true | true | false | false | true |
| ad_squad.targeting.geos.region_id | snapchat | ad_squad | 区域 ID | geos 子字段：区域/州 ID | string |  | true | false | false | false | false |
| ad_squad.targeting.geos.metro_id | snapchat | ad_squad | 都市区 ID | geos 子字段：都市区/DMA ID | string |  | true | false | false | false | false |
| ad_squad.targeting.geos.postal_code | snapchat | ad_squad | 邮编 | geos 子字段：邮编 | string |  | true | false | false | false | false |
| ad_squad.targeting.geos.operation | snapchat | ad_squad | 地理操作类型 | geos 子字段：操作类型 | enum | INCLUDE, EXCLUDE | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config.frequency_cap_config | snapchat | ad_squad | 频次配置数组 | cap_and_exclusion_config 子字段：频次配置数组。每个对象含 frequency_cap_count, frequency_cap_type=IMPRESSIONS, time_interval, frequency_cap_interval=HOURS/DAYS | object[] |  | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config.frequency_cap_config.frequency_cap_count | snapchat | ad_squad | 频次上限次数 | 最大展示次数 | integer |  | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config.frequency_cap_config.frequency_cap_type | snapchat | ad_squad | 频次类型 | 频次类型，固定 IMPRESSIONS | enum | IMPRESSIONS | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config.frequency_cap_config.time_interval | snapchat | ad_squad | 频次时间间隔 | 时间间隔数值。最大 30 天/720 小时 | integer |  | true | false | false | false | false |
| ad_squad.cap_and_exclusion_config.frequency_cap_config.frequency_cap_interval | snapchat | ad_squad | 频次时间单位 | 时间单位 | enum | HOURS, DAYS | true | false | false | false | false |
| ad.ad_squad_id | snapchat | ad | Ad Squad ID | 所属 Ad Squad ID，URL路径必填 | string |  | true | true | true | true | false |
| ad.name | snapchat | ad | 广告名称 | 广告名称，最大 375 字符 | string |  | true | true | true | false | false |
| ad.creative_id | snapchat | ad | Creative ID | 关联的 Creative ID。Creative 需先通过 Step 3 创建并获得 creative_id | string |  | true | true | true | true | false |
| ad.status | snapchat | ad | 广告状态 | 广告状态 | enum | ACTIVE, PAUSED | true | true | true | false | false |
| ad.type | snapchat | ad | 广告类型 | 广告类型。Ad 的 type 必须与关联 Creative.type 完全匹配（一一对应）：SNAP_AD=SNAP_AD, APP_INSTALL=APP_INSTALL, REMOTE_WEBPAGE=WEB_VIEW, DEEP_LINK=DEEP_LINK, STORY=COMPOSITE 等 | enum | SNAP_AD, APP_INSTALL, REMOTE_WEBPAGE, DEEP_LINK, STORY, AD_TO_LENS, AD_TO_CALL, AD_TO_MESSAGE, FILTER, LENS, LENS_WEB_VIEW, LENS_APP_INSTALL, LENS_DEEP_LINK, COLLECTION, LEAD_GENERATION, REMINDER | true | true | true | false | true |
| ad.third_party_paid_impression_tracking_urls | snapchat | ad | 第三方展示监测 | 第三方展示监测。DCM/IAS 展示追踪 URL 数组 | string[] |  | true | false | false | false | false |
| ad.third_party_on_swipe_tracking_urls | snapchat | ad | 第三方点击监测 | 第三方点击监测。DCM/IAS 滑动点击追踪 URL 数组 | string[] |  | true | false | false | false | false |
| creative.ad_account_id | snapchat | creative | 广告账户 ID | 所属广告账户 | string |  | true | true | true | false | false |
| creative.name | snapchat | creative | 创意名称 | 创意名称，最大 375 字符 | string |  | true | true | true | false | false |
| creative.type | snapchat | creative | 创意类型 | 创意类型 | enum | SNAP_AD, APP_INSTALL, WEB_VIEW, DEEP_LINK, AD_TO_LENS, AD_TO_CALL, AD_TO_MESSAGE, PREVIEW, COMPOSITE, LENS, LENS_WEB_VIEW, LENS_APP_INSTALL, LENS_DEEP_LINK, COLLECTION, LEAD_GENERATION, REMINDER | true | true | true | false | true |
| creative.headline | snapchat | creative | 标题 | 标题，最大 34 字符 | string |  | true | true | true | false | true |
| creative.top_snap_media_id | snapchat | creative | Top Snap Media ID | Top Snap Media ID。通过 Media API 获得的 Media ID | string |  | true | true | true | false | false |
| creative.profile_properties | snapchat | creative | 公共主页 | 公共主页。关联的 Public Profile ID。例：{"profile_id":"xxx"} | object |  | true | true | true | false | false |
| creative.brand_name | snapchat | creative | 品牌名 | 品牌名，最大 32 字符。附加 profile_properties 时可选（Profile名代替） | string |  | true | false | true | false | true |
| creative.call_to_action | snapchat | creative | CTA 按钮 | CTA 按钮（应用层）。由 Creative Type 决定可用集合：APP_INSTALL(SHOP_NOW/INSTALL_NOW等) / WEB_VIEW(VIEW/WATCH等) / DEEP_LINK(OPEN_APP等) / AD_TO_LENS(PLAY/TRY等) / REMINDER(REMIND_ME) / COLLECTION 必须 null | enum |  | true | false | true | false | true |
| creative.shareable | snapchat | creative | 可分享 | 可分享。true(默认) / false | boolean |  | true | false | false | false | false |
| creative.top_snap_crop_position | snapchat | creative | 裁剪位置 | 裁剪位置。OPTIMIZED(默认) / MIDDLE / TOP / BOTTOM | enum | OPTIMIZED, MIDDLE, TOP, BOTTOM | true | false | false | false | false |
| creative.forced_view_eligibility | snapchat | creative | 商业广告资格 | 商业广告资格。FULL_DURATION / SIX_SECONDS / NONE | enum | FULL_DURATION, SIX_SECONDS, NONE | true | false | false | false | false |
| creative.favorite_display_mode | snapchat | creative | 收藏模式 | 收藏模式。SKOverlay 时须为 SHOW | enum | SHOW, HIDE | true | false | false | false | false |
| creative.cta_color_display_mode | snapchat | creative | CTA颜色 | CTA 颜色显示模式 | enum | DEFAULT_COLOR, AUTO_COLOR_DETECTION | true | false | false | false | false |
| creative.offer_disclaimer_id | snapchat | creative | 优惠免责ID | 优惠免责。Offer Disclaimer ID | string |  | true | false | false | false | false |
| creative.chat_properties | snapchat | creative | Chat属性 | Sponsored Snaps 配置（适用 WEB_VIEW/APP_INSTALL/COMPOSITE）。子字段：wallpaper_media_id, additional_messages, default_responses, response_interaction_setting。前提：Creative 必须附加 profile_properties | object |  | true | false | false | false | false |
| creative.app_install_properties.app_name | snapchat | creative | 应用名称 | APP_INSTALL 子字段：应用名称。最大 30 字符 | string |  | true | true | false | false | false |
| creative.app_install_properties.ios_app_id | snapchat | creative | iOS App ID | APP_INSTALL 子字段：iOS App Store ID | string |  | true | true | false | false | false |
| creative.app_install_properties.android_app_url | snapchat | creative | Android App URL | APP_INSTALL 子字段：Google Play ID。例：com.x.y | string |  | true | true | false | false | false |
| creative.app_install_properties.icon_media_id | snapchat | creative | 图标 Media ID | APP_INSTALL 子字段：应用图标 Media ID（正方形 PNG） | string |  | true | true | false | false | false |
| creative.app_install_properties.enable_skoverlay | snapchat | creative | SKOverlay | APP_INSTALL 子字段：SKOverlay。SKAd 时推荐。前提：favorite_display_mode=SHOW | boolean |  | true | false | false | false | false |
| creative.app_install_properties.ios_app_end_card_media_ids | snapchat | creative | iOS End Card | APP_INSTALL 子字段：iOS End Card。2-10 个 Media ID | string[] |  | true | false | false | false | false |
| creative.app_install_properties.android_app_end_card_media_ids | snapchat | creative | Android End Card | APP_INSTALL 子字段：Android End Card。2-10 个 Media ID | string[] |  | true | false | false | false | false |
| creative.app_install_properties.product_page_id | snapchat | creative | 自定义产品页 | APP_INSTALL 子字段：iOS Custom Product Page ID | string |  | true | false | false | false | false |
| creative.app_install_properties.playable_media_properties | snapchat | creative | Playable广告 | APP_INSTALL 子字段：可玩广告。例：{playable_media_id, playable_call_to_action:\"TRY_IT_OUT\"} | object |  | true | false | false | false | false |
| creative.web_view_properties.url | snapchat | creative | 网页 URL | WEB_VIEW 子字段：网页 URL。SSL URL，最大 2048 字符。支持宏 | string |  | true | true | false | false | false |
| creative.web_view_properties.block_preload | snapchat | creative | 阻止预加载 | WEB_VIEW 子字段：阻止预加载。true / false(默认) | boolean |  | true | false | false | false | false |
| creative.deep_link_properties.deep_link_uri | snapchat | creative | Deep Link URI | DEEP_LINK 子字段：深度链接 URL | string |  | true | true | false | false | false |
| creative.deep_link_properties.app_name | snapchat | creative | 应用名称（DL） | DEEP_LINK 子字段：应用名称。最大 30 字符 | string |  | true | true | false | false | false |
| creative.deep_link_properties.ios_app_id | snapchat | creative | iOS App ID（DL） | DEEP_LINK 子字段：iOS App ID。与 android_app_url 至少一个 | string |  | true | false | false | false | false |
| creative.deep_link_properties.android_app_url | snapchat | creative | Android App URL（DL） | DEEP_LINK 子字段：Android App URL。与 ios_app_id 至少一个 | string |  | true | false | false | false | false |
| creative.deep_link_properties.icon_media_id | snapchat | creative | 图标 Media ID（DL） | DEEP_LINK 子字段：应用图标 | string |  | true | true | false | false | false |
| creative.deep_link_properties.fallback_type | snapchat | creative | 回退类型 | DEEP_LINK 子字段：回退类型。APP_INSTALL(默认) / WEB_SITE | enum | APP_INSTALL, WEB_SITE | true | false | false | false | false |
| creative.deep_link_properties.web_view_fallback_url | snapchat | creative | 网页回退URL | DEEP_LINK 子字段：网页回退 URL。fallback_type=WEB_SITE 时使用 | string |  | true | false | false | false | false |
| creative.deep_link_properties.product_page_id | snapchat | creative | 自定义产品页（DL） | DEEP_LINK 子字段：iOS Custom Product Page ID | string |  | true | false | false | false | false |
| creative.reminder_properties.event_details_id | snapchat | creative | 事件详情ID | REMINDER 子字段：Event Details 实体 ID | string |  | true | true | false | false | false |
| creative.reminder_properties.web_view_properties | snapchat | creative | Reminder Web 跳转 | REMINDER 子字段：Web 跳转（顶层 web_view_properties.url）。与 deep_link_properties 二选一 | object |  | true | false | false | false | false |
| creative.reminder_properties.deep_link_properties | snapchat | creative | Reminder Deep Link | REMINDER 子字段：Deep Link 跳转（顶层 deep_link_properties.deep_link_uri）。与 web_view_properties 二选一 | object |  | true | false | false | false | false |
| creative.reminder_properties.call_to_action | snapchat | creative | Reminder CTA | REMINDER 顶层 call_to_action。通常设为 REMIND_ME | enum |  | true | false | false | false | false |
| creative.composite_properties.creative_ids | snapchat | creative | 子 Creative ID 列表 | COMPOSITE 子字段：子 Creative ID 列表。1-20 个子 Creative（支持 SNAP_AD/APP_INSTALL/WEB_VIEW/DEEP_LINK） | string[] |  | true | true | false | false | true |
| creative.preview_creative_id | snapchat | creative | Preview Creative ID | COMPOSITE 子字段：Preview Creative ID。Stories Tab (FEED版位) 投放时必填；INTERSTITIAL 版位时可选 | string |  | true | false | false | false | false |
| creative.preview_properties.preview_media_id | snapchat | creative | 预览图 Media ID | PREVIEW 子字段：预览图 Media ID。3:5 比例，最小 360×600 px，PNG | string |  | true | true | false | false | false |
| creative.preview_properties.preview_headline | snapchat | creative | 预览标题 | PREVIEW 子字段：预览标题。最大 55 字符（含空格和 emoji） | string |  | true | true | false | false | false |
| creative.preview_properties.logo_media_id | snapchat | creative | Logo Media ID | PREVIEW 子字段：Logo Media ID。993×284 px，PNG，最大 2MB | string |  | true | false | false | false | false |
| creative.collection_properties.interaction_zone_id | snapchat | creative | Interaction Zone ID | COLLECTION 子字段：Interaction Zone ID（需预先创建） | string |  | true | true | false | false | false |
| creative.collection_properties.default_fallback_interaction_type | snapchat | creative | 回退交互类型 | COLLECTION 子字段：回退交互类型（用户上滑时）。决定哪个属性必填。注意：Collection Ad 的 call_to_action 必须设为 null | enum | WEB_VIEW, DEEP_LINK, APP_INSTALL | true | true | false | false | true |
| creative.collection_properties.web_view_properties | snapchat | creative | Collection Web View | COLLECTION 子字段：Web View 属性。同 WEB_VIEW。default_fallback_interaction_type=WEB_VIEW 时必填 | object |  | true | false | false | false | false |
| creative.collection_properties.app_install_properties | snapchat | creative | Collection App Install | COLLECTION 子字段：App Install 属性。同 APP_INSTALL。default_fallback_interaction_type=APP_INSTALL 时必填 | object |  | true | false | false | false | false |
| creative.collection_properties.deep_link_properties | snapchat | creative | Collection Deep Link | COLLECTION 子字段：Deep Link 属性。同 DEEP_LINK。default_fallback_interaction_type=DEEP_LINK 时必填 | object |  | true | false | false | false | false |
| creative.lead_generation_form_id | snapchat | creative | Lead Form ID | LEAD_GENERATION 子字段：Lead Generation Form ID（需预先创建） | string |  | true | true | false | false | false |
| creative.creator_partnership_type | snapchat | creative | 合作类型 | Partnership Ad 附加字段：合作类型。AD_PARTNERSHIP / BRAND_PARTNERSHIP | enum | AD_PARTNERSHIP, BRAND_PARTNERSHIP | true | false | false | false | false |
| creative.profile_tagged_in_headline | snapchat | creative | 品牌标签 | Partnership Ad 附加字段：品牌 Profile ID | string |  | true | false | false | false | false |
| creative.creator_profile_properties | snapchat | creative | 创作者主页 | Partnership Ad 附加字段：创作者的 Profile ID | object |  | true | false | false | false | false |
| creative.ar_extension_properties.lens_media_id | snapchat | creative | AR Lens Media ID | AR Extension 子字段：AR Lens Media ID。前提：Creative 的 top_snap_media_id 必须是 VIDEO 类型 Media | string |  | true | true | false | false | false |
| creative.ar_extension_properties.product_info_card_display_mode | snapchat | creative | 产品信息卡 | AR Extension 子字段：产品信息卡是否显示。HIDE(默认) / SHOW | enum | HIDE, SHOW | true | false | false | false | false |
| creative.ar_extension_properties.ar_extension_button_text | snapchat | creative | AR按钮文字 | AR Extension 子字段：启动 AR 的按钮文字 | enum | TRY_ON, AR_LENS | true | false | false | false | false |
| creative.ar_extension_properties.ar_extension_button_color_theme | snapchat | creative | AR按钮颜色 | AR Extension 子字段：按钮颜色主题 | enum | DARK_GRAY, LIGHT_GRAY | true | false | false | false | false |
| creative.chat_properties.wallpaper_media_id | snapchat | creative | 聊天壁纸 | Chat Properties 子字段：聊天壁纸。IMAGE 类型 Media，1080×1920 px | string |  | true | false | false | false | false |
| creative.chat_properties.additional_messages | snapchat | creative | 附加消息 | Chat Properties 子字段：附加消息。用户打开聊天后的初始消息，最大 500 字符。例：[{"chat_message_type":"TEXT","text":"xxx"}] | object[] |  | true | false | false | false | false |
| creative.chat_properties.default_responses | snapchat | creative | 默认回复 | Chat Properties 子字段：默认回复。用户发消息后的自动回复。例：[{"chat_message_type":"TEXT","text":"xxx"}] 或 [{"chat_message_type":"EXTERNAL_MEDIA_MESSAGE","media_id":"xxx"}] | object[] |  | true | false | false | false | false |
| creative.chat_properties.response_interaction_setting | snapchat | creative | 交互设置 | Chat Properties 子字段：交互设置。NO_USER_INPUT / SEND_DEFAULT_UNLIMITED | enum | NO_USER_INPUT, SEND_DEFAULT_UNLIMITED | true | false | false | false | false |
