"""
context_plugins — ADK Runner 级上下文管理配置

两层策略：
  Layer 1: EventsCompactionConfig — LLM 摘要压缩，每 N 轮 invocation 触发，持久化到 session events
  Layer 2: ContextFilterPlugin + custom_filter — 阈值兜底，token 超限时动态裁剪

参数从 conf/config.conf [llm_model] 读取。
"""
import logging

from google.adk.apps.app import EventsCompactionConfig
from google.adk.plugins.context_filter_plugin import ContextFilterPlugin
from conf import cnf

logger = logging.getLogger("avp_agent_service")

# ── 从 config.conf [llm_model] 读取 ──
_compaction_interval = int(cnf.llm_model.get("compaction_interval", 5))
_compaction_overlap = int(cnf.llm_model.get("compaction_overlap", 1))
_max_context_tokens = int(cnf.llm_model.get("max_context_tokens", 100000))
_context_threshold_ratio = float(cnf.llm_model.get("context_threshold_ratio", 0.7))

# ── Layer 1: LLM 摘要压缩 ──
# 每 N 轮 invocation 结束后触发，LLM 生成摘要替代旧事件
events_compaction_config = EventsCompactionConfig(
    compaction_interval=_compaction_interval,
    overlap_size=_compaction_overlap,
)

# ── Layer 2: 阈值兜底过滤 ──
_threshold = _max_context_tokens * _context_threshold_ratio


def _threshold_context_filter(contents):
    """动态阈值过滤：token 未超限则全量保留，超限则从前面裁剪保留最近的内容。"""
    if not contents:
        return contents

    def _estimate_size(content):
        if not content.parts:
            return 0
        return sum(len(p.text or "") for p in content.parts)

    total = sum(_estimate_size(c) for c in contents)
    if total <= _threshold:
        return contents  # 未超限，全量保留

    logger.info(
        "context_filter: estimated %d chars exceeds threshold %d, trimming",
        total, int(_threshold),
    )

    # 超限：保留第一条（系统上下文）+ 从后往前累加直到阈值
    first = contents[0]
    first_size = _estimate_size(first)
    budget = _threshold - first_size
    kept = []
    running = 0
    for c in reversed(contents[1:]):
        c_size = _estimate_size(c)
        if running + c_size > budget:
            break
        kept.append(c)
        running += c_size
    kept.reverse()
    return [first] + kept


context_filter_plugin = ContextFilterPlugin(
    custom_filter=_threshold_context_filter,
)
