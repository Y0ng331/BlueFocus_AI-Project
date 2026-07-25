"""State Tools - ADK FunctionTools for writing form data to SessionState."""
from google.adk.tools import ToolContext
from loguru import logger


def inner_materials_state(
    time_range: str,
    category: str,
    platform: str = None,
    keywords: str = None,
    min_views: int = None,
    report_type: str = "爆款分析",
    tool_context: ToolContext = None,
) -> dict:
    """
    将内部素材查询表单写入 SessionState。

    Args:
        time_range: 时间范围（近7天/近15天/近30天/近90天）
        category: 素材品类
        platform: 投放平台（可选）
        keywords: 关键词，逗号分隔（可选）
        min_views: 最低播放量（可选）
        report_type: 报告类型
        tool_context: ADK tool context
    """
    form_data = {
        "source": "inner",
        "time_range": time_range,
        "category": category,
        "platform": platform,
        "report_type": report_type,
        "extra_filters": {},
    }
    if keywords:
        form_data["extra_filters"]["keywords"] = [k.strip() for k in keywords.split(",")]
    if min_views:
        form_data["extra_filters"]["min_views"] = min_views

    if tool_context:
        tool_context.state["request_form"] = form_data
    logger.info(f"State updated: request_form = {form_data}")
    return {"status": "success", "message": "内部素材表单已记录", "form_data": form_data}


def outer_materials_ecommerce_state(
    time_range: str,
    category: str,
    platform: str,
    price_range: str = None,
    min_sales: int = None,
    report_type: str = "爆款分析",
    tool_context: ToolContext = None,
) -> dict:
    """
    将外部电商素材查询表单写入 SessionState。

    Args:
        time_range: 时间范围
        category: 商品品类
        platform: 电商平台
        price_range: 价格区间（可选）
        min_sales: 最低销量（可选）
        report_type: 报告类型
        tool_context: ADK tool context
    """
    form_data = {
        "source": "ecommerce",
        "time_range": time_range,
        "category": category,
        "platform": platform,
        "report_type": report_type,
        "extra_filters": {},
    }
    if price_range:
        form_data["extra_filters"]["price_range"] = price_range
    if min_sales:
        form_data["extra_filters"]["min_sales"] = min_sales

    if tool_context:
        tool_context.state["request_form"] = form_data
    logger.info(f"State updated: request_form = {form_data}")
    return {"status": "success", "message": "电商素材表单已记录", "form_data": form_data}


def outer_materials_game_state(
    time_range: str,
    game_type: str,
    platform: str = None,
    region: str = None,
    report_type: str = "爆款分析",
    tool_context: ToolContext = None,
) -> dict:
    """
    将外部游戏素材查询表单写入 SessionState。

    Args:
        time_range: 时间范围
        game_type: 游戏类型
        platform: 投放平台（可选）
        region: 地区（可选）
        report_type: 报告类型
        tool_context: ADK tool context
    """
    form_data = {
        "source": "game",
        "time_range": time_range,
        "category": game_type,
        "platform": platform,
        "report_type": report_type,
        "extra_filters": {},
    }
    if region:
        form_data["extra_filters"]["region"] = region

    if tool_context:
        tool_context.state["request_form"] = form_data
    logger.info(f"State updated: request_form = {form_data}")
    return {"status": "success", "message": "游戏素材表单已记录", "form_data": form_data}


def outer_materials_tool_state(
    time_range: str,
    tool_category: str,
    platform: str = None,
    report_type: str = "爆款分析",
    tool_context: ToolContext = None,
) -> dict:
    """
    将外部工具类素材查询表单写入 SessionState。

    Args:
        time_range: 时间范围
        tool_category: 工具类型
        platform: 投放平台（可选）
        report_type: 报告类型
        tool_context: ADK tool context
    """
    form_data = {
        "source": "tool",
        "time_range": time_range,
        "category": tool_category,
        "platform": platform,
        "report_type": report_type,
        "extra_filters": {},
    }

    if tool_context:
        tool_context.state["request_form"] = form_data
    logger.info(f"State updated: request_form = {form_data}")
    return {"status": "success", "message": "工具类素材表单已记录", "form_data": form_data}


