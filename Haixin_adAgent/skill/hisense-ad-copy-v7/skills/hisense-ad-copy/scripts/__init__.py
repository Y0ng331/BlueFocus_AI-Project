"""
hisense-ad-copy scripts
=======================
核心脚本包，提供：
- parse_requirements: 解析需求 Excel，自动检测语言
- match_reference: 按语言市场匹配参考文案
- validate_output: 字符校验 + 格式检查
"""

from .parse_requirements import parse_requirements, detect_language
from .match_reference import (
    build_reference_context,
    get_reference_by_platform,
    parse_reference_excel,
)
from .validate_output import (
    validate_copies,
    validate_batch,
    build_review_report,
    DEFAULT_CHAR_LIMITS,
)

__all__ = [
    "parse_requirements",
    "detect_language",
    "build_reference_context",
    "get_reference_by_platform",
    "parse_reference_excel",
    "validate_copies",
    "validate_batch",
    "build_review_report",
    "DEFAULT_CHAR_LIMITS",
]
