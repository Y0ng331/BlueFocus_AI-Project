"""
HITL Event Manager — asyncio.Event 注册表

跨线程信号桥接：Redis 监听线程（同步）→ asyncio.Event（异步等待方）

设计：
  - register_event(tool_use_id)  : 由 can_use_tool 协程调用，注册 asyncio.Event
  - signal_decision(tool_use_id) : 由 Redis 监听线程调用，线程安全地 set Event
  - consume_decision(tool_use_id): 由 can_use_tool 协程调用，取出决策数据并清理

进程内隔离：同一 worker 进程的 publish/subscribe 不经 Redis 往返，直接 set Event。
跨 worker：Redis pub/sub 广播到所有 worker，只有持有对应 Event 的 worker 响应。
"""
import asyncio
import threading
from typing import Dict, Optional, Tuple, Any

_lock = threading.Lock()

# tool_use_id -> (asyncio.Event, event_loop)
_events: Dict[str, Tuple[asyncio.Event, asyncio.AbstractEventLoop]] = {}
# tool_use_id -> decision dict
_decisions: Dict[str, Any] = {}


def register_event(tool_use_id: str) -> asyncio.Event:
    """注册 asyncio.Event，在 await 前调用。"""
    loop = asyncio.get_running_loop()
    event = asyncio.Event()
    with _lock:
        _events[tool_use_id] = (event, loop)
    return event


def signal_decision(tool_use_id: str, decision: dict) -> bool:
    """
    由 Redis 监听线程调用（线程安全）。

    存入决策数据，并通过 loop.call_soon_threadsafe 唤醒等待的协程。
    Returns True if a waiting coroutine was found.
    """
    with _lock:
        entry = _events.get(tool_use_id)
        if not entry:
            return False
        event, loop = entry
        _decisions[tool_use_id] = decision

    # asyncio.Event.set() 不是线程安全的，必须通过 call_soon_threadsafe
    loop.call_soon_threadsafe(event.set)
    return True


def consume_decision(tool_use_id: str) -> Optional[dict]:
    """取出决策数据，清理 Event 注册。should be called after event is set or timeout."""
    with _lock:
        _events.pop(tool_use_id, None)
        return _decisions.pop(tool_use_id, None)
