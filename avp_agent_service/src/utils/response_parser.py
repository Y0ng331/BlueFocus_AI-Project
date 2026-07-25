"""
统一的 Tool 响应解析器

支持多种 tool 返回格式，提供一致的错误信息提取和展示策略。
适配 EDS 服务、其他外部服务和简单工具的响应格式。
"""

import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)


class ResponseParser:
    """
    统一的响应解析器

    支持的返回格式：
    1. EDS 标准格式：{"code": int, "status": str, "message": str, "data": {...}}
    2. Tool 自定义错误格式：{"error": "..."}
    3. 其他服务格式：{"success": bool, "msg": "..."}
    4. 简单返回：字符串或其他基本类型
    """

    # 识别为"成功"的字段值配置
    SUCCESS_CODE_VALUES = [0, "0", 200, "200"]
    SUCCESS_STATUS_VALUES = ["success", "SUCCESS", "ok", "OK"]
    SUCCESS_BOOL_VALUES = [True, "true", "True"]

    # 错误信息提取字段的优先级（从高到低）
    ERROR_MESSAGE_PRIORITY = [
        "error",           # Tool 自定义错误（最高优先级）
        "message",         # EDS/通用服务消息
        "msg",             # 消息简写
        "error_message",   # 完整错误消息
        "detail",          # 详细信息
        "reason",          # 失败原因
    ]

    # 敏感信息关键词黑名单（不应展示给用户的错误）
    SENSITIVE_KEYWORDS = [
        "sql",
        "database",
        "connection",
        "password",
        "token",
        "secret",
        "internal error",
        "traceback",
        "exception",
        "stack trace",
    ]

    @classmethod
    def is_success(cls, response: Any) -> bool:
        """
        判断 tool 调用是否成功

        Args:
            response: tool 返回的响应数据

        Returns:
            bool: True 表示成功，False 表示失败

        Examples:
            >>> ResponseParser.is_success({"code": 0, "status": "success"})
            True
            >>> ResponseParser.is_success({"error": "Connection timeout"})
            False
            >>> ResponseParser.is_success("Washington, D.C.")
            True
        """
        # 非字典类型视为简单成功返回
        if not isinstance(response, dict):
            return True

        # 包含 "error" 字段明确表示失败
        if "error" in response:
            return False

        # 检查 code 字段
        if "code" in response:
            return response["code"] in cls.SUCCESS_CODE_VALUES

        # 检查 status 字段
        if "status" in response:
            return response["status"] in cls.SUCCESS_STATUS_VALUES

        # 检查 success 布尔字段
        if "success" in response:
            return response["success"] in cls.SUCCESS_BOOL_VALUES

        # 默认：无明确标识时视为成功
        return True

    @classmethod
    def extract_error_code(cls, response: Any) -> Optional[int]:
        """
        从响应中提取错误码

        Args:
            response: tool 返回的响应数据

        Returns:
            Optional[int]: 错误码（整数），如果不存在则返回 None

        Examples:
            >>> ResponseParser.extract_error_code({"code": 1014, "message": "..."})
            1014
            >>> ResponseParser.extract_error_code({"error": "..."})
            None
        """
        if not isinstance(response, dict):
            return None

        # 尝试常见的错误码字段
        for key in ["code", "error_code", "errorCode", "status_code", "statusCode"]:
            if key in response:
                try:
                    return int(response[key])
                except (ValueError, TypeError):
                    pass

        return None

    @classmethod
    def extract_error_message(cls, response: Any) -> Optional[str]:
        """
        从响应中提取错误信息

        按照优先级从响应中提取用户可读的错误消息。

        Args:
            response: tool 返回的响应数据

        Returns:
            Optional[str]: 提取到的错误信息，如果没有则返回 None

        Examples:
            >>> ResponseParser.extract_error_message({"error": "Connection failed"})
            'Connection failed'
            >>> ResponseParser.extract_error_message({"code": 1014, "message": "绑定失败"})
            '绑定失败'
        """
        if not isinstance(response, dict):
            return None

        # 按优先级尝试提取错误信息
        for key in cls.ERROR_MESSAGE_PRIORITY:
            if key in response:
                message = response[key]
                if message:  # 非空字符串或非空值
                    return str(message).strip()

        return None

    @classmethod
    def is_sensitive_error(cls, error_message: str) -> bool:
        """
        检查错误信息是否包含敏感信息

        Args:
            error_message: 错误消息文本

        Returns:
            bool: True 表示包含敏感信息，不应展示给用户
        """
        if not error_message:
            return False

        error_lower = error_message.lower()
        for keyword in cls.SENSITIVE_KEYWORDS:
            if keyword in error_lower:
                logger.warning(f"检测到敏感错误信息（已过滤）: {error_message[:100]}...")
                return True

        return False

    @classmethod
    def format_display_text(
        cls,
        response: Any,
        tool_description: str = "",
        default_success_msg: str = "工具调用成功",
        default_error_msg: str = "工具调用失败，请检查后重试"
    ) -> str:
        """
        格式化响应为用户友好的展示文本

        Args:
            response: tool 返回的响应数据
            tool_description: 工具的中文描述（如"查询分镜工程信息"）
            default_success_msg: 默认成功消息
            default_error_msg: 默认错误消息

        Returns:
            str: 格式化后的展示文本

        Examples:
            >>> ResponseParser.format_display_text(
            ...     {"code": 0},
            ...     tool_description="查询数据"
            ... )
            '查询数据成功'

            >>> ResponseParser.format_display_text(
            ...     {"code": 1014, "message": "绑定失败，原因：字段为空"},
            ...     tool_description="更新配置"
            ... )
            '更新配置失败：绑定失败，原因：字段为空'
        """
        # 判断成功或失败
        if cls.is_success(response):
            if tool_description:
                return f"{tool_description}成功"
            return default_success_msg

        # 提取错误信息
        error_message = cls.extract_error_message(response)

        # 敏感信息过滤
        if error_message and cls.is_sensitive_error(error_message):
            error_message = None

        # 构建展示文本
        if error_message:
            if tool_description:
                return f"{tool_description}失败：{error_message}"
            return f"调用失败：{error_message}"
        else:
            # 没有提取到错误消息时使用默认消息
            return default_error_msg

    @classmethod
    def extract_error_detail(
        cls,
        response: Any,
        tool_name: str
    ) -> Optional[Dict[str, Any]]:
        """
        提取详细的错误信息（用于调试和日志）

        Args:
            response: tool 返回的响应数据
            tool_name: 工具名称

        Returns:
            Optional[Dict[str, Any]]: 详细错误信息字典，如果成功则返回 None

        Examples:
            >>> ResponseParser.extract_error_detail(
            ...     {"code": 1014, "message": "字段为空"},
            ...     tool_name="query_mixproject_info"
            ... )
            {
                'tool_name': 'query_mixproject_info',
                'error_code': 1014,
                'error_message': '字段为空',
                'raw_response': {...}
            }
        """
        if cls.is_success(response):
            return None

        error_code = cls.extract_error_code(response)
        error_message = cls.extract_error_message(response)

        # 只有在有错误信息时才返回 error_detail
        if error_code is None and not error_message:
            return None

        detail = {
            "tool_name": tool_name,
            "error_code": error_code,
            "error_message": error_message,
        }

        # 添加原始响应（仅在非敏感时）
        if isinstance(response, dict) and not cls.is_sensitive_error(error_message or ""):
            detail["raw_response"] = response

        return detail

    @classmethod
    def parse_response(
        cls,
        response: Any,
        tool_name: str,
        tool_description: str = "",
        default_success_msg: str = "工具调用成功",
        default_error_msg: str = "工具调用失败，请检查后重试"
    ) -> Tuple[str, bool, Optional[Dict[str, Any]]]:
        """
        完整解析响应（一站式方法）

        Args:
            response: tool 返回的响应数据
            tool_name: 工具名称（如 "query_mixproject_info"）
            tool_description: 工具的中文描述（如 "查询分镜工程信息"）
            default_success_msg: 默认成功消息
            default_error_msg: 默认错误消息

        Returns:
            Tuple[str, bool, Optional[Dict]]: (展示文本, 是否有错误, 错误详情)

        Examples:
            >>> text, has_error, detail = ResponseParser.parse_response(
            ...     {"code": 1014, "message": "字段为空"},
            ...     tool_name="update_config",
            ...     tool_description="更新配置"
            ... )
            >>> text
            '更新配置失败：字段为空'
            >>> has_error
            True
            >>> detail
            {'tool_name': 'update_config', 'error_code': 1014, ...}
        """
        # 格式化展示文本
        display_text = cls.format_display_text(
            response=response,
            tool_description=tool_description,
            default_success_msg=default_success_msg,
            default_error_msg=default_error_msg
        )

        # 判断是否有错误
        has_error = not cls.is_success(response)

        # 提取错误详情
        error_detail = None
        if has_error:
            error_detail = cls.extract_error_detail(
                response=response,
                tool_name=tool_name
            )

        return display_text, has_error, error_detail
