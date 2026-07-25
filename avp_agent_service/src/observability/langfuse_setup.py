"""
Langfuse 可观测性初始化。

集成方式（官方文档推荐）：
  https://langfuse.com/integrations/frameworks/google-adk
  https://langfuse.com/integrations/frameworks/claude-agent-sdk

1. Google ADK (Gemini) — 使用 openinference-instrumentation-google-adk
   GoogleADKInstrumentor().instrument() 自动追踪所有 ADK LLM 调用、Tool 调用、Agent transfer。

2. Claude sub-agent (claude-agent-sdk) — 通过 OTEL span 属性注入 user_id / session_id
   在 claude_agent.py 中用 propagate_langfuse_attributes() 注入上下文。

所需配置（conf/config.conf [langfuse] 或环境变量）：
  LANGFUSE_PUBLIC_KEY   Langfuse 项目公钥
  LANGFUSE_SECRET_KEY   Langfuse 项目私钥
  LANGFUSE_HOST         Langfuse 地址（默认 https://cloud.langfuse.com）
  LANGFUSE_ENABLED      false 时全部禁用（默认 true）
"""

import base64
import logging
import os
from types import SimpleNamespace

logger = logging.getLogger("avp_agent_service")


# ─── Noop 安全模式 ─────────────────────────────────────────────────────────────

