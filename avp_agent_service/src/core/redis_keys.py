"""
Redis Key 生成器 — 统一管理所有业务 Redis key 的前缀与拼接。

用法:
    from src.core.redis_keys import RedisKey
    key = RedisKey.interrupt("session_123")
    # => "avp_agent_service:interrupt:session_123"
"""
from enum import Enum


# 全局服务前缀
_SERVICE = "avp_agent_service"


class RedisKeyEnum(str, Enum):
    """业务 key 枚举，value = 中间段（不含服务前缀和动态后缀）。"""

    # ── 会话运行 ──
    RUNNING_SESSION = "running_session"          # 标记活跃会话，TTL 5min
    INTERRUPT = "interrupt"                      # 中断信号，TTL 5min

    # ── 认证 ──
    AUTHORIZATION = "authorization"              # 用户 JWT 缓存，TTL 20min

    # ── 异步流式响应 ──
    ADK_STREAM_RESPONSE = "adk_stream_response"  # Redis Stream，SSE 事件缓冲

    # ── Claude 监控 ──
    MONITOR_CLAUDE_INSTANCE = "monitor:claude"          # 单个 worker 指标快照
    MONITOR_CLAUDE_INSTANCES = "monitor:claude:instances"  # 活跃实例集合（Set）
    MONITOR_CLAUDE_HOST_LOCK = "monitor:claude:host_lock"  # 同主机上报去重锁

    # ── Claude 并发追踪 ──
    CLAUDE_ACTIVE_SESSIONS = "claude:active_sessions"       # 全局活跃 Claude session 集合（Set）
    CLAUDE_SESSION_ALIVE = "claude:session_alive"            # 单 session 存活标记，TTL 兜底过期

    # ── 异步轮询 ──
    ASYNC_POLL_LOCK = "async_poll:lock"                   # 单任务执行锁
    ASYNC_POLL_SCHEDULER = "async_poll:scheduler_lock"    # 调度扫描锁（多 worker 去重）

    # ── HITL 工具审批 ──
    HITL_APPROVED = "hitl:approved"    # String，Reconnect 放行凭证（含 tool_use_id，一次性）


class RedisKey:
    """
    生成带统一前缀的 Redis key。

    示例:
        RedisKey.interrupt("sid_001")
        # => "avp_agent_service:interrupt:sid_001"

        RedisKey.authorization(12345)
        # => "avp_agent_service:authorization:12345"

        RedisKey.monitor_claude_instance("web01:9876")
        # => "avp_agent_service:monitor:claude:web01:9876"
    """

    @staticmethod
    def _build(segment: RedisKeyEnum, *parts: str | int) -> str:
        key = f"{_SERVICE}:{segment.value}"
        for p in parts:
            key += f":{p}"
        return key

    # ── 会话运行 ──

    @staticmethod
    def running_session(session_id: str) -> str:
        # 历史格式：下划线分隔
        return f"{_SERVICE}:running_session_{session_id}"

    @staticmethod
    def interrupt(session_id: str) -> str:
        # 历史格式：下划线分隔
        return f"{_SERVICE}:interrupt_{session_id}"

    # ── 认证 ──

    @staticmethod
    def authorization(user_uid: str | int) -> str:
        return RedisKey._build(RedisKeyEnum.AUTHORIZATION, user_uid)

    # ── 异步流式响应 ──

    @staticmethod
    def adk_stream_response(session_id: str) -> str:
        # 历史格式：下划线分隔
        return f"{_SERVICE}:adk_stream_response_{session_id}"

    # ── Claude 监控 ──

    @staticmethod
    def monitor_claude_instance(host_id: str) -> str:
        return RedisKey._build(RedisKeyEnum.MONITOR_CLAUDE_INSTANCE, host_id)

    @staticmethod
    def monitor_claude_instances() -> str:
        return RedisKey._build(RedisKeyEnum.MONITOR_CLAUDE_INSTANCES)

    @staticmethod
    def monitor_claude_host_lock(hostname: str) -> str:
        return RedisKey._build(RedisKeyEnum.MONITOR_CLAUDE_HOST_LOCK, hostname)

    # ── Claude 并发追踪 ──

    @staticmethod
    def claude_active_sessions() -> str:
        return RedisKey._build(RedisKeyEnum.CLAUDE_ACTIVE_SESSIONS)

    @staticmethod
    def claude_session_alive(session_id: str) -> str:
        return RedisKey._build(RedisKeyEnum.CLAUDE_SESSION_ALIVE, session_id)

    # ── 异步轮询 ──

    @staticmethod
    def async_poll_lock(poll_id: str) -> str:
        return RedisKey._build(RedisKeyEnum.ASYNC_POLL_LOCK, poll_id)

    @staticmethod
    def async_poll_scheduler() -> str:
        return RedisKey._build(RedisKeyEnum.ASYNC_POLL_SCHEDULER)

    # ── HITL 工具审批 ──

    @staticmethod
    def hitl_approved(session_id: str, tool_use_id: str) -> str:
        """Reconnect 放行凭证，TTL 10min，一次性消费。key = session_id + 原始 tool_use_id。"""
        return RedisKey._build(RedisKeyEnum.HITL_APPROVED, session_id, tool_use_id)
