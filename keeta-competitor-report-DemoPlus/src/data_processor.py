# -*- coding: utf-8 -*-
"""Keeta竞品素材分析周报 - 数据读取与预处理"""

import pandas as pd
import numpy as np
from config import (
    CHANNEL_TO_GROUP, COL_BRAND, COL_IMPRESSION, COL_DAYS, COL_TYPE,
    COL_CHANNEL, COL_DIRECTION, NEW_MATERIAL_MAX_DAYS, TOP_N,
    TREND_MIN_DAYS, TREND_MAX_DAYS, BRANDS,
)


def load_csv(path: str) -> pd.DataFrame:
    """读取CSV文件，处理编码和数据类型转换。"""
    df = pd.read_csv(path, encoding="utf-8-sig")

    # 清理列名中可能的空白
    df.columns = [c.strip() for c in df.columns]

    # 数据类型转换
    df[COL_IMPRESSION] = pd.to_numeric(df[COL_IMPRESSION], errors="coerce").fillna(0).astype(np.int64)
    df[COL_DAYS] = pd.to_numeric(df[COL_DAYS], errors="coerce").fillna(0).astype(int)

    # 品牌名统一小写再映射回标准名
    brand_map = {b.lower(): b for b in BRANDS}
    df[COL_BRAND] = df[COL_BRAND].str.strip().str.lower().map(brand_map).fillna(df[COL_BRAND])

    # 渠道名统一小写
    df[COL_CHANNEL] = df[COL_CHANNEL].str.strip().str.lower()

    # 添加渠道分组列
    df["渠道分组"] = df[COL_CHANNEL].map(CHANNEL_TO_GROUP).fillna("其他")

    return df


def filter_by_brand(df: pd.DataFrame, brand: str) -> pd.DataFrame:
    """按品牌筛选。"""
    return df[df[COL_BRAND] == brand].copy()


def get_new_materials(df: pd.DataFrame) -> pd.DataFrame:
    """筛选投放天数 < 7天的新上素材。"""
    return df[df[COL_DAYS] < NEW_MATERIAL_MAX_DAYS].copy()


def get_top_materials(df: pd.DataFrame, n: int = TOP_N) -> pd.DataFrame:
    """按曝光数降序取TopN。"""
    return df.nlargest(n, COL_IMPRESSION).copy()


def get_top_new_materials(df: pd.DataFrame, n: int = TOP_N) -> pd.DataFrame:
    """Top素材 = 投放天数<7天 且 曝光排名在TopN。"""
    new = get_new_materials(df)
    return new.nlargest(n, COL_IMPRESSION).copy()


def get_trend_materials(df: pd.DataFrame) -> pd.DataFrame:
    """筛选投放天数7-30天的趋势素材。"""
    return df[(df[COL_DAYS] >= TREND_MIN_DAYS) & (df[COL_DAYS] <= TREND_MAX_DAYS)].copy()


def brand_channel_stats(df: pd.DataFrame, brand: str) -> list:
    """
    统计某品牌各渠道分组的素材量和投放天数平均数。
    返回: [{"渠道": "Meta系", "视频": x, "图片": y, "投放天数平均": z}, ...]
    """
    brand_df = filter_by_brand(df, brand)
    results = []

    # 总量统计
    total_vid = len(brand_df[brand_df[COL_TYPE] == "vid"])
    total_img = len(brand_df[brand_df[COL_TYPE] == "img"])
    total_days_avg = round(brand_df[COL_DAYS].mean(), 1) if len(brand_df) > 0 else 0
    new_count = len(get_new_materials(brand_df))
    results.append({
        "渠道": "/",
        "视频": total_vid,
        "图片": total_img,
        "总量": total_vid + total_img,
        "新上": new_count,
        "投放天数平均": total_days_avg,
        "is_total": True,
    })

    # 各渠道分组统计
    for group_name in ["Meta系", "Google系", "TikTok/Kwai", "ironsource"]:
        gdf = brand_df[brand_df["渠道分组"] == group_name]
        if len(gdf) == 0:
            continue
        vid = len(gdf[gdf[COL_TYPE] == "vid"])
        img = len(gdf[gdf[COL_TYPE] == "img"])
        avg_days = round(gdf[COL_DAYS].mean(), 1)
        results.append({
            "渠道": group_name,
            "视频": vid,
            "图片": img,
            "总量": vid + img,
            "新上": 0,
            "投放天数平均": avg_days,
            "is_total": False,
        })

    return results


def benefit_distribution(df: pd.DataFrame) -> dict:
    """统计利益点分布，返回 {利益点: 数量}。"""
    from config import COL_BENEFIT
    counts = df[COL_BENEFIT].value_counts().to_dict()
    return counts


def direction_dimension_stats(df: pd.DataFrame, direction: str, dimension_col: str) -> list:
    """
    统计某核心方向下某细分维度的数量和impression总和。
    返回: [{"标签": x, "数量": n, "impression": m}, ...]
    """
    ddf = df[df[COL_DIRECTION] == direction]
    if len(ddf) == 0:
        return []
    grouped = ddf.groupby(dimension_col).agg(
        数量=(COL_IMPRESSION, "count"),
        impression=(COL_IMPRESSION, "sum"),
    ).reset_index()
    grouped = grouped.sort_values("impression", ascending=False)
    result = []
    for _, row in grouped.iterrows():
        tag = row[dimension_col]
        if pd.isna(tag) or str(tag).strip() in ("", "NA"):
            continue
        result.append({
            "标签": str(tag),
            "数量": int(row["数量"]),
            "impression": int(row["impression"]),
        })
    return result
