"""
HITL Redis 监听器

订阅 avp_agent_service:hitl:callbacks 频道，接收决策事件，
通过 HITLManager 唤醒等待中的 run_hitl_check 协程。

复用 src.core.redis.redis_client（连接池）的 pubsub() 分配专用订阅连接，
无需单独创建 Redis 客户端。
自动重连：连接断开后指数退避重连，不影响业务流程。
"""
import json
import logging
import threading
import time

logger = logging.getLogger("avp_agent_service")

# Redis pub/sub 频道（含服务前缀）
HITL_CALLBACKS_CHANNEL = "avp_agent_service:hitl:callbacks"

_thread: threading.Thread | None = None
_running = False
_lock = threading.Lock()


def _listen_loop():
    """监听线程主循环（带自动重连）。"""
    from src.tools.hitl.hitl_manager import signal_decision
    from src.core.redis import redis_client

    retry_delay = 2
    max_retry_delay = 30

    while _running:
        pubsub = None
        try:
            pubsub = redis_client.pubsub()
            pubsub.subscribe(HITL_CALLBACKS_CHANNEL)
            logger.info(f"[HITLListener] 已订阅频道: {HITL_CALLBACKS_CHANNEL}")
            retry_delay = 2  # 连接成功，重置退避

            for message in pubsub.listen():
                if not _running:
                    break
                if message["type"] != "message":
                    continue
                try:
                    data = json.loads(message["data"])
                    tool_use_id = data.get("tool_use_id", "")
                    if not tool_use_id:
                        continue
                    hit = signal_decision(tool_use_id, data)
                    logger.info(
                        f"[HITLListener] 收到决策: tool_use_id={tool_use_id} "
                        f"approved={data.get('approved')} hit_local={hit}"
                    )
                except Exception as e:
                    logger.error(f"[HITLListener] 处理消息失败: {e}")

        except Exception as e:
            if not _running:
                break
            logger.warning(f"[HITLListener] 连接异常，{retry_delay}s 后重连: {e}")
            time.sleep(retry_delay)
            retry_delay = min(retry_delay * 2, max_retry_delay)
        finally:
            if pubsub:
                try:
                    pubsub.close()
                except Exception:
                    pass

    logger.info("[HITLListener] 监听线程已退出")


def start():
    """启动 HITL 监听线程（应用 startup 时调用）。"""
    global _thread, _running
    with _lock:
        if _running:
            return
        _running = True
        _thread = threading.Thread(target=_listen_loop, name="hitl-listener", daemon=True)
        _thread.start()
        logger.info("[HITLListener] 监听线程已启动")


def stop():
    """停止 HITL 监听线程（应用 shutdown 时调用）。"""
    global _running
    with _lock:
        _running = False
    logger.info("[HITLListener] 监听线程已标记停止")