class _SafeNoop:
    """无限链式安全空对象：支持任意 .a().b().c() 及 with / async with 语句。"""

    def __call__(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        pass

    def __aenter__(self):
        import asyncio
        f = asyncio.get_event_loop().create_future()
        f.set_result(self)
        return f

    def __aexit__(self, *exc_info):
        import asyncio
        f = asyncio.get_event_loop().create_future()
        f.set_result(None)
        return f


def _make_noop_langfuse():
    return SimpleNamespace(
        trace=lambda **kwargs: _SafeNoop(),
        flush=lambda: None,
        auth_check=lambda: False,
    )


# ─── 初始化主逻辑 ────────────────────────────────────────────────────────────

def _initialize():
    # ── 0. 读取配置 ────────────────────────────────────────────────────────────
    try:
        from conf import cnf
        lf_conf = getattr(cnf, "langfuse", {})
    except Exception:
        lf_conf = {}

    def _get(conf_key, env_key, default=""):
        return os.environ.get(env_key) or lf_conf.get(conf_key, default)

    enabled = _get("langfuse_enable", "LANGFUSE_ENABLED", "true")
    if str(enabled).lower() in ("false", "0", "no"):
        logger.info("[Langfuse] LANGFUSE_ENABLED=false，跳过初始化")
        return _make_noop_langfuse()

    public_key = _get("langfuse_public_key", "LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = _get("langfuse_secret_key", "LANGFUSE_SECRET_KEY", "").strip()
    host = _get("langfuse_base_url", "LANGFUSE_HOST",
                _get("langfuse_host", "LANGFUSE_HOST", "https://cloud.langfuse.com")).strip()

    if not public_key or not secret_key:
        logger.warning("[Langfuse] PUBLIC_KEY / SECRET_KEY 未配置，降级为 noop")
        return _make_noop_langfuse()

    # ── 1. 配置 OTEL 环境变量（供 GoogleADKInstrumentor 和 Langfuse SDK 使用）──
    otlp_endpoint = f"{host.rstrip('/')}/api/public/otel"
    credentials = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()

    os.environ.setdefault("OTEL_EXPORTER_OTLP_ENDPOINT", otlp_endpoint)
    os.environ.setdefault(
        "OTEL_EXPORTER_OTLP_HEADERS",
        f"Authorization=Basic {credentials}",
    )
    os.environ.setdefault("OTEL_SERVICE_NAME", "avp_agent_service")

    # Langfuse SDK v3/v4 从这些环境变量读取配置
    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", public_key)
    os.environ.setdefault("LANGFUSE_SECRET_KEY", secret_key)
    os.environ.setdefault("LANGFUSE_HOST", host)

    # LangSmith OTEL 模式：让 configure_claude_agent_sdk() 通过 OTEL 上报到 Langfuse
    # 而不是发到 LangSmith 后端。参考：langfuse.com/integrations/frameworks/claude-agent-sdk
    os.environ.setdefault("LANGSMITH_OTEL_ENABLED", "true")
    os.environ.setdefault("LANGSMITH_OTEL_ONLY", "true")
    os.environ.setdefault("LANGSMITH_TRACING", "true")

    # ── 2. 初始化 Langfuse SDK v4 client（会自动添加 LangfuseSpanProcessor）────
    # 必须在 Instrumentor 之前初始化，确保 TracerProvider 上只有一个 exporter，
    # 避免手动添加 BatchSpanProcessor 导致每个 span 被重复上报。
    try:
        from langfuse import get_client

        lf = get_client()
        if not lf.auth_check():
            logger.warning("[Langfuse] auth_check 失败，请检查 KEY 和 HOST 配置")
            return _make_noop_langfuse()

        logger.info("[Langfuse] SDK v4 client 初始化成功，auth_check 通过")
    except ImportError:
        logger.warning("[Langfuse] langfuse 包未安装（pip install 'langfuse>=3.0.0'）")
        return _make_noop_langfuse()
    except Exception as e:
        logger.error(f"[Langfuse] SDK 初始化失败: {e}", exc_info=True)
        return _make_noop_langfuse()

    # ── 3. Google ADK 插桩（官方推荐：openinference-instrumentation-google-adk）─
    try:
        from openinference.instrumentation.google_adk import GoogleADKInstrumentor

        GoogleADKInstrumentor().instrument()
        logger.info("[Langfuse] GoogleADKInstrumentor 已启用，ADK 调用链路自动追踪")
    except ImportError:
        logger.warning(
            "[Langfuse] openinference-instrumentation-google-adk 未安装 "
            "（pip install openinference-instrumentation-google-adk），ADK 追踪跳过"
        )
    except Exception as e:
        logger.warning(f"[Langfuse] GoogleADKInstrumentor 初始化失败（已忽略）: {e}")

    # ── 4. Claude Agent SDK 插桩（官方推荐：langsmith[claude-agent-sdk,otel]）────
    # LANGSMITH_OTEL_ENABLED=true + LANGSMITH_OTEL_ONLY=true 使其通过 OTEL 发到 Langfuse
    # 参考：https://langfuse.com/integrations/frameworks/claude-agent-sdk
    try:
        from langsmith.integrations.claude_agent_sdk import configure_claude_agent_sdk

        configure_claude_agent_sdk()
        logger.info("[Langfuse] Claude Agent SDK OTEL 插桩已启用，LLM / 工具调用自动追踪")
    except ImportError:
        logger.warning(
            "[Langfuse] langsmith 未安装（pip install 'langsmith[claude-agent-sdk,otel]'），"
            "Claude Agent SDK 追踪跳过"
        )
    except Exception as e:
        logger.warning(f"[Langfuse] configure_claude_agent_sdk 失败（已忽略）: {e}")

    return lf


# 全局 client：真实或 noop，永不为 None
_langfuse_client = _initialize()


# ─── 对外接口 ────────────────────────────────────────────────────────────────

def get_langfuse():
    """获取 Langfuse client。永不返回 None，所有方法调用安全。"""
    return _langfuse_client


def setup_langfuse():
    """兼容旧调用入口。初始化在模块加载时已由 _initialize() 完成。"""
    logger.info("[Langfuse] 已在模块加载时完成初始化")
    return _langfuse_client


def flush_langfuse():
    """安全 flush：推送待发事件到 Langfuse。"""
    try:
        _langfuse_client.flush()
    except Exception as e:
        logger.warning(f"[Langfuse] flush 失败（已忽略）: {e}")


def propagate_langfuse_attributes(**kwargs):
    """
    上下文管理器：将 user_id / session_id / metadata 等属性注入当前 OTEL span。

    用法（在 ClaudeSubAgent._run_async_impl 中）：
        with propagate_langfuse_attributes(user_id=..., session_id=...):
            async with ClaudeSDKClient(...) as client:
                ...
    """
    try:
        from langfuse import propagate_attributes
        return propagate_attributes(**kwargs)
    except (ImportError, Exception):
        return _SafeNoop()
