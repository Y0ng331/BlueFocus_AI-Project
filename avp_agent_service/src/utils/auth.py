"""公共鉴权工具，从 Redis 获取用户 token。"""
import logging

from src.core.redis import redis_client
from src.core.redis_keys import RedisKey

logger = logging.getLogger("avp_agent_service")

# Blue API token TTL（秒），agent 长程任务需要较长有效期
BLUE_API_AUTH_TTL = 60 * 60 * 24  # 24 小时


def get_auth(user_uid: int) -> str:
    """从 Redis 获取用户鉴权 token。"""
    authorization = redis_client.get(RedisKey.authorization(user_uid))
    return authorization


def get_blue_api_auth(user_uid: int) -> str | None:
    """从 Redis 获取用户 token，每次调用自动续期 TTL。

    适用于 blue_api 调用（MCP 工具、异步轮询等长时间运行场景）。
    Returns:
        token 字符串；已过期/不存在时返回 None 并记录 warning。
    """
    key = RedisKey.authorization(user_uid)
    authorization = redis_client.get(key)
    if not authorization:
        logger.warning(f"[Auth] 用户 {user_uid} 的 token 已过期或不存在")
        return None
    redis_client.expire(key, BLUE_API_AUTH_TTL)
    return authorization
