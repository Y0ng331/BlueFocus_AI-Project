# Moloco 广告字段元数据 (tbl_api_metadata)

数据来源: AdsWin X 字段对齐配置与字典底表.xlsx - Moloco Sheet

共 173 个字段定义

---

| api_field_path | media | field_level | display_name | desc | data_type | allowed_values | is_active | is_mandatory | is_default | is_reference | is_cross_multiply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| product.ad_account_id | moloco | product | 广告账户 ID | 该 Product 所属的广告账户 ID | string |  | true | true | true | false | false |
| product.title | moloco | product | 产品名称 | Product 的描述性名称 | string |  | true | true | true | false | false |
| product.description | moloco | product | 产品描述 | Product 的简短描述 | string |  | true | false | false | false | false |
| product.advertiser_domain | moloco | product | 广告主域名 | 广告主域名（如 ford.com）。若为空需设 allow_empty_advertiser_domain=true | string |  | true | true | true | false | false |
| product.allow_empty_advertiser_domain | moloco | product | 允许空域名 | 设为 true 表示确认接受域名为空时部分交易所可能拒绝的风险 | single_select | true, false | true | false | false | false | false |
| product.device_os | moloco | product | 设备系统 | 目标设备操作系统 | single_select | UNKNOWN_DEVICE_OS, ANDROID, IOS, VERSATILE, MOBILE_WEB, MACOS, WINDOWS, NEXT_VERSATILE | true | true | true | false | true |
| product.type | moloco | product | 产品类型 | APP=应用类型；WEB=网站类型 | single_select | UNKNOWN_TYPE, APP, WEB | true | true | true | false | false |
| product.developer_name | moloco | product | 开发者名称 | 产品开发者名称。部分发布商要求提供原生广告的赞助商信息 | string |  | true | false | false | false | false |
| product.app.bundle_id | moloco | product | 应用 Bundle ID | 应用的包名/Bundle ID | string |  | true | true | true | false | false |
| product.app.category | moloco | product | 应用类别 | 应用的 IAB 类别（如 IAB9-30） | string |  | true | false | false | false | false |
| product.app.content_rating | moloco | product | 内容分级 | 应用的年龄分级 | string |  | true | false | false | false | false |
| product.app.app_store_url | moloco | product | 应用商店链接 | App Store 或 Google Play 链接 | URL |  | true | true | true | false | false |
| product.app.rating | moloco | product | 应用评分 | 应用评分 | string |  | true | false | false | false | false |
| product.app.postback_integration.mmp | moloco | product | MMP 平台 | 回传集成的 MMP 平台 | single_select | UNKNOWN_TRACKING_COMPANY, APPSFLYER, ADJUST, TRACKFNT, AIRBRIDGE, KOCHAVA, BRANCH, SINGULAR | true | true | true | false | false |
| product.app.postback_integration.bundle_id | moloco | product | MMP Bundle ID | MMP 端配置的 Bundle ID | string |  | true | true | true | false | false |
| product.app.storekit_enabled | moloco | product | StoreKit 启用 | iOS StoreKit 渲染功能是否启用。仅 IOS 时有意义 | single_select | true, false | true | false | false | false | false |
| product.app.app_event_types | moloco | product | 应用事件映射 | 将 MMP 事件名映射到 Moloco 事件类型。Value 枚举：IN_APP_ADVERTISING / IN_APP_PURCHASE / SIGN_UP / SUBSCRIPTION / PREDICTED_LIFETIME_VALUE / ACHIEVE_LEVEL / START_TRIAL / ADD_PAYMENT_INFO / VIEW_PRODUCT_OR_CONTENT / ADD_TO_WISHLIST / SEARCH / ADD_TO_CART / BEGIN_CHECKOUT / FIRST_DEPOSIT / FIRST_TRADE / OTHER | multi_select | reference | true | true | true | true | false |
| tracking_link.ad_account_id | moloco | tracking_link | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| tracking_link.product_id | moloco | tracking_link | 产品 ID | 所属 Product ID | string |  | true | true | true | false | false |
| tracking_link.title | moloco | tracking_link | 追踪链接名称 | 追踪链接的描述性名称 | string |  | true | true | true | false | false |
| tracking_link.description | moloco | tracking_link | 追踪链接描述 | 可选描述 | string |  | true | false | false | false | false |
| tracking_link.device_os | moloco | tracking_link | 设备系统 | 目标设备操作系统。应与 Product.device_os 匹配 | single_select | UNKNOWN_DEVICE_OS, ANDROID, IOS, VERSATILE, MOBILE_WEB, MACOS, WINDOWS, NEXT_VERSATILE | true | true | true | false | true |
| tracking_link.click_through_link.url | moloco | tracking_link | 点击追踪链接 URL | MMP 发行的点击归因追踪 URL。支持 Moloco 宏参数（如 %{bid_id}） | URL |  | true | true | true | false | false |
| tracking_link.click_through_link.status | moloco | tracking_link | 点击追踪链接验证状态 | 链接验证状态，服务端管理 | single_select | UNKNOWN_VERIFICATION_STATUS | true | false | false | false | false |
| tracking_link.view_through_link.url | moloco | tracking_link | 展示追踪链接 URL | MMP 发行的展示归因追踪 URL | URL |  | true | false | false | false | false |
| tracking_link.ctv_adjust_dual_vt_link.url | moloco | tracking_link | CTV Adjust 双 VT 链接 | CTV 场景 Adjust 双 VT 链接。仅 CTV+Adjust 场景 | URL |  | true | false | false | false | false |
| tracking_link.tracking_company | moloco | tracking_link | 追踪公司 | MMP 追踪公司。应与 Product.app.postback_integration.mmp 一致 | single_select | UNKNOWN_TRACKING_COMPANY, APPSFLYER, ADJUST, KOCHAVA, TRACKFNT, AIRBRIDGE, BRANCH, SINGULAR, WEB, GENERIC, MOLOCO_PIXEL, MOLOCO_PIXEL_V2, KOCHAVA_FOR_PUBLISHER, TENJIN, MYTRACKER | true | true | true | false | false |
| tracking_link.supported_macros | moloco | tracking_link | Moloco 追踪链接可用宏参数 | Moloco 支持的追踪链接宏参数。常用宏：%{a_idfa}（广告ID）、%{creative_id}（素材ID）、%{creative_filename}（素材文件名）、%{campaign}（广告系列名称）、%{bid_id}（竞价ID/Click ID）、%{source}（流量来源）、%{cost_amount}（花费金额）、%{cost_currency}（花费货币）、%{cost_type}（计费模型）、%{creative_type}（素材类型）、%{raw_app_bundle}（投放位置 App Bundle） | string |  | true | false | false | false | false |
| creative_asset.ad_account_id | moloco | creative_asset | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| creative_asset.asset_kind | moloco | creative_asset | 素材类型 | 上传资产类型。CREATIVE=普通素材（最大200MB）；CSV=用户列表（最大4GB）；FB_PLAYABLE_AD=可玩广告（最大5MB） | single_select | CREATIVE, ASSET_DYNAMIC_CREATIVE, CSV, FB_PLAYABLE_AD | true | true | true | false | false |
| creative_asset.mime_type | moloco | creative_asset | MIME 类型 | 文件的 MIME 类型 | single_select | image/jpeg, image/png, video/mp4, text/csv, text/html | true | true | true | false | false |
| creative.ad_account_id | moloco | creative | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| creative.product_id | moloco | creative | 产品 ID | 所属 Product ID | string |  | true | true | true | false | false |
| creative.title | moloco | creative | 创意名称 | 创意的描述性名称 | string |  | true | true | true | false | false |
| creative.enabling_state | moloco | creative | 启用状态 | 创意启用状态 | single_select | UNSPECIFIED, ENABLED, DISABLED | true | false | false | false | false |
| creative.type | moloco | creative | 创意类型 | 创意素材类型。仅可指定与类型匹配的一个 source 字段 | single_select | UNKNOWN_TYPE, IMAGE, VIDEO, VAST_VIDEO, NATIVE_IMAGE, NATIVE_VIDEO, CUSTOM_HTML, TEMPLATE_HTML, RICH_CUSTOM_HTML, DYNAMIC_HTML, AD_TAG | true | true | true | false | false |
| creative.original_filename | moloco | creative | 原始文件名 | 用户上传时的原始文件名 | string |  | true | true | true | false | false |
| creative.size_in_bytes | moloco | creative | 文件大小 | 创意的预估文件大小（字节） | number |  | true | false | false | false | false |
| creative.feature_type | moloco | creative | 创意特征类型 | 创意特征类型 | single_select | UNKNOWN_CREATIVE_FEATURE_TYPE, GENERAL, DYNAMIC_CREATIVE | true | false | false | false | false |
| creative.creator_tag | moloco | creative | 创建者标签 | 标识资源创建者 | string |  | true | false | false | false | false |
| creative.image.image_url | moloco | creative | 图片 URL | 已上传到 GCS 的图片地址（来自 asset_url） | URL |  | true | true | true | false | false |
| creative.image.width | moloco | creative | 图片宽度 | 图片宽度（像素） | number |  | true | true | true | false | false |
| creative.image.height | moloco | creative | 图片高度 | 图片高度（像素） | number |  | true | true | true | false | false |
| creative.image.size_in_bytes | moloco | creative | 图片文件大小 | 图片文件大小（字节） | number |  | true | false | false | false | false |
| creative.image.supported_sizes | moloco | creative | 支持图片尺寸 | 支持的图片尺寸枚举（25+ 规格） | multi_select | 120x600, 160x600, 200x200, 250x250, 300x250, 300x600, 320x50, 320x100, 320x480, 336x280, 375x667, 468x60, 480x320, 600x600, 640x100, 640x200, 667x375, 728x90, 768x1024, 800x417, 800x418, 1024x768, 1200x627, 1200x628, 1200x667 | true | false | false | false | false |
| creative.video.video_url | moloco | creative | 视频 URL | 已上传到 GCS 的视频地址 | URL |  | true | true | true | false | false |
| creative.video.fps | moloco | creative | 视频帧率 | 视频帧率 | number |  | true | false | false | false | false |
| creative.video.companion_images | moloco | creative | 伴随图片（End Card） | 视频结束后显示的图片。格式：[{image_url:$URL}] | string |  | true | false | false | false | false |
| creative.video.playable_endcard | moloco | creative | 可玩式 End Card | 视频结束后的可玩式 End Card。含 html_requirement_attributes、playable_ad_source | string |  | true | false | false | false | false |
| creative.video.dynamic_html_endcard | moloco | creative | 动态 HTML End Card | 视频结束后的动态 HTML End Card | string |  | true | false | false | false | false |
| creative.vast_video.vast_tag_url | moloco | creative | VAST XML URL | VAST 视频广告服务模板的 Tag URL | URL |  | true | true | true | false | false |
| creative.native.image_url | moloco | creative | 原生图片 URL | 原生广告主图 URL | URL |  | true | true | true | false | false |
| creative.native.width | moloco | creative | 原生图片宽度 | 主图宽度 | number |  | true | true | true | false | false |
| creative.native.height | moloco | creative | 原生图片高度 | 主图高度 | number |  | true | true | true | false | false |
| creative.native.title | moloco | creative | 原生标题 | 原生广告标题，最大 70 字符 | string |  | true | true | true | false | false |
| creative.native.description | moloco | creative | 原生描述 | 应用/产品描述，最大 90 字符 | string |  | true | true | true | false | false |
| creative.native.cta_text | moloco | creative | 原生 CTA 文字 | 行动号召按钮文字（如 Download Now, Install Now） | string |  | true | true | true | false | true |
| creative.native.sponsored_by | moloco | creative | 原生赞助商名称 | 品牌/赞助商名称，最大 25 字符。若为空使用 Product.developer_name | string |  | true | false | false | false | false |
| creative.native.icon_url | moloco | creative | 原生应用图标 URL | 应用图标 URL | URL |  | true | false | false | false | false |
| creative.native.video_url | moloco | creative | 原生视频 URL | 原生广告视频 URL | URL |  | true | true | true | false | false |
| creative.native.thumbnail_url | moloco | creative | 原生缩略图 URL | 视频缩略图/封面图，推荐提供 | URL |  | true | false | false | false | false |
| creative.rich_custom_html.html_requirement_attributes.flags | moloco | creative | RICH_CUSTOM_HTML Flags | HTML 需求标记（可玩广告） | multi_select | MRAID2 | true | true | true | false | false |
| creative.rich_custom_html.html_requirement_attributes.use_custom_close | moloco | creative | RICH_CUSTOM_HTML 自定义关闭 | 是否使用自定义关闭按钮 | single_select | UNKNOWN_CUSTOM_CLOSE_TYPE, CUSTOM_CLOSE_TYPE_NONE | true | true | true | false | false |
| creative.rich_custom_html.html_requirement_attributes.auto_play_audio | moloco | creative | RICH_CUSTOM_HTML 自动播放音频 | 音频自动播放策略 | single_select | UNKNOWN_AUTO_PLAY_AUDIO_TYPE, AUTO_PLAY_AUDIO_TYPE_MUTED | true | true | true | false | false |
| creative.rich_custom_html.html_size_attributes.interstitial | moloco | creative | RICH_CUSTOM_HTML 全屏 | 是否全屏插页 | single_select | true, false | true | true | true | false | false |
| creative.rich_custom_html.playable_ad_source.type | moloco | creative | Playable 来源类型 | Playable 来源类型。URL=上传文件；TAG=第三方模板 | single_select | UNKNOWN_PLAYABLE_AD_SOURCE_TYPE, PLAYABLE_AD_SOURCE_TYPE_URL, PLAYABLE_AD_SOURCE_TYPE_TAG | true | true | true | false | false |
| creative.rich_custom_html.playable_ad_source.value | moloco | creative | Playable 来源值 | GCS 上传后的 URL 或第三方 Tag | string |  | true | true | true | false | false |
| creative.rich_custom_html.filename | moloco | creative | RICH_CUSTOM_HTML 文件名 | HTML 文件名（如 index.html） | string |  | true | false | false | false | false |
| creative_group.ad_account_id | moloco | creative_group | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| creative_group.product_id | moloco | creative_group | 产品 ID | 所属 Product ID | string |  | true | true | true | false | false |
| creative_group.title | moloco | creative_group | 创意组名称 | CreativeGroup 的描述性名称 | string |  | true | true | true | false | false |
| creative_group.description | moloco | creative_group | 创意组描述 | 可选描述 | string |  | true | false | false | false | false |
| creative_group.enabling_state | moloco | creative_group | 启用状态 | 启用状态。投放时须为 ENABLED | single_select | UNSPECIFIED, ENABLED, DISABLED | true | true | true | false | false |
| creative_group.creative_ids | moloco | creative_group | 创意 ID 列表 | 包含的 Creative ID 列表。至少包含 1 个已启用的 Creative | string |  | true | true | true | false | false |
| creative_group.status | moloco | creative_group | 审核状态 | CreativeGroup 审核状态。服务端管理，创建时通常不需设置 | single_select | UNKNOWN_STATUS, DRAFT, SUBMITTED, REVIEW_NOT_NEEDED, UNDER_REVIEW, APPROVED, DISAPPROVED | true | false | false | false | false |
| creative_group.tracking_link_id | moloco | creative_group | Tracking Link ID | 关联的 MMP 追踪链接 ID。APP 类型 Product 可选（推荐填写），WEB 类型 Product 不允许填写 | string |  | true | false | false | false | false |
| creative_group.landing_url | moloco | creative_group | 落地页 URL | 创意组专属落地页 URL。WEB 类型 Product 可选，APP 类型 Product 不允许填写 | URL |  | true | false | false | false | false |
| creative_group.mmp_tag | moloco | creative_group | MMP 标签 | MMP 端的报告标签名称。URL-safe 字符串 | string |  | true | false | false | false | false |
| creative_group.audience | moloco | creative_group | 受众定向 | CreativeGroup 级别的受众定向。含 targeting_condition 和 shared_audience_target_ids | string |  | true | false | false | false | true |
| creative_group.audience.shared_audience_target_ids | moloco | creative_group | 受众定向-SharedAudienceTarget IDs | 关联的 AudienceTarget ID 列表 | string |  | true | false | false | false | true |
| creative_group.audience.targeting_condition | moloco | creative_group | 受众定向-条件 | Ad-hoc 定向条件对象。子字段含 media_channel_type、coppa_acceptance、skan_traffic 等 | string |  | true | false | false | false | false |
| creative_group.feature.type | moloco | creative_group | 创意特征 | CreativeGroup 的特征及配置 | single_select | UNKNOWN_CREATIVE_FEATURE_TYPE, GENERAL, DYNAMIC_CREATIVE | true | false | false | false | false |
| creative_group.publisher_properties.video_target_ad_position | moloco | creative_group | 发布商属性 | 针对发布商的配置属性 | single_select | DEFAULT | true | false | false | false | false |
| campaign.ad_account_id | moloco | campaign | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| campaign.product_id | moloco | campaign | 产品 ID | 所属 Product ID | string |  | true | true | true | false | false |
| campaign.title | moloco | campaign | 广告系列名称 | Campaign 的描述性名称 | string |  | true | true | true | false | false |
| campaign.description | moloco | campaign | 广告系列描述 | Campaign 描述 | string |  | true | false | false | false | false |
| campaign.enabling_state | moloco | campaign | 启用状态 | ENABLED=到达 schedule.start 后开始投放；DISABLED=暂停 | single_select | UNSPECIFIED, ENABLED, DISABLED | true | true | true | false | false |
| campaign.type | moloco | campaign | 广告系列类型 | APP_USER_ACQUISITION=用户获取（UA）；APP_RE_ENGAGEMENT=再互动（RE） | single_select | UNKNOWN_CAMPAIGN_TYPE, APP_USER_ACQUISITION, APP_RE_ENGAGEMENT | true | true | true | false | true |
| campaign.device_os | moloco | campaign | 设备系统 | 目标设备操作系统。应与 Product.device_os 一致 | single_select | UNKNOWN_DEVICE_OS, ANDROID, IOS | true | true | true | false | true |
| campaign.country | moloco | campaign | 目标国家 | 投放目标国家（三位字母代码），如 USA / KOR / BRA / JPN | single_select | reference | true | true | true | true | true |
| campaign.currency | moloco | campaign | 货币 | 计费货币（ISO-4217）。应与 Ad Account 货币一致 | single_select | UNKNOWN_CURRENCY, USD, KRW, JPY, EUR, GBP, BRL | true | true | true | false | false |
| campaign.schedule.start | moloco | campaign | 投放开始时间 | 广告开始投放时间（RFC3339） | datetime |  | true | true | true | false | false |
| campaign.schedule.end | moloco | campaign | 投放结束时间 | 广告结束时间（RFC3339）。不设则持续投放 | datetime |  | true | false | false | false | false |
| campaign.budget_schedule.daily_schedule.daily_budget | moloco | campaign | 日预算 | 每日预算。结构：{currency, amount_micros}。1 USD = 1,000,000 micros | string |  | true | true | true | false | false |
| campaign.budget_schedule.weekly_schedule.monday_budget | moloco | campaign | 周一预算 | 按周分日预算（周一）。使用 weekly_schedule 时各天均需填写 | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.tuesday_budget | moloco | campaign | 周二预算 | 按周分日预算（周二） | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.wednesday_budget | moloco | campaign | 周三预算 | 按周分日预算（周三） | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.thursday_budget | moloco | campaign | 周四预算 | 按周分日预算（周四） | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.friday_budget | moloco | campaign | 周五预算 | 按周分日预算（周五） | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.saturday_budget | moloco | campaign | 周六预算 | 按周分日预算（周六） | string |  | true | false | false | false | false |
| campaign.budget_schedule.weekly_schedule.sunday_budget | moloco | campaign | 周日预算 | 按周分日预算（周日） | string |  | true | false | false | false | false |
| campaign.tracking_company | moloco | campaign | 追踪公司 | MMP 平台名称。应与 Product.app.postback_integration.mmp 一致 | single_select | APPSFLYER, ADJUST, TRACKFNT, AIRBRIDGE | true | true | true | false | false |
| ad_group.ad_account_id | moloco | ad_group | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| ad_group.campaign_id | moloco | ad_group | 广告系列 ID | 所属 Campaign ID | string |  | true | true | true | false | false |
| ad_group.title | moloco | ad_group | 广告组名称 | AdGroup 的描述性名称 | string |  | true | true | true | false | false |
| ad_group.description | moloco | ad_group | 广告组描述 | AdGroup 描述 | string |  | true | false | false | false | false |
| ad_group.enabling_state | moloco | ad_group | 启用状态 | 启用状态 | single_select | UNSPECIFIED, ENABLED, DISABLED | true | true | true | false | false |
| ad_group.creative_group_ids | moloco | ad_group | Creative Group ID 列表 | 关联的 CreativeGroup ID 列表。AdGroup 通过 CreativeGroup 关联 Creative | string |  | true | true | true | false | true |
| ad_group.bid.bidding_strategy | moloco | ad_group | 竞价策略 | 竞价策略。MAX_BID=最高出价；TARGET_CPA=目标CPA；TARGET_ROAS=目标ROAS；AUTO_BID=自动出价；ENHANCED_INSTALL=增强型安装 | single_select | UNKNOWN_BIDDING_STRATEGY, MAX_BID, TARGET_CPA, TARGET_ROAS, AUTO_BID, ENHANCED_INSTALL | true | true | true | false | false |
| ad_group.bid.cpa_bid_micros | moloco | ad_group | CPA 出价 | 目标 CPA 出价（仅 TARGET_CPA/ENHANCED_INSTALL 模式）。结构：{currency, amount_micros} | string |  | true | false | false | false | false |
| ad_group.bid.cpc_bid_micros | moloco | ad_group | CPC 出价 | 最高 CPC 出价（仅 MAX_BID 模式） | string |  | true | false | false | false | false |
| ad_group.bid.roas_bid | moloco | ad_group | ROAS 出价 | 目标 ROAS（仅 TARGET_ROAS 模式） | number |  | true | false | false | false | false |
| ad_group.frequency_control.frequency_type | moloco | ad_group | 频次控制类型 | 频次控制类型。ONCE_PER_LIFETIME=全周期1次；ONCE_PER_DAY=每天1次；ONCE_PER_HOUR=每小时1次 | single_select | UNKNOWN_FREQUENCY_CONTROL, ONCE_PER_LIFETIME, ONCE_PER_DAY, ONCE_PER_HOUR | true | false | false | false | false |
| ad_group.pacing.type | moloco | ad_group | 投放节奏 | 投放节奏类型。STANDARD=标准；ACCELERATED=加速消耗 | single_select |  | true | false | false | false | false |
| ad_group.audience | moloco | ad_group | 受众定向 | AdGroup 级别的受众定向。与 CreativeGroup.audience 二选一（推荐 AdGroup 级） | string |  | true | false | false | false | true |
| ad_group.audience.shared_audience_target_ids | moloco | ad_group | 受众定向-SharedAudienceTarget IDs | 关联的 AudienceTarget ID 列表 | string |  | true | false | false | false | true |
| ad_group.audience.targeting_condition | moloco | ad_group | 受众定向-条件 | Ad-hoc 定向条件对象 | string |  | true | false | false | false | false |
| decisioning.ad_account_id | moloco | decisioning | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| decisioning.campaign_id | moloco | decisioning | 广告系列 ID | 所属 Campaign ID | string |  | true | true | true | false | false |
| decisioning.ad_group_id | moloco | decisioning | 广告组 ID | 所属 AdGroup ID | string |  | true | true | true | false | false |
| decisioning.creative_id | moloco | decisioning | Creative ID | 所属 Creative ID（若 Decisioning 直接挂在 Creative 上） | string |  | true | false | false | false | false |
| decisioning.title | moloco | decisioning | Decisioning 名称 | Decisioning 描述性名称 | string |  | true | true | true | false | false |
| decisioning.enabling_state | moloco | decisioning | 启用状态 | 启用状态 | single_select | UNSPECIFIED, ENABLED, DISABLED | true | true | true | false | false |
| decisioning.campaign_optimization_goal | moloco | decisioning | Campaign 优化目标 | Campaign 级优化目标。投放目标，决定 Moloco 优化方向 | single_select | UNKNOWN_CAMPAIGN_OPTIMIZATION, CPA, ROAS, RETENTION, OPTIMIZED_FOR_INSTALL, INSTALL_AND_RETENTION, DYNAMIC_INSTALL, IAP_REVENUE, AD_REVENUE, D7_RETENTION, D30_RETENTION | true | true | true | false | false |
| decisioning.performance_goal.user_acquisition.channel | moloco | decisioning | UA 流量类型 | UA 流量类型。BLENDED=混合；IAP=内购；IAA=广告变现 | single_select | UNSPECIFIED, BLENDED, IAP, IAA | true | false | false | false | false |
| decisioning.performance_goal.user_acquisition.cpa_target_micros | moloco | decisioning | UA CPA 目标 | UA CPA 目标。结构：{currency, amount_micros} | string |  | true | false | false | false | false |
| decisioning.performance_goal.user_acquisition.roas_target | moloco | decisioning | UA ROAS 目标 | UA ROAS 目标。范围 [0.01, 100] | number |  | true | false | false | false | false |
| decisioning.performance_goal.re_engagement.type | moloco | decisioning | RE 优化目标 | RE 优化目标。INACTIVE_USERS=流失用户；AGE_RANGE=年龄分层；LTV_USERS=高 LTV 用户；HIGH_VALUE_USERS=高价值用户 | single_select | UNKNOWN_RE_ENGAGEMENT_TYPE, RE_ENGAGEMENT_INACTIVE_USERS, RE_ENGAGEMENT_AGE_RANGE, RE_ENGAGEMENT_LTV_USERS, RE_ENGAGEMENT_HIGH_VALUE_USERS | true | false | false | false | false |
| decisioning.performance_goal.re_engagement.inactive_window | moloco | decisioning | RE 沉默窗口 | 用户沉默窗口（仅 INACTIVE_USERS）。格式："{N}_DAYS" 或 "{N}_WEEKS" 或 "{N}_MONTHS" | string |  | true | false | false | false | false |
| decisioning.targeting_optimization.source | moloco | decisioning | 定向来源 | 定向来源。AUDIENCE_TARGET=受众包；AD_GROUP=AdGroup 级定向 | single_select | UNSPECIFIED, AUDIENCE_TARGET, AD_GROUP | true | false | false | false | false |
| decisioning.targeting_optimization.custom_audience_target_id | moloco | decisioning | 自定义 AudienceTarget ID | Moloco 自定义 AudienceTarget ID（当 source=AUDIENCE_TARGET 时） | string |  | true | false | false | false | false |
| decisioning.targeting_optimization.ad_group_id | moloco | decisioning | AdGroup ID | AdGroup ID（当 source=AD_GROUP 时） | string |  | true | false | false | false | false |
| decisioning.bid_optimization.cpa_bid_micros | moloco | decisioning | 优化 CPA 出价 | 优化 CPA 出价（单值）。结构：{currency, amount_micros} | string |  | true | false | false | false | false |
| decisioning.bid_optimization.roas_bid | moloco | decisioning | 优化 ROAS 出价 | 优化 ROAS 出价 | number |  | true | false | false | false | false |
| decisioning.creative_optimization.creative_ids | moloco | decisioning | Creative 列表（优化） | Decisioning 直接管理的 Creative ID 列表（创意优化） | string |  | true | false | false | false | false |
| audience_target.ad_account_id | moloco | audience_target | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| audience_target.title | moloco | audience_target | 受众名称 | AudienceTarget 描述性名称 | string |  | true | true | true | false | false |
| audience_target.description | moloco | audience_target | 受众描述 | 受众描述 | string |  | true | false | false | false | false |
| audience_target.enabling_state | moloco | audience_target | 启用状态 | 启用状态 | single_select | UNSPECIFIED, ENABLED, DISABLED | true | true | true | false | false |
| audience_target.audience_list_ids | moloco | audience_target | Audience List IDs | 包含的 AudienceList ID 列表（如上传的 MMP 1st-party 数据） | string |  | true | true | true | false | false |
| audience_target.audience_type | moloco | audience_target | 受众类型 | 受众类型。LOOKALIKE=类似受众；RETARGETING=再营销；CRM=客户管理；PROSPECTING=拉新 | single_select | UNKNOWN_AUDIENCE_TYPE, LOOKALIKE, RETARGETING, CRM, PROSPECTING | true | true | true | false | false |
| audience_target.targeting_condition | moloco | audience_target | Ad-hoc 定向条件 | Ad-hoc 定向条件（与 audience_list_ids 二选一） | string |  | true | false | false | false | true |
| audience_list.ad_account_id | moloco | audience_list | 广告账户 ID | 所属广告账户 ID | string |  | true | true | true | false | false |
| audience_list.title | moloco | audience_list | 受众列表名称 | AudienceList 名称 | string |  | true | true | true | false | false |
| audience_list.type | moloco | audience_list | 受众列表类型 | 受众列表类型。DEVICE_ID=设备ID上传；MAILING_LIST=邮箱/电话；LOOKALIKE_SEED=Lookalike 种子；EXTERNAL=第三方；INTERNAL=内部数据 | single_select | UNKNOWN_AUDIENCE_LIST_TYPE, DEVICE_ID, MAILING_LIST, LOOKALIKE_SEED, EXTERNAL, INTERNAL | true | true | true | false | false |
| campaign.goal.type | moloco | campaign | 优化目标类型 | 广告优化目标类型 | enum | OPTIMIZE_CPI_FOR_APP_UA, OPTIMIZE_CPA_FOR_APP_UA, OPTIMIZE_CPA_FOR_APP_RE, OPTIMIZE_ROAS_FOR_APP_UA, OPTIMIZE_ROAS_FOR_APP_RE | true | true | true | false | true |
| campaign.goal.optimize_app_installs.target_cpi | moloco | campaign | 目标 CPI | 目标每安装成本（{currency, amount_micros}） | object |  | true | false | false | false | true |
| campaign.goal.optimize_app_installs.mode | moloco | campaign | CPI 优化模式 | CPI 优化模式（TARGET_CPI_CENTRIC） | enum | UNKNOWN_OPTIMIZE_MODE, TARGET_CPI_CENTRIC | true | false | false | false | true |
| campaign.goal.optimize_action_events.target_event | moloco | campaign | 目标 CPA 事件 | CPA 优化的目标事件（MMP 事件名） | string |  | true | false | false | false | true |
| campaign.goal.optimize_action_events.target_cpa | moloco | campaign | 目标 CPA 金额 | 目标每行动成本（{currency, amount_micros}） | object |  | true | false | false | false | true |
| campaign.goal.optimize_roas.target_roas | moloco | campaign | 目标 ROAS | 目标广告支出回报率（如 1.5 = 150%） | double |  | true | false | false | false | true |
| campaign.goal.optimize_roas.target_event | moloco | campaign | ROAS 目标事件 | ROAS 优化的收入事件 | string |  | true | false | false | false | true |
| ad_group.capper.imp_interval.amount | moloco | ad_group | 展示频次间隔-数量 | 同一用户（ADID）的最小广告展示间隔数量（如 12 / 1） | string |  | true | false | false | false | true |
| ad_group.capper.imp_interval.unit | moloco | ad_group | 展示频次间隔-单位 | 间隔时间单位（UNKNOWN_TIME_UNIT / HOUR / MINUTE） | enum | UNKNOWN_TIME_UNIT, HOUR, MINUTE | true | false | false | false | true |
| ad_group.user_buckets | moloco | ad_group | 用户分桶 | 用于流量控制的用户分桶配置 | array&lt;object&gt; |  | true | false | false | false | true |
| ad_group.audience.targeting_condition.media_channel_type | moloco | ad_group | 定向条件-媒体渠道类型 | 媒体渠道类型筛选（UNKNOWN_MEDIA_CHANNEL_TYPE 等） | enum | UNKNOWN_MEDIA_CHANNEL_TYPE | true | false | false | false | true |
| ad_group.audience.targeting_condition.coppa_acceptance | moloco | ad_group | 定向条件-COPPA | 儿童在线隐私保护法合规设置（UNKNOWN_COPPA 等） | enum | UNKNOWN_COPPA | true | false | false | false | true |
| ad_group.audience.targeting_condition.skan_traffic | moloco | ad_group | 定向条件-SKAN 流量 | SKAdNetwork 流量筛选（UNKNOWN_SKAN 等，仅 iOS） | enum | UNKNOWN_SKAN | true | false | false | false | true |
| audience_target.targeting_condition.custom_audience_set.include_having_any.user_lists | moloco | audience_target | 自定义受众-包含(任一) | 包含命中任一 CustomerSet 的用户 | array&lt;string&gt; |  | true | false | false | false | true |
| audience_target.targeting_condition.custom_audience_set.include_having_all.user_lists | moloco | audience_target | 自定义受众-包含(全部) | 包含命中所有 CustomerSet 的用户 | array&lt;string&gt; |  | true | false | false | false | true |
| audience_target.targeting_condition.custom_audience_set.exclude_having_any.user_lists | moloco | audience_target | 自定义受众-排除(任一) | 排除命中任一 CustomerSet 的用户 | array&lt;string&gt; |  | true | false | false | false | true |
| audience_target.targeting_condition.custom_audience_set.exclude_having_all.user_lists | moloco | audience_target | 自定义受众-排除(全部) | 排除命中所有 CustomerSet 的用户 | array&lt;string&gt; |  | true | false | false | false | true |
| audience_target.targeting_condition.media_channel_type | moloco | audience_target | 媒体渠道类型 | 媒体渠道筛选（UNKNOWN_MEDIA_CHANNEL_TYPE 等） | enum | UNKNOWN_MEDIA_CHANNEL_TYPE | true | false | false | false | true |
| audience_target.targeting_condition.coppa_acceptance | moloco | audience_target | COPPA 合规 | 儿童隐私保护法设置（UNKNOWN_COPPA 等） | enum | UNKNOWN_COPPA | true | false | false | false | true |
| audience_target.targeting_condition.skan_traffic | moloco | audience_target | SKAN 流量 | SKAdNetwork 流量筛选（UNKNOWN_SKAN 等，仅 iOS） | enum | UNKNOWN_SKAN | true | false | false | false | true |
| customer_set.ad_account_id | moloco | customer_set | 广告账户 ID | 所属广告账户 ID（Query Param） | string |  | true | true | true | false | true |
| customer_set.title | moloco | customer_set | 名称 | CustomerSet 名称 | string |  | true | true | true | false | true |
| customer_set.description | moloco | customer_set | 描述 | 描述 | string |  | true | false | false | false | true |
| customer_set.id_type | moloco | customer_set | ID 类型 | 设备 ID 类型（GOOGLE_ADID / APPLE_IDFA，不可混用） | enum | GOOGLE_ADID, APPLE_IDFA | true | true | true | false | true |
| customer_set.data_file_path | moloco | customer_set | 数据文件路径 | 通过 Creative Asset Upload API 上传的 CSV 文件 GCS URL | string |  | true | true | true | false | true |
| creative_group.feature | moloco | creative_group | 创意特征 | CreativeGroup 的特征及配置（feature.type: UNKNOWN_CREATIVE_FEATURE_TYPE / GENERAL / DYNAMIC_CREATIVE） | object |  | true | false | false | false | true |
| creative_group.publisher_properties | moloco | creative_group | 发布商属性 | 针对发布商的配置属性（video_target_ad_position: DEFAULT 等） | object |  | true | false | false | false | true |
