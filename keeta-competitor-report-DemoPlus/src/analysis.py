# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - 各章节分析逻辑（含LLM深度分析）"""

import json
import pandas as pd
from config import (
    BRANDS, BENCHMARK_BRAND, CORE_DIRECTIONS, DIRECTION_DIMENSIONS,
    COL_BRAND, COL_IMPRESSION, COL_DAYS, COL_TYPE,
    COL_CHANNEL, COL_DIRECTION, COL_BENEFIT, COL_MERCHANT,
    COL_FOOD_CATEGORY, COL_SCENE, COL_PLAY_TYPE, COL_PEOPLE,
    COL_SCRIPT, COL_HOOK, COL_PRODUCT_STRATEGY, COL_PERSONA,
    COL_CN_TITLE, COL_CN_COPY, COL_URL, COL_THUMBNAIL, COL_DURATION,
)
from data_processor import (
    filter_by_brand, get_new_materials, get_top_new_materials,
    get_trend_materials, brand_channel_stats, benefit_distribution,
    direction_dimension_stats,
)
from llm_client import (
    generate_ch1_briefing, generate_ch3_benefits_summary,
    generate_ch3_direction_analysis, generate_ch4_trend_insight,
    generate_ch5_creative_analysis,
)


def _pct(a: float, b: float) -> str:
    if b == 0:
        return "N/A"
    val = (a - b) / b * 100
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.1f}%"


# ============================================================
# 第一章：重点信息简报
# ============================================================
def chapter1_summary(df: pd.DataFrame, use_llm: bool = True) -> dict:
    """生成第一章数据 + LLM洞察文本。"""
    result = {"brands": {}}
    benchmark_df = filter_by_brand(df, BENCHMARK_BRAND)

    for brand in BRANDS:
        bdf = filter_by_brand(df, brand)
        new_df = get_new_materials(bdf)
        total = len(bdf)
        new_count = len(new_df)
        new_pct = f"{new_count/total*100:.1f}%" if total > 0 else "0%"

        benefits = benefit_distribution(bdf)
        top_benefits = sorted(benefits.items(), key=lambda x: -x[1])[:5]

        directions = bdf[COL_DIRECTION].value_counts().to_dict()
        top_directions = sorted(directions.items(), key=lambda x: -x[1])[:5]

        # 渠道分布
        channel_dist = bdf["渠道分组"].value_counts().to_dict()

        # 素材类型分布
        type_dist = bdf[COL_TYPE].value_counts().to_dict()

        result["brands"][brand] = {
            "total": total,
            "new": new_count,
            "new_pct": new_pct,
            "top_benefits": top_benefits,
            "top_directions": top_directions,
            "channel_dist": channel_dist,
            "type_dist": type_dist,
            "benefits_all": benefits,
        }

    result["benchmark_total"] = len(benchmark_df)
    result["benchmark_new"] = len(get_new_materials(benchmark_df))

    # LLM生成洞察
    if use_llm:
        stats_for_llm = {
            brand: {
                "在投素材总量": info["total"],
                "本周新上素材": info["new"],
                "新素材占比": info["new_pct"],
                "核心方向分布": info["top_directions"],
                "利益点分布": info["top_benefits"],
                "渠道分布": info["channel_dist"],
                "素材类型分布": info["type_dist"],
            }
            for brand, info in result["brands"].items()
        }
        print("    调用LLM生成第一章洞察...")
        result["llm_briefing"] = generate_ch1_briefing(json.dumps(stats_for_llm, ensure_ascii=False, indent=2))
    else:
        result["llm_briefing"] = ""

    return result


# ============================================================
# 第二章：在投素材量与数据表现
# ============================================================
def chapter2_data_performance(df: pd.DataFrame) -> dict:
    """第二章纯数据表格，无需LLM。"""
    benchmark_stats = brand_channel_stats(df, BENCHMARK_BRAND)
    benchmark_total = benchmark_stats[0]["总量"] if benchmark_stats else 0
    benchmark_new = benchmark_stats[0]["新上"] if benchmark_stats else 0

    result = {"brands": {}}
    for brand in BRANDS:
        stats = brand_channel_stats(df, brand)
        if stats and brand != BENCHMARK_BRAND:
            brand_total = stats[0]["总量"]
            brand_new = stats[0]["新上"]
            total_cmp = _pct(benchmark_total, brand_total)
            new_cmp = _pct(benchmark_new, brand_new) if brand_new > 0 else "N/A"
        else:
            total_cmp = "-"
            new_cmp = "-"

        result["brands"][brand] = {
            "stats": stats,
            "total_cmp": total_cmp,
            "new_cmp": new_cmp,
        }

    return result


