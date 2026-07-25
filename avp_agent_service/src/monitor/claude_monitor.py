"""
ClaudeMonitor — Claude SDK 调用实时监控。

架构：内存计数器（进程级）→ 定时上报 Redis → API 聚合读取。
支持 gunicorn 多 worker：每个 worker 以 hostname:pid 独立上报，API 层按 hostname 聚合。
"""
import json
import logging
import os
import socket
import threading
import time
from collections import deque
from datetime import datetime, timezone

logger = logging.getLogger("avp_agent_service")

from src.core.redis_keys import RedisKey

REPORT_INTERVAL = 30   # 上报间隔（秒）
KEY_TTL = 90            # Redis key 过期时间（秒），3 个周期未续期 = 下线
HOST_LOCK_TTL = 5       # 同主机上报去重窗口（秒）
SESSION_ALIVE_TTL = 600  # 单 session alive key 过期时间（秒），兜底防残留


def _get_redis():
    try:
        from src.core.redis import redis_client
        return redis_client
    except Exception:
        return None


def _make_host_id() -> str:
    hostname = socket.gethostname()
    pid = os.getpid()
    return f"{hostname}:{pid}"


class ClaudeMonitor:
    """进程级 Claude SDK 调用指标采集器（线程安全）。"""

    def __init__(self):
        self.host_id: str = _make_host_id()
        self._lock = threading.Lock()

        # 累计指标
        self.total_calls: int = 0
        self.total_input_tokens: int = 0
        self.total_output_tokens: int = 0
        self.total_cost_usd: float = 0.0
        self.total_duration_ms: int = 0
        self.total_duration_api_ms: int = 0
        self.error_count: int = 0
        self.interrupt_count: int = 0
        self.stop_reason_counts: dict[str, int] = {}

        # 实时状态
        self.active_sessions: int = 0
        self.last_call_time: float | None = None
        self.recent_errors: deque = deque(maxlen=20)

        # 生命周期
        self.start_time: float = time.time()
        self._report_timer: threading.Timer | None = None
        self._stopped = False

    # ── 采集接口 ──

    def on_call_start(self, session_id: str) -> None:
        with self._lock:
            self.active_sessions += 1

    def on_call_end(self, result_message, session_id: str = "",
                    is_interrupted: bool = False) -> None:
        with self._lock:
            self.active_sessions = max(0, self.active_sessions - 1)
            self.total_calls += 1
            self.last_call_time = time.time()

            # 从 ResultMessage 提取字段
            usage = getattr(result_message, "usage", None) or {}
            input_tokens = usage.get("input_tokens", 0) or 0
            output_tokens = usage.get("output_tokens", 0) or 0
            self.total_input_tokens += input_tokens
            self.total_output_tokens += output_tokens

            cost = getattr(result_message, "total_cost_usd", None)
            if cost is not None:
                self.total_cost_usd += cost

            duration = getattr(result_message, "duration_ms", 0) or 0
            self.total_duration_ms += duration

            duration_api = getattr(result_message, "duration_api_ms", 0) or 0
            self.total_duration_api_ms += duration_api

            stop_reason = getattr(result_message, "stop_reason", None) or "unknown"
            self.stop_reason_counts[stop_reason] = self.stop_reason_counts.get(stop_reason, 0) + 1

            if getattr(result_message, "is_error", False):
                self.error_count += 1
                errors = getattr(result_message, "errors", None) or []
                for err in errors[:5]:
                    self.recent_errors.append({
                        "session_id": session_id,
                        "time": datetime.now(timezone.utc).isoformat(),
                        "error_type": "sdk_error",
                        "message": str(err)[:500],
                    })

            if is_interrupted:
                self.interrupt_count += 1

    def on_call_error(self, session_id: str, error: Exception) -> None:
        """记录异常导致的调用失败（非 ResultMessage 路径）。"""
        with self._lock:
            self.active_sessions = max(0, self.active_sessions - 1)
            self.total_calls += 1
            self.error_count += 1
            self.last_call_time = time.time()
            self.recent_errors.append({
                "session_id": session_id,
                "time": datetime.now(timezone.utc).isoformat(),
                "error_type": type(error).__name__,
                "message": str(error)[:500],
            })

    # ── 并发追踪（Redis SET，跨进程实时计数） ──

    def register_session(self, session_id: str) -> int:
        """注册活跃 session，返回当前全局活跃数。同时清理过期残留。"""
        redis = _get_redis()
        if not redis:
            return 0
        set_key = RedisKey.claude_active_sessions()
        alive_key = RedisKey.claude_session_alive(session_id)
        # 清理过期残留
        members = redis.smembers(set_key)
        pipe = redis.pipeline()
        for m in members:
            sid = m if isinstance(m, str) else m.decode()
            if not redis.exists(RedisKey.claude_session_alive(sid)):
                pipe.srem(set_key, sid)
        # 注册
        pipe.sadd(set_key, session_id)
        pipe.set(alive_key, "1", ex=SESSION_ALIVE_TTL)
        pipe.scard(set_key)
        results = pipe.execute()
        return results[-1]

    def unregister_session(self, session_id: str) -> None:
        """注销活跃 session。"""
        redis = _get_redis()
        if not redis:
            return
        pipe = redis.pipeline()
        pipe.srem(RedisKey.claude_active_sessions(), session_id)
        pipe.delete(RedisKey.claude_session_alive(session_id))
        pipe.execute()

    def refresh_session_alive(self, session_id: str) -> None:
        """续期 session alive key，防止长时间运行被误判过期。"""
        redis = _get_redis()
        if not redis:
            return
        redis.set(RedisKey.claude_session_alive(session_id), "1", ex=SESSION_ALIVE_TTL)

    def get_active_session_count(self) -> int:
        """获取全局活跃 session 数（跨进程）。"""
        redis = _get_redis()
        if not redis:
            return 0
        return redis.scard(RedisKey.claude_active_sessions()) or 0

    # ── 快照 ──

    def snapshot(self) -> dict:
        with self._lock:
            avg_duration = (
                self.total_duration_ms / self.total_calls
                if self.total_calls > 0 else 0
            )
            avg_duration_api = (
                self.total_duration_api_ms / self.total_calls
                if self.total_calls > 0 else 0
            )
            error_rate = (
                self.error_count / self.total_calls
                if self.total_calls > 0 else 0.0
            )
            return {
                "host_id": self.host_id,
                "total_calls": self.total_calls,
                "total_input_tokens": self.total_input_tokens,
                "total_output_tokens": self.total_output_tokens,
                "total_cost_usd": round(self.total_cost_usd, 6),
                "avg_duration_ms": round(avg_duration, 1),
                "avg_duration_api_ms": round(avg_duration_api, 1),
                "error_count": self.error_count,
                "error_rate": round(error_rate, 4),
                "interrupt_count": self.interrupt_count,
                "active_sessions": self.active_sessions,
                "uptime_seconds": int(time.time() - self.start_time),
                "last_call_time": (
                    datetime.fromtimestamp(self.last_call_time, tz=timezone.utc).isoformat()
                    if self.last_call_time else None
                ),
                "stop_reason_counts": dict(self.stop_reason_counts),
                "recent_errors": list(self.recent_errors),
                "reported_at": datetime.now(timezone.utc).isoformat(),
            }

    # ── Redis 上报 ──

    def _report_to_redis(self) -> None:
        if self._stopped:
            return
        try:
            redis = _get_redis()
            if redis is None:
                return
            # 同主机去重：5s 内已有 worker 上报过则跳过
            hostname = self.host_id.rsplit(":", 1)[0] if ":" in self.host_id else self.host_id
            lock_key = RedisKey.monitor_claude_host_lock(hostname)
            if not redis.set(lock_key, self.host_id, ex=HOST_LOCK_TTL, nx=True):
                logger.debug(f"[ClaudeMonitor] 同主机 {hostname} 5s 内已上报，跳过")
                return
            data = self.snapshot()
            key = RedisKey.monitor_claude_instance(self.host_id)
            redis.set(key, json.dumps(data, ensure_ascii=False), ex=KEY_TTL)
            redis.sadd(RedisKey.monitor_claude_instances(), self.host_id)
            logger.debug(f"[ClaudeMonitor] 上报 Redis: {self.host_id}")
        except Exception as e:
            logger.warning(f"[ClaudeMonitor] Redis 上报失败: {e}")
        finally:
            if not self._stopped:
                self._schedule_next_report()

    def _schedule_next_report(self) -> None:
        self._report_timer = threading.Timer(REPORT_INTERVAL, self._report_to_redis)
        self._report_timer.daemon = True
        self._report_timer.start()

    def start_reporting(self) -> None:
        """启动定时上报（由 app startup hook 调用）。"""
        self._stopped = False
        # gunicorn fork 后 PID 变化，重新生成 host_id
        self.host_id = _make_host_id()
        logger.info(f"[ClaudeMonitor] 启动定时上报 host_id={self.host_id} interval={REPORT_INTERVAL}s")
        self._report_to_redis()

    def stop_reporting(self) -> None:
        """停止上报并清理 Redis key（由 app shutdown hook 调用）。"""
        self._stopped = True
        if self._report_timer:
            self._report_timer.cancel()
            self._report_timer = None
        try:
            redis = _get_redis()
            if redis:
                key = RedisKey.monitor_claude_instance(self.host_id)
                redis.delete(key)
                redis.srem(RedisKey.monitor_claude_instances(), self.host_id)
                logger.info(f"[ClaudeMonitor] 清理 Redis key: {self.host_id}")
        except Exception as e:
            logger.warning(f"[ClaudeMonitor] Redis 清理失败: {e}")

    # ── 查询（从 Redis 读取所有实例） ──

    @staticmethod
    def get_all_instances() -> list[dict]:
        """从 Redis 读取所有活跃实例的快照数据。"""
        redis = _get_redis()
        if redis is None:
            return []

        members = redis.smembers(RedisKey.monitor_claude_instances())
        if not members:
            return []

        instances = []
        expired_members = []
        for member in members:
            host_id = member.decode() if isinstance(member, bytes) else str(member)
            key = RedisKey.monitor_claude_instance(host_id)
            raw = redis.get(key)
            if raw is None:
                # key 已过期，实例已下线
                expired_members.append(member)
                continue
            try:
                data = json.loads(raw)
                instances.append(data)
            except (json.JSONDecodeError, TypeError):
                expired_members.append(member)

        # 清理已过期的成员
        if expired_members:
            try:
                redis.srem(RedisKey.monitor_claude_instances(), *expired_members)
            except Exception:
                pass

        return instances

    @staticmethod
    def aggregate_instances(instances: list[dict]) -> dict:
        """汇总所有实例指标，并按 hostname 聚合。"""
        if not instances:
            return {"total_instances": 0, "total_hosts": 0, "by_host": {}, "aggregate": {}}

        by_host: dict[str, dict] = {}
        agg = {
            "total_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_cost_usd": 0.0,
            "total_error_count": 0,
            "total_interrupt_count": 0,
            "total_active_sessions": 0,
        }

        for inst in instances:
            host_id = inst.get("host_id", "unknown")
            hostname = host_id.rsplit(":", 1)[0] if ":" in host_id else host_id

            agg["total_calls"] += inst.get("total_calls", 0)
            agg["total_input_tokens"] += inst.get("total_input_tokens", 0)
            agg["total_output_tokens"] += inst.get("total_output_tokens", 0)
            agg["total_cost_usd"] += inst.get("total_cost_usd", 0.0)
            agg["total_error_count"] += inst.get("error_count", 0)
            agg["total_interrupt_count"] += inst.get("interrupt_count", 0)
            agg["total_active_sessions"] += inst.get("active_sessions", 0)

            if hostname not in by_host:
                by_host[hostname] = {
                    "workers": 0,
                    "total_calls": 0,
                    "total_cost_usd": 0.0,
                    "total_input_tokens": 0,
                    "total_output_tokens": 0,
                    "active_sessions": 0,
                    "error_count": 0,
                }
            h = by_host[hostname]
            h["workers"] += 1
            h["total_calls"] += inst.get("total_calls", 0)
            h["total_cost_usd"] += inst.get("total_cost_usd", 0.0)
            h["total_input_tokens"] += inst.get("total_input_tokens", 0)
            h["total_output_tokens"] += inst.get("total_output_tokens", 0)
            h["active_sessions"] += inst.get("active_sessions", 0)
            h["error_count"] += inst.get("error_count", 0)

        # round cost
        agg["total_cost_usd"] = round(agg["total_cost_usd"], 6)
        for h in by_host.values():
            h["total_cost_usd"] = round(h["total_cost_usd"], 6)

        return {
            "total_instances": len(instances),
            "total_hosts": len(by_host),
            "by_host": by_host,
            "aggregate": agg,
        }


# 进程级单例
claude_monitor = ClaudeMonitor()
