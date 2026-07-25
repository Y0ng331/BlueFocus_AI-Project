"""
Redis 分布式锁 — 基于 SET NX + Lua CAS 释放。

用法:
    from src.utils.redis_lock import try_acquire, release, wait_and_acquire

    # 非阻塞尝试获取
    if try_acquire("my_key", "owner_id", ttl=60):
        try:
            do_work()
        finally:
            release("my_key", "owner_id")

    # 阻塞等待获取（异步）
    if await wait_and_acquire("my_key", "owner_id", ttl=300, timeout=120):
        try:
            await do_async_work()
        finally:
            release("my_key", "owner_id")
"""
import asyncio
import logging

logger = logging.getLogger("avp_agent_service")

# Lua 脚本：原子 CAS 释放（仅当值匹配时删除 key）
_RELEASE_SCRIPT = "if redis.call('get', KEYS[1]) == ARGV[1] then redis.call('del', KEYS[1]) end"


def _get_redis():
    from src.core.redis import redis_client
    return redis_client


def try_acquire(key: str, owner: str, ttl: int) -> bool:
    """非阻塞尝试获取锁。

    Args:
        key: Redis key
        owner: 锁持有者标识（释放时需匹配）
        ttl: 锁过期时间（秒），兜底防死锁

    Returns:
        True 表示获取成功，False 表示 key 已被占用。
    """
    return bool(_get_redis().set(key, owner, nx=True, ex=ttl))


def release(key: str, owner: str) -> None:
    """原子释放锁（仅当 key 的值 == owner 时才删除）。

    即使释放失败（异常/值不匹配），TTL 也会兜底自动过期。
    """
    try:
        _get_redis().eval(_RELEASE_SCRIPT, 1, key, owner)
    except Exception as e:
        logger.warning(f"[RedisLock] 释放锁异常（TTL 兜底）: key={key}, {e}")


async def wait_and_acquire(
    key: str,
    owner: str,
    ttl: int,
    timeout: int = 120,
    interval: float = 2,
    log_prefix: str = "",
) -> bool:
    """阻塞等待获取锁（异步）。

    Args:
        key: Redis key
        owner: 锁持有者标识
        ttl: 锁过期时间（秒）
        timeout: 最长等待时间（秒），超时返回 False
        interval: 轮询间隔（秒）
        log_prefix: 日志前缀

    Returns:
        True 表示获取成功，False 表示超时未获取。
    """
    redis = _get_redis()
    waited = 0.0

    while waited < timeout:
        acquired = redis.set(key, owner, nx=True, ex=ttl)
        if acquired:
            if waited > 0:
                logger.info(f"{log_prefix}获取锁成功: {key} (等待={waited:.0f}s)")
            return True

        if waited > 0 and int(waited) % 10 == 0:
            logger.info(f"{log_prefix}等待锁释放: {key} (已等待={waited:.0f}s)")
        await asyncio.sleep(interval)
        waited += interval

    logger.warning(f"{log_prefix}等待锁超时: {key} (timeout={timeout}s)")
    return False