# ============================================================
# 第三章：本周新上素材分析
# ============================================================
def chapter3_new_materials(df: pd.DataFrame, use_llm: bool = True) -> dict:
    result = {}

    # 3.1 营销利益点统计
    benefits_by_brand = {}
    for brand in BRANDS:
        bdf = filter_by_brand(df, brand)
        new_df = get_new_materials(bdf)
        benefits = benefit_distribution(new_df)
        total = sum(benefits.values())
        top_items = sorted(benefits.items(), key=lambda x: -x[1])[:5]
        items_with_pct = [(k, v, f"{v/total*100:.0f}%" if total > 0 else "0%") for k, v in top_items]
        benefits_by_brand[brand] = items_with_pct
    result["benefits_by_brand"] = benefits_by_brand

    # 3.2 核心方向共性分析 — 按品牌统计
    direction_analysis = {}
    for brand in [b for b in BRANDS if b != BENCHMARK_BRAND]:
        bdf = filter_by_brand(df, brand)
        top_new = get_new_materials(bdf)
        brand_data = {}
        for direction in CORE_DIRECTIONS:
            dims = DIRECTION_DIMENSIONS.get(direction, [])
            dim_stats = {}
            for dim_col in dims:
                if dim_col in top_new.columns:
                    stats = direction_dimension_stats(top_new, direction, dim_col)
                    if stats:
                        dim_stats[dim_col] = stats
            if dim_stats:
                brand_data[direction] = dim_stats
        if brand_data:
            direction_analysis[brand] = brand_data
    result["direction_analysis"] = direction_analysis

    # LLM生成文本
    if use_llm:
        # 3.1 利益点叙事
        benefits_for_llm = {}
        for brand, items in benefits_by_brand.items():
            new_df = get_new_materials(filter_by_brand(df, brand))
            benefits_for_llm[brand] = {
                "新上素材总量": len(new_df),
                "利益点分布": [(k, v, p) for k, v, p in items],
            }
        print("    调用LLM生成3.1利益点分析...")
        result["llm_benefits_summary"] = generate_ch3_benefits_summary(
            json.dumps(benefits_for_llm, ensure_ascii=False, indent=2)
        )

        # 3.2 核心方向叙事
        dir_for_llm = {}
        for brand, brand_data in direction_analysis.items():
            dir_for_llm[brand] = {}
            for direction, dims in brand_data.items():
                dir_for_llm[brand][direction] = {}
                for dim_name, stats in dims.items():
                    dir_for_llm[brand][direction][dim_name] = stats[:5]
        print("    调用LLM生成3.2核心方向分析...")
        result["llm_direction_analysis"] = generate_ch3_direction_analysis(
            json.dumps(dir_for_llm, ensure_ascii=False, indent=2)
        )
    else:
        result["llm_benefits_summary"] = ""
        result["llm_direction_analysis"] = ""

    return result


# ============================================================
# 第四章：趋势素材观察
# ============================================================
def chapter4_trend(df: pd.DataFrame, use_llm: bool = True) -> dict:
    competitors = [b for b in BRANDS if b != BENCHMARK_BRAND]
    trend_df = pd.DataFrame()
    for brand in competitors:
        bdf = filter_by_brand(df, brand)
        trend_df = pd.concat([trend_df, get_trend_materials(bdf)])

    result = {}
    for direction in CORE_DIRECTIONS:
        dims = DIRECTION_DIMENSIONS.get(direction, [])
        dim_data = {}
        for dim_col in dims:
            if dim_col not in trend_df.columns:
                continue
            stats = direction_dimension_stats(trend_df, direction, dim_col)
            if stats:
                top3 = stats[:3]
                all_stats = stats[:10]

                if use_llm:
                    stats_for_llm = json.dumps({
                        "核心方向": direction,
                        "细分维度": dim_col,
                        "全部标签统计": all_stats,
                        "top3": top3,
                    }, ensure_ascii=False, indent=2)
                    print(f"    调用LLM生成第四章洞察: {direction}/{dim_col}...")
                    insight = generate_ch4_trend_insight(direction, dim_col, stats_for_llm)
                else:
                    insight = _fallback_trend_insight(top3)

                dim_data[dim_col] = {
                    "top3": top3,
                    "top3_labels": [s["标签"] for s in top3],
                    "insight": insight,
                }
        if dim_data:
            result[direction] = dim_data

    return result


