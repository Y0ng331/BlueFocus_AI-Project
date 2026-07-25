# Meta 广告字段元数据 (tbl_api_metadata)

数据来源: AdsWin X 字段对齐配置与字典底表.xlsx - Meta Sheet

共 91 个字段定义

---

| api_field_path | media | field_level | display_name | desc | data_type | allowed_values | is_active | is_mandatory | is_default | is_reference | is_cross_multiply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| campaign.account_id | meta | campaign | 账户 ID | 广告账户 ID，格式为 act_XXXXXXXXX，在 URL 路径中传入 | string |  | true | true | true | false | false |
| campaign.name | meta | campaign | 广告系列名称 | 此广告系列的名称。支持表情符号。 | string |  | true | true | true | false | false |
| campaign.objective | meta | campaign | 广告目标 | 广告系列的目标。指定此参数后，API 将验证在该广告系列下创建的所有广告是否与该目标一致。随 Marketing API v17.0 发布，旧目标将停用，推荐使用 OUTCOME_* 前缀的新目标。 | single_select | STORE_VISITS, OUTCOME_AWARENESS, OUTCOME_TRAFFIC, OUTCOME_ENGAGEMENT, OUTCOME_LEADS, OUTCOME_APP_PROMOTION, OUTCOME_SALES, APP_INSTALLS, BRAND_AWARENESS, CONVERSIONS, EVENT_RESPONSES, LEAD_GENERATION, LINK_CLICKS, LOCAL_AWARENESS, MESSAGES, OFFER_CLAIMS, PAGE_LIKES, POST_ENGAGEMENT, PRODUCT_CATALOG_SALES, REACH, VIDEO_VIEWS | true | true | true | false | true |
| campaign.special_ad_categories | meta | campaign | 特殊广告类别 | 必填字段。声明广告是否涉及住房、就业、信贷、政治、在线赌博或金融产品。无特殊类别时传 [] 或包含 NONE。 | multi_select | NONE, EMPLOYMENT, HOUSING, CREDIT, ISSUES_ELECTIONS_POLITICS, ONLINE_GAMBLING_AND_GAMING, FINANCIAL_PRODUCTS_SERVICES | true | true | true | false | false |
| campaign.status | meta | campaign | 广告系列状态 | 创建时只有 ACTIVE 和 PAUSED 是有效的。 | single_select | ACTIVE, PAUSED | true | true | true | false | false |
| campaign.buying_type | meta | campaign | 购买类型 | 默认值：AUCTION。RESERVED 适用于覆盖和频次广告。创建后不可修改。 | single_select | AUCTION, RESERVED | true | false | false | false | false |
| campaign.daily_budget | meta | campaign | 日预算 | 此广告系列的单日预算（单位为最小货币单位，如美分）。 | number |  | true | false | true | false | false |
| campaign.lifetime_budget | meta | campaign | 总预算 | 此广告系列的总预算（最小货币单位）。 | number |  | true | false | false | false | false |
| campaign.bid_strategy | meta | campaign | 出价策略 | LOWEST_COST_WITHOUT_CAP / LOWEST_COST_WITH_BID_CAP / COST_CAP / LOWEST_COST_WITH_MIN_ROAS | single_select | LOWEST_COST_WITHOUT_CAP, LOWEST_COST_WITH_BID_CAP, COST_CAP, LOWEST_COST_WITH_MIN_ROAS | true | false | true | false | false |
| campaign.spend_cap | meta | campaign | 花费上限 | 广告系列的花费上限（最小值为 100 美元或当地等值）。设为 922337203685478 可移除上限。 | number |  | true | false | false | false | false |
| campaign.special_ad_category_country | meta | campaign | 特殊广告类别国家 | 当 special_ad_categories 包含 HOUSING/EMPLOYMENT/CREDIT 时可能需要指定适用的国家。 | multi_select | reference | true | false | false | true | false |
| campaign.is_skadnetwork_attribution | meta | campaign | SKAdNetwork 归因 | 如要创建 iOS 14 广告系列，请为此广告系列启用 SKAdNetwork 归因。 | single_select | true, false | true | false | false | false | false |
| campaign.promoted_object | meta | campaign | 推广对象（系列级） | 创建 Meta iOS 14+ 应用推广广告系列时必须提供。子字段包括 application_id、object_store_url 等 | string |  | true | false | false | false | false |
| adset.campaign_id | meta | adset | 广告系列 ID | 要在其中添加此广告组的广告系列。 | string |  | true | true | true | false | false |
| adset.name | meta | adset | 广告组名称 | 广告组名称，长度上限为 400 个字符。支持表情。 | string |  | true | true | true | false | false |
| adset.status | meta | adset | 广告组状态 | 创建时只有 ACTIVE 和 PAUSED 是有效状态。 | single_select | ACTIVE, PAUSED | true | true | true | false | false |
| adset.optimization_goal | meta | adset | 优化目标 | 广告组优化目标。与 Campaign.objective 强联动。 | single_select | NONE, APP_INSTALLS, AD_RECALL_LIFT, ENGAGED_USERS, EVENT_RESPONSES, IMPRESSIONS, LEAD_GENERATION, QUALITY_LEAD, LINK_CLICKS, OFFSITE_CONVERSIONS, PAGE_LIKES, POST_ENGAGEMENT, QUALITY_CALL, REACH, LANDING_PAGE_VIEWS, VISIT_INSTAGRAM_PROFILE, ENGAGED_PAGE_VIEWS, VALUE, THRUPLAY, DERIVED_EVENTS, CONVERSATIONS, IN_APP_VALUE, MESSAGING_PURCHASE_CONVERSION, SUBSCRIBERS, REMINDERS_SET, MEANINGFUL_CALL_ATTEMPT, PROFILE_VISIT, PROFILE_AND_PAGE_ENGAGEMENT | true | true | true | false | false |
| adset.billing_event | meta | adset | 计费事件 | 计费事件。IMPRESSIONS：在广告展示时付费；LINK_CLICKS：在点击链接时付费；THRUPLAY：为完整播放或至少15秒付费。 | single_select | CLICKS, APP_INSTALLS, IMPRESSIONS, LINK_CLICKS, NONE, OFFER_CLAIMS, PAGE_LIKES, POST_ENGAGEMENT, THRUPLAY, PURCHASE, LISTING_INTERACTION | true | true | true | false | false |
| adset.daily_budget | meta | adset | 日预算 | 单日预算（最小货币单位）。与 lifetime_budget 二选一。CBO 开启时在 Campaign 层设置。 | number |  | true | false | true | false | false |
| adset.lifetime_budget | meta | adset | 总预算 | 总预算。使用时必须设置 end_time。 | number |  | true | false | false | false | false |
| adset.bid_strategy | meta | adset | 出价策略 | 同 Campaign 层描述。CBO 关闭时在此层设置。 | single_select | LOWEST_COST_WITHOUT_CAP, LOWEST_COST_WITH_BID_CAP, COST_CAP, LOWEST_COST_WITH_MIN_ROAS | true | false | true | false | false |
| adset.bid_amount | meta | adset | 出价金额 | 竞价上限或目标费用。对于 USD/EUR 货币，竞价金额单位是分。对于 IMPRESSION 或 REACH 的广告，竞价金额为每千次展示的竞价，至少 2 美分。bid_strategy = BID_CAP / COST_CAP 时必填。 | number |  | true | false | false | false | false |
| adset.start_time | meta | adset | 投放开始时间 | 广告组的开始时间，如 2015-03-12 23:59:59-07:00 或 UTC UNIX 时间戳。 | datetime |  | true | false | false | false | false |
| adset.end_time | meta | adset | 投放结束时间 | 结束时间。指定 lifetime_budget 时为必填项。创建单日预算广告组时要指定 end_time=0 以设为无结束日期。 | datetime |  | true | false | false | false | false |
| adset.destination_type | meta | adset | 目标位置类型 | 广告组中广告的目标位置。与 Campaign.objective 联动，决定广告点击后的跳转目标。 | single_select | WEBSITE, APP, MESSENGER, APPLINKS_AUTOMATIC, WHATSAPP, INSTAGRAM_DIRECT, FACEBOOK, SHOP_AUTOMATIC, ON_AD, ON_POST, ON_VIDEO, ON_PAGE, INSTAGRAM_PROFILE, FACEBOOK_PAGE, IMAGINE | true | false | false | false | false |
| adset.pacing_type | meta | adset | 投放速度 | 定义调控类型，默认为标准调控。 | string |  | true | false | false | false | false |
| adset.adset_schedule | meta | adset | 分时段投放 | 广告组排期，表示单天的投放排期。子字段包含 start_minute / end_minute / days 等。仅 lifetime_budget 时可用。 | string |  | true | false | false | false | false |
| adset.is_dynamic_creative | meta | adset | 动态素材 | 表示广告组只能用于动态素材。开启后 Ad Creative 需使用 asset_feed_spec。默认 false。 | single_select | true, false | true | false | false | false | false |
| adset.attribution_spec | meta | adset | 归因设置 | 用于归因转化操作以进行优化的转化归因参数。支持的时间范围长度因优化目标和广告目标而异。 | string |  | true | false | false | false | false |
| adset.frequency_control_specs | meta | adset | 频次控制 | 此广告组的频次控制参数数组。仅可在以 REACH 和 THRUPLAY 作为成效目标的广告组中写入此字段。 | string |  | true | false | false | false | false |
| adset.rf_prediction_id | meta | adset | 覆盖和频次预估 ID | 覆盖和频次预估编号。Campaign.buying_type = RESERVED 时需要。 | string |  | true | false | false | false | false |
| adset.targeting | meta | adset | 定向（总对象） | 广告组的定位结构。必须指定至少一个国家/地区。 | string |  | true | true | true | false | true |
| adset.targeting.geo_locations.countries | meta | adset | 地区-国家 | 国家/地区定位。需要国家/地区代码数组。ISO 国家代码，如 US / JP / GB | multi_select | reference | true | true | true | true | true |
| adset.targeting.geo_locations.regions | meta | adset | 地区-地域/州 | 州、省或地区。限值：200。 | string |  | true | false | false | false | true |
| adset.targeting.geo_locations.cities | meta | adset | 地区-城市 | 指定城市及周边范围（10至50英里或17至80公里）。限值：250。 | string |  | true | false | false | false | true |
| adset.targeting.geo_locations.zips | meta | adset | 地区-邮编 | 按邮编定位。限值：50,000。special_ad_categories = HOUSING/EMPLOYMENT/CREDIT 时受限 | string |  | true | false | false | false | true |
| adset.targeting.geo_locations.custom_locations | meta | adset | 地区-自定义位置 | 以纬度和经度或地址的形式提供确切地区，将其用作区域的中心。可指定半径（1至80公里）。限值：200。 | string |  | true | false | false | false | false |
| adset.targeting.geo_locations.geo_markets | meta | adset | 地区-地理市场 | 使用 DMA 和/或 Comscore Markets 划分的地理市场。限值：2500。 | string |  | true | false | false | false | true |
| adset.targeting.geo_locations.location_types | meta | adset | 地区定向类型 | home = 个人主页所在地；recent = 根据移动设备数据确定的最近地区。默认为 [home, recent]。 | multi_select | home, recent | true | false | false | false | false |
| adset.targeting.geo_locations.country_groups | meta | adset | 国家/地区组 | 全球地理区域及自由贸易区。可替代 countries 使用。 | multi_select | worldwide, europe, asia, north_america, africa, eea, mercosur, nafta | true | false | false | false | true |
| adset.targeting.excluded_geo_locations | meta | adset | 排除地区 | 排除的地理区域定向。 | string |  | true | false | false | false | false |
| adset.targeting.age_min | meta | adset | 年龄-最小 | 最小年龄。13岁起。默认 18。special_ad_categories 限制时不可用。 | number | 13-65 | true | false | false | false | true |
| adset.targeting.age_max | meta | adset | 年龄-最大 | 最大年龄。65岁止。默认 65。special_ad_categories 限制时不可用。 | number | 13-65 | true | false | false | false | true |
| adset.targeting.genders | meta | adset | 性别 | 按性别定位。[0]=不限（默认）/ [1]=男 / [2]=女。special_ad_categories 限制时不可用。 | multi_select | 0, 1, 2 | true | false | false | false | true |
| adset.targeting.flexible_spec[].interests | meta | adset | 兴趣定向 | 根据用户兴趣、点赞的公共主页进行定位。包含 id 和可选 name 字段。 | multi_select | reference | true | false | false | true | true |
| adset.targeting.flexible_spec[].behaviors | meta | adset | 行为定向 | 根据数字活动、设备、购买活动、旅游活动定位。包含 id 和可选 name 字段。 | multi_select | reference | true | false | false | true | true |
| adset.targeting.publisher_platforms | meta | adset | 版位-平台 | 投放平台。不填则为自动版位（Advantage+ Placements）。 | multi_select | facebook, instagram, audience_network, messenger | true | false | false | false | true |
| adset.targeting.facebook_positions | meta | adset | 版位-Facebook 位置 | 需配合 publisher_platforms 包含 facebook。 | multi_select | feed, right_hand_column, instant_article, marketplace, video_feeds, story, search, suggested_video, rewarded_video | true | false | false | false | true |
| adset.targeting.device_platforms | meta | adset | 版位-设备 | 投放设备平台。 | multi_select | mobile, desktop | true | false | false | false | true |
| adset.targeting.custom_audiences | meta | adset | 自定义受众 | 自定义受众（含 Lookalike）。 | multi_select | reference | true | false | false | true | true |
| adset.targeting.excluded_custom_audiences | meta | adset | 排除受众 | 排除的自定义受众。 | multi_select | reference | true | false | false | true | true |
| adset.promoted_object | meta | adset | 推广对象（总对象） | 此广告组通过其所有广告促销的目标。对于某些广告目标，必须提供此参数。与 Campaign.objective 和 optimization_goal 强联动。 | string |  | true | false | false | false | false |
| adset.promoted_object.pixel_id | meta | adset | Pixel ID | Meta Pixel 像素代码编号。optimization_goal = OFFSITE_CONVERSIONS / VALUE / LANDING_PAGE_VIEWS 时需要 | string |  | true | false | false | false | false |
| adset.promoted_object.custom_event_type | meta | adset | 转化事件类型 | 转化事件类型。optimization_goal = OFFSITE_CONVERSIONS 时必填。 | single_select | PURCHASE, LEAD, COMPLETE_REGISTRATION, ADD_PAYMENT_INFO, ADD_TO_CART, INITIATE_CHECKOUT, SEARCH, VIEW_CONTENT, CONTACT, CUSTOMIZE_PRODUCT, DONATE, FIND_LOCATION, SCHEDULE, START_TRIAL, SUBMIT_APPLICATION, SUBSCRIBE, OTHER | true | false | false | false | false |
| adset.promoted_object.custom_event_str | meta | adset | 自定义事件名称 | 自定义转化事件名称。当 custom_event_type = OTHER 时使用。 | string |  | true | false | false | false | false |
| ad.adset_id | meta | ad | 广告组 ID | 广告组的编号。也可使用 adset_spec 内联创建新广告组（二选一） | string |  | true | true | true | false | false |
| ad.name | meta | ad | 广告名称 | 广告的名称。支持表情。 | string |  | true | true | true | false | false |
| ad.creative | meta | ad | 广告创意 | 此为创建广告时的必填字段。要用于此广告的广告创意的编号或创意参数。两种传入方式：① 引用已有创意：{creative_id: <CREATIVE_ID>} ② 内联创意参数：{creative: {name, object_story_spec}} | string |  | true | true | true | false | false |
| ad.status | meta | ad | 广告状态 | 创建时只有 ACTIVE 和 PAUSED 是有效的。创建广告时，广告会先进入广告审核流程，审核结束后状态会变为 PENDING_REVIEW。测试时建议设为 PAUSED。 | single_select | ACTIVE, PAUSED | true | true | true | false | false |
| ad.conversion_domain | meta | ad | 转化网域 | 发生转化的网域。使用 Pixel 转化追踪的广告系列时必须提供。此字段应只包含第一和第二级域，例如 facebook.com。 | string |  | true | false | false | false | false |
| ad.tracking_specs | meta | ad | 追踪参数 | 通过追踪参数，您可以记录用户对广告采取的操作。 | string |  | true | false | false | false | false |
| ad.ad_schedule_start_time | meta | ad | 广告排期-开始 | 单个广告的开始时间。如果未定义，广告将按广告系列的排期投放。仅适用于销量和应用推广广告系列。 | datetime |  | true | false | false | false | false |
| ad.ad_schedule_end_time | meta | ad | 广告排期-结束 | 单个广告的结束时间。如果未定义，广告将按广告系列的排期投放。仅适用于销量和应用推广广告系列。 | datetime |  | true | false | false | false | false |
| ad_creative.name | meta | ad_creative | 创意名称 | 广告账户资源库中显示的广告创意名称。字符数上限为 100。 | string |  | true | false | true | false | false |
| ad_creative.object_story_id | meta | ad_creative | 公共主页帖子 ID | 要在广告中使用的 Facebook 公共主页帖子编号。图片大小不得超过 8 MB。与 object_story_spec 二选一。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec | meta | ad_creative | 创意内容规格 | 如果想要新建公共主页隐藏帖，可以使用此参数。公共主页编号和内容，用于新建公共主页隐藏帖。使用内容指定 link_data、photo_data、video_data、text_data 或 template_data。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.page_id | meta | ad_creative | Facebook Page ID | 发布广告的 Facebook 公共主页 ID。所有通过 object_story_spec 创建的广告都必须指定一个 Page。 | string |  | true | false | true | false | false |
| ad_creative.url_tags | meta | ad_creative | URL 追踪参数 | 查询字符串参数，将附加到点击广告时打开的网址。如 utm_source=facebook&utm_medium=cpc | string |  | true | false | false | false | false |
| ad_creative.authorization_category | meta | ad_creative | 政治广告标记 | 创建政治类广告创意时使用 POLITICAL_WITH_DIGITALLY_CREATED_MEDIA 值。Campaign 的 special_ad_categories 包含 ISSUES_ELECTIONS_POLITICS 时需要。 | single_select | POLITICAL, POLITICAL_WITH_DIGITALLY_CREATED_MEDIA | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.image_hash | meta | ad_creative | 素材-图片 | 图片哈希值。需先通过 POST /act_{id}/adimages 上传图片获得 hash。图片广告时必填 | string |  | true | false | true | false | false |
| ad_creative.object_story_spec.link_data.link | meta | ad_creative | 落地页链接 | 用户点击后跳转的目标 URL。 | URL |  | true | true | true | false | false |
| ad_creative.object_story_spec.link_data.message | meta | ad_creative | 正文 | 广告正文（显示在图片/视频上方的文字）。推荐长度 90 字符。 | string |  | true | false | true | false | false |
| ad_creative.object_story_spec.link_data.name | meta | ad_creative | 标题（Headline） | 链接式广告的标题（显示在图片/视频下方）。推荐长度 25 字符。 | string |  | true | false | true | false | false |
| ad_creative.object_story_spec.link_data.description | meta | ad_creative | 描述 | 广告描述（显示在标题下方的辅助文字）。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.call_to_action | meta | ad_creative | CTA 按钮 | 行动号召按钮。使用 type 指定按钮文本，value.link 指定点击目标。 | string | SHOP_NOW, LEARN_MORE, SIGN_UP, BOOK_TRAVEL, WATCH_VIDEO, APPLY_NOW, CONTACT_US, BUY_NOW, GET_OFFER, DOWNLOAD, ORDER_NOW, ADD_TO_CART, SUBSCRIBE, DONATE_NOW, MESSAGE_PAGE, WHATSAPP_MESSAGE, INSTALL_APP, USE_APP, PLAY_GAME, CALL_NOW | true | false | false | false | true |
| ad_creative.object_story_spec.link_data.caption | meta | ad_creative | 展示链接 | 展示链接文本，用于自定义行动号召说明。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.video_data.video_id | meta | ad_creative | 素材-视频 | 视频 ID。需先通过 POST /act_{id}/advideos 上传视频获得 ID。与 link_data 互斥。 | string |  | true | false | true | false | false |
| ad_creative.object_story_spec.video_data.image_url | meta | ad_creative | 视频封面图 | 视频缩略图/封面图 URL。 | URL |  | true | false | false | false | false |
| ad_creative.object_story_spec.video_data.call_to_action | meta | ad_creative | 视频 CTA | 视频广告的行动号召按钮。 | string | SHOP_NOW, LEARN_MORE, SIGN_UP, BOOK_TRAVEL, WATCH_VIDEO, APPLY_NOW, CONTACT_US, BUY_NOW, GET_OFFER, DOWNLOAD, ORDER_NOW, ADD_TO_CART, SUBSCRIBE, DONATE_NOW, MESSAGE_PAGE, WHATSAPP_MESSAGE, INSTALL_APP, USE_APP, PLAY_GAME, CALL_NOW | true | false | false | false | true |
| ad_creative.object_story_spec.video_data.title | meta | ad_creative | 视频标题 | 视频广告标题。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.video_data.message | meta | ad_creative | 视频正文 | 视频广告正文。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments | meta | ad_creative | 轮播素材列表 | 轮播广告的子素材数组。每项可含 image_hash/video_id、link、name、description。需同时设置 link_data.link 作为默认链接。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments[].image_hash | meta | ad_creative | 轮播子项-图片 | 该轮播卡片的图片哈希。每个子项需有 image_hash 或 video_id | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments[].video_id | meta | ad_creative | 轮播子项-视频 | 该轮播卡片的视频 ID（可选，可替代图片）。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments[].link | meta | ad_creative | 轮播子项-链接 | 该轮播卡片的跳转链接。 | URL |  | true | true | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments[].name | meta | ad_creative | 轮播子项-标题 | 该轮播卡片的标题。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.link_data.child_attachments[].description | meta | ad_creative | 轮播子项-描述 | 该轮播卡片的描述。 | string |  | true | false | false | false | false |
| ad_creative.object_story_spec.instagram_actor_id | meta | ad_creative | Instagram 账号 | 关联的 Instagram 账号 ID。投放 Instagram 版位时建议填写。 | string |  | true | false | false | false | false |
| ad_creative.asset_feed_spec | meta | ad_creative | 动态素材 | 用于动态素材进行自动实验，并投放广告创意的不同版本。Ad Set 的 is_dynamic_creative = true 时使用。 | string |  | true | false | false | false | false |
| ad_creative.degrees_of_freedom_spec | meta | ad_creative | 进阶赋能型创意变换 | 指定针对给定创意启用的变换类型。 | string |  | true | false | false | false | false |
| ad_creative.platform_customizations | meta | ad_creative | 版位素材定制 | 指定要在不同 Facebook 版位上使用的具体素材。 | string |  | true | false | false | false | false |
