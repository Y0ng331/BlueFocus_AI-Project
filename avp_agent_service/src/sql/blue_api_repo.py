import logging
import time
from typing import Dict, Any, Optional, List

from sqlalchemy import func

from src.sql.database import SessionLocal
from src.sql.models import CcAgentApiRegistry as BlueApiRegistry

logger = logging.getLogger("avp_agent_service")

# Module-level cache: {api_code: (api_dict, timestamp)}
_cache: Dict[str, tuple] = {}
_CACHE_TTL = 300  # 5 minutes


def _to_dict(row: BlueApiRegistry) -> Dict[str, Any]:
    return {
        "api_code": row.api_code,
        "api_name": row.api_name,
        "api_type": row.api_type,
        "http_method": row.http_method,
        "api_path": row.api_path,
        "operation": row.operation,
        "description": row.description,
        "request_schema": row.request_schema,
        "response_schema": row.response_schema,
        "depends_on": row.depends_on or [],
        "max_calls_per_session": row.max_calls_per_session,
        "max_calls_per_turn": getattr(row, "max_calls_per_turn", 0),
        "timeout": row.timeout or 10,
        "api_source": row.api_source or "internal",
        "base_url": row.base_url,
        "auth_config": row.auth_config,
        "response_data_path": row.response_data_path,
        "callback_enabled": bool(row.callback_enabled),
        "callback_config": row.callback_config,
        "poll_query_api": row.poll_query_api,
        "category": row.category,
        "need_user_approval": bool(getattr(row, "need_user_approval", False)),
    }


def get_api_by_code(api_code: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    cached = _cache.get(api_code)
    if cached and (now - cached[1]) < _CACHE_TTL:
        return cached[0]

    try:
        with SessionLocal() as db:
            row = db.query(BlueApiRegistry).filter(
                BlueApiRegistry.api_code == api_code,
                BlueApiRegistry.status == "active",
                BlueApiRegistry.delete_status == "NORMAL",
            ).first()
            if not row:
                return None
            api_dict = _to_dict(row)
            _cache[api_code] = (api_dict, now)
            return api_dict
    except Exception as e:
        logger.error(f"Failed to query blue_api_registry for code={api_code}: {e}")
        return None


def get_apis_by_codes(api_codes: List[str]) -> List[Dict[str, Any]]:
    """Batch fetch multiple api configs by codes, using cache."""
    results = []
    missing = []
    now = time.time()

    for code in api_codes:
        cached = _cache.get(code)
        if cached and (now - cached[1]) < _CACHE_TTL:
            results.append(cached[0])
        else:
            missing.append(code)

    if missing:
        try:
            with SessionLocal() as db:
                rows = db.query(BlueApiRegistry).filter(
                    BlueApiRegistry.api_code.in_(missing),
                    BlueApiRegistry.status == "active",
                    BlueApiRegistry.delete_status == "NORMAL",
                ).all()
                for row in rows:
                    api_dict = _to_dict(row)
                    _cache[row.api_code] = (api_dict, now)
                    results.append(api_dict)
        except Exception as e:
            logger.error(f"Failed to batch query blue_api_registry: {e}")

    return results


def clear_cache():
    _cache.clear()


def list_api_categories() -> List[Dict[str, Any]]:
    """返回 [{category, count}]，按 count 降序。未分类的归入 '未分类'。"""
    try:
        with SessionLocal() as db:
            rows = db.query(
                func.coalesce(BlueApiRegistry.category, '未分类').label('category'),
                func.count().label('cnt'),
            ).filter(
                BlueApiRegistry.status == "active",
                BlueApiRegistry.delete_status == "NORMAL",
            ).group_by(
                func.coalesce(BlueApiRegistry.category, '未分类'),
            ).order_by(func.count().desc()).all()
            return [{"category": r.category, "count": r.cnt} for r in rows]
    except Exception as e:
        logger.error(f"Failed to list api categories: {e}")
        return []


def get_apis_by_category(category: str) -> List[Dict[str, Any]]:
    """返回指定分类下所有 active API 的摘要信息（不含 schema，避免过大）。"""
    try:
        with SessionLocal() as db:
            # '未分类' 匹配 NULL
            if category == '未分类':
                flt = BlueApiRegistry.category.is_(None)
            else:
                flt = BlueApiRegistry.category == category
            rows = db.query(BlueApiRegistry).filter(
                flt,
                BlueApiRegistry.status == "active",
                BlueApiRegistry.delete_status == "NORMAL",
            ).order_by(BlueApiRegistry.api_code).all()
            return [{
                "api_code": r.api_code,
                "api_name": r.api_name,
                "api_type": r.api_type,
                "description": r.description,
                "depends_on": r.depends_on or [],
                "callback_enabled": bool(r.callback_enabled),
                "poll_query_api": r.poll_query_api,
                "category": r.category,
            } for r in rows]
    except Exception as e:
        logger.error(f"Failed to get apis by category={category}: {e}")
        return []
