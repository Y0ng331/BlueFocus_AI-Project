"""Form Schema - Pydantic models for report request forms (from design document)."""
from typing import Optional, List
from enum import Enum
from pydantic import BaseModel, Field


# === Enums (from design document) ===

class MaterialSource(str, Enum):
    INNER = "inner"
    ECOMMERCE = "ecommerce"
    GAME = "game"
    TOOL = "tool"


class TimeRange(str, Enum):
    LAST_7_DAYS = "近7天"
    LAST_15_DAYS = "近15天"
    LAST_30_DAYS = "近30天"
    LAST_90_DAYS = "近90天"


class Platform(str, Enum):
    DOUYIN = "抖音"
    KUAISHOU = "快手"
    XIAOHONGSHU = "小红书"
    WECHAT = "微信视频号"


class ReportType(str, Enum):
    HOT_ANALYSIS = "爆款分析"
    COMPETITOR = "竞品对比"
    TREND = "趋势洞察"
    REVIEW = "效果复盘"


# === Form Schemas (matching design document) ===

class InnerMaterialsForm(BaseModel):
    """内部素材查询表单"""
    source: MaterialSource = MaterialSource.INNER
    time_range: TimeRange = Field(..., description="时间范围")
    category: str = Field(..., description="素材品类")
    platform: Optional[Platform] = Field(None, description="投放平台")
    keywords: Optional[List[str]] = Field(None, description="关键词筛选")
    min_views: Optional[int] = Field(None, description="最低播放量")
    report_type: ReportType = Field(ReportType.HOT_ANALYSIS, description="报告类型")


class OuterMaterialsEcommerceForm(BaseModel):
    """外部电商素材查询表单"""
    source: MaterialSource = MaterialSource.ECOMMERCE
    time_range: TimeRange = Field(..., description="时间范围")
    category: str = Field(..., description="商品品类")
    platform: Platform = Field(..., description="电商平台")
    price_range: Optional[str] = Field(None, description="价格区间")
    min_sales: Optional[int] = Field(None, description="最低销量")
    report_type: ReportType = Field(ReportType.HOT_ANALYSIS, description="报告类型")


class OuterMaterialsGameForm(BaseModel):
    """外部游戏素材查询表单"""
    source: MaterialSource = MaterialSource.GAME
    time_range: TimeRange = Field(..., description="时间范围")
    game_type: str = Field(..., description="游戏类型")
    platform: Optional[Platform] = Field(None, description="投放平台")
    region: Optional[str] = Field(None, description="地区")
    report_type: ReportType = Field(ReportType.HOT_ANALYSIS, description="报告类型")


class OuterMaterialsToolForm(BaseModel):
    """外部工具类素材查询表单"""
    source: MaterialSource = MaterialSource.TOOL
    time_range: TimeRange = Field(..., description="时间范围")
    tool_category: str = Field(..., description="工具类型")
    platform: Optional[Platform] = Field(None, description="投放平台")
    report_type: ReportType = Field(ReportType.HOT_ANALYSIS, description="报告类型")


# === Unified Request Form ===

class RequestForm(BaseModel):
    """Unified request form stored in session.state['request_form']"""
    source: MaterialSource
    time_range: TimeRange
    category: str = ""
    platform: Optional[str] = None
    report_type: ReportType = ReportType.HOT_ANALYSIS
    extra_filters: dict = Field(default_factory=dict)
    user_requirements: str = ""

    def to_claude_context(self) -> dict:
        """Convert to dict format for Claude execution layer."""
        return {
            "source_type": self.source.value,
            "filters": {
                "time_range": self.time_range.value,
                "category": self.category,
                "platform": self.platform,
                **self.extra_filters,
            },
            "report_type": self.report_type.value,
            "requirements": self.user_requirements,
        }