def _fallback_trend_insight(top3: list) -> str:
    if not top3:
        return "暂无趋势数据"
    labels = [t["标签"] for t in top3]
    counts = [t["数量"] for t in top3]
    total = sum(counts)
    parts = []
    for i, (label, count) in enumerate(zip(labels, counts)):
        pct = f"{count/total*100:.0f}%" if total > 0 else "0%"
        role = ["绝对主力", "辅助", "补充"][min(i, 2)]
        parts.append(f"{label}作为{role}（占比{pct}）")
    return f"top3标签分别为：{'、'.join(labels)}\n核心策略是：以{'，'.join(parts)}。"


# ============================================================
# 第五章：Top素材创意拆解
# ============================================================
def chapter5_top_creative(df: pd.DataFrame, use_llm: bool = True) -> list:
    competitors = [b for b in BRANDS if b != BENCHMARK_BRAND]
    all_new = pd.DataFrame()
    for brand in competitors:
        bdf = filter_by_brand(df, brand)
        new_df = get_new_materials(bdf)
        all_new = pd.concat([all_new, new_df])

    # 如果新素材太少，也取全量中曝光最高的
    if len(all_new) < 3:
        all_comp = pd.DataFrame()
        for brand in competitors:
            all_comp = pd.concat([all_comp, filter_by_brand(df, brand)])
        all_new = all_comp

    results = []
    for direction in CORE_DIRECTIONS:
        ddf = all_new[all_new[COL_DIRECTION] == direction]
        if len(ddf) == 0:
            continue
        top_row = ddf.nlargest(1, COL_IMPRESSION).iloc[0]
        info = {
            "核心方向": direction,
            "品牌": top_row.get(COL_BRAND, ""),
            "素材类型": "视频" if top_row.get(COL_TYPE) == "vid" else "图片",
            "impression": int(top_row.get(COL_IMPRESSION, 0)),
            "投放天数": int(top_row.get(COL_DAYS, 0)),
            "投放渠道": top_row.get(COL_CHANNEL, ""),
            "素材链接": top_row.get(COL_URL, ""),
            "缩略图": top_row.get(COL_THUMBNAIL, ""),
            "素材时长": top_row.get(COL_DURATION, ""),
            "中文文案": str(top_row.get(COL_CN_COPY, "")),
            "中文标题": str(top_row.get(COL_CN_TITLE, "")),
            "tags": {},
        }
        tag_cols = {
            "素材类型": COL_TYPE, "核心方向": COL_DIRECTION, "利益点": COL_BENEFIT,
            "选品策略": COL_PRODUCT_STRATEGY, "合作商家": COL_MERCHANT,
            "食物品类": COL_FOOD_CATEGORY, "场景": COL_SCENE,
            "玩法类型": COL_PLAY_TYPE, "出镜人数": COL_PEOPLE,
            "脚本结构": COL_SCRIPT, "钩子": COL_HOOK,
        }
        for label, col in tag_cols.items():
            val = top_row.get(col, "NA")
            info["tags"][label] = str(val) if pd.notna(val) else "NA"

        # LLM创意拆解
        if use_llm:
            material_for_llm = {
                "品牌": info["品牌"],
                "核心方向": info["核心方向"],
                "素材类型": info["素材类型"],
                "impression": info["impression"],
                "投放天数": info["投放天数"],
                "投放渠道": info["投放渠道"],
                "中文文案": info["中文文案"],
                "中文标题": info["中文标题"],
                "标签": info["tags"],
            }
            print(f"    调用LLM生成第五章创意拆解: {direction}...")
            info["creative_analysis"] = generate_ch5_creative_analysis(
                json.dumps(material_for_llm, ensure_ascii=False, indent=2)
            )
        else:
            info["creative_analysis"] = "【待补充创意拆解】"

        results.append(info)

    return results


# ============================================================
# 汇总
# ============================================================
def run_full_analysis(df: pd.DataFrame, use_llm: bool = True) -> dict:
    """运行全部分析。use_llm=True时调用LLM生成深度分析文本。"""
    print("[分析] 第一章：重点信息简报...")
    ch1 = chapter1_summary(df, use_llm)
    print("[分析] 第二章：在投素材量与数据表现...")
    ch2 = chapter2_data_performance(df)
    print("[分析] 第三章：本周新上素材分析...")
    ch3 = chapter3_new_materials(df, use_llm)
    print("[分析] 第四章：趋势素材观察...")
    ch4 = chapter4_trend(df, use_llm)
    print("[分析] 第五章：Top素材创意拆解...")
    ch5 = chapter5_top_creative(df, use_llm)
    return {
        "chapter1": ch1,
        "chapter2": ch2,
        "chapter3": ch3,
        "chapter4": ch4,
        "chapter5": ch5,
    }
