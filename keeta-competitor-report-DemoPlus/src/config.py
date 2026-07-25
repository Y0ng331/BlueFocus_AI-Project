# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - 配置常量"""

# 品牌列表（CSV中的实际值）
BRANDS = ["99food", "ifood", "rappi", "Keeta"]

# 对比基准品牌
BENCHMARK_BRAND = "Keeta"

# 渠道分组映射
CHANNEL_GROUPS = {
    "Meta系": ["facebook", "instagram"],
    "Google系": ["youtube", "admob", "pangle"],
    "TikTok/Kwai": ["tiktok", "kwai"],
    "ironsource": ["ironsource"],
}

# 渠道到分组的反向映射
CHANNEL_TO_GROUP = {}
for group, channels in CHANNEL_GROUPS.items():
    for ch in channels:
        CHANNEL_TO_GROUP[ch] = group

# 核心方向列表
CORE_DIRECTIONS = ["FoodX", "KOCX", "ScenarioX", "GameplayX", "TextX"]

# 核心方向对应的细分维度字段
DIRECTION_DIMENSIONS = {
    "FoodX": ["食物品类", "合作商家"],
    "KOCX": ["脚本结构", "钩子", "出镜人数"],
    "ScenarioX": ["场景"],
    "GameplayX": ["玩法类型"],
    "TextX": ["CTA"],
}

# AI标签字段列表
TAG_FIELDS = [
    "素材类型", "核心方向", "利益点", "选品策略", "合作商家",
    "食物品类", "场景", "玩法类型", "出镜人数", "脚本结构",
    "钩子", "人设", "面向人群",
]

# 素材筛选阈值
NEW_MATERIAL_MAX_DAYS = 7       # 新上素材：投放天数 < 7天
TOP_N = 20                      # Top素材取前20
TREND_MIN_DAYS = 7              # 趋势素材：投放天数 >= 7天
TREND_MAX_DAYS = 30             # 趋势素材：投放天数 <= 30天

# CSV字段名（处理BOM）
COL_BRAND = "品牌"
COL_URL = "素材url"
COL_THUMBNAIL = "素材缩略图"
COL_TYPE = "素材类型"
COL_CHANNEL = "渠道"
COL_IMPRESSION = "曝光数"
COL_FIRST_SEEN = "上线时间"
COL_DURATION = "素材时长"
COL_DAYS = "投放天数"
COL_DIRECTION = "核心方向"
COL_BENEFIT = "利益点"
COL_PRODUCT_STRATEGY = "选品策略"
COL_MERCHANT = "合作商家"
COL_FOOD_CATEGORY = "食物品类"
COL_SCENE = "场景"
COL_PLAY_TYPE = "玩法类型"
COL_PEOPLE = "出镜人数"
COL_SCRIPT = "脚本结构"
COL_HOOK = "钩子"
COL_PERSONA = "人设"
COL_AUDIENCE = "面向人群"
COL_CN_TITLE = "中文标题"
COL_CN_COPY = "中文文案"
COL_ORIG_TITLE = "原始字段-打标结果"
COL_ORIG_DATA = "原始字段-数据"
