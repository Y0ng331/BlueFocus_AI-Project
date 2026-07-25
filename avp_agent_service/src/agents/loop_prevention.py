"""
Agent 循环检测与防护模块

功能：
1. 追踪Agent转发历史
2. 检测循环模式（乒乓循环、重复访问、超限）
3. 生成兜底响应，终止循环

使用方式：
- 在 before_model_callback 中调用 detect_loop() 检测循环
- 在 after_model_callback 中调用 record_transfer() 记录转发
- 在新请求开始时调用 clear_history() 清除历史
"""

import logging
from typing import Dict, List, Optional, Any
from datetime import datetime

from google.adk.models.llm_response import LlmResponse
from google.genai import types

# 导入 Redis 用于设置中断标志
from src.core.redis import redis_client

logger = logging.getLogger("avp_agent_service")


class AgentTransferTracker:
    """Agent转发历史追踪器"""
    
    # Session state中的key
    STATE_KEY = '_agent_transfer_history'
    VISIT_COUNT_KEY = '_agent_visit_count'
    NO_OUTPUT_COUNT_KEY = '_agent_no_output_count'  # 新增：记录无输出返回次数
    
    # 阈值配置（针对单次用户请求内的循环检测）
    # 重要更新（2026-04-17 16:00）：
    # - 放宽阈值！现在 Prompt 中有详细的防循环规则，LLM 已能较好遵循
    # - 之前的严格阈值导致误触发，影响正常的多轮意图澄清和确认流程
    # - 循环检测只作为最后的兜底保护，而非主要的流程控制手段
    MAX_SAME_AGENT_VISITS = 5       # 同一Agent最大访问次数（放宽：允许多轮确认和澄清）
    MAX_TOTAL_TRANSFERS = 20        # 单次请求最大转发次数（放宽：复杂任务可能需要更多步骤）
    MAX_TOOL_CALLS_PER_AGENT = 15   # 单个Agent最大工具调用次数（放宽）
    MAX_NO_OUTPUT_RETURNS = 3       # 最大无输出返回次数（放宽：从2次改为3次，避免误触发）
    
    @classmethod
    def record_transfer(cls, state: Dict, from_agent: str, to_agent: str, reason: str = "") -> None:
        """
        记录一次Agent转发
        
        Args:
            state: session.state
            from_agent: 源Agent名称
            to_agent: 目标Agent名称
            reason: 转发原因（可选）
        """
        if cls.STATE_KEY not in state:
            state[cls.STATE_KEY] = []
        
        record = {
            'from': from_agent,
            'to': to_agent,
            'reason': reason,
            'timestamp': datetime.now().isoformat()
        }
        state[cls.STATE_KEY].append(record)
        
        # 更新访问计数
        if cls.VISIT_COUNT_KEY not in state:
            state[cls.VISIT_COUNT_KEY] = {}
        
        if to_agent not in state[cls.VISIT_COUNT_KEY]:
            state[cls.VISIT_COUNT_KEY][to_agent] = 0
        state[cls.VISIT_COUNT_KEY][to_agent] += 1
        
        logger.info(f"[LoopPrevention] 记录转发: {from_agent} → {to_agent} "
                   f"(总转发次数: {len(state[cls.STATE_KEY])}, "
                   f"{to_agent}访问次数: {state[cls.VISIT_COUNT_KEY][to_agent]})")
    
    @classmethod
    def record_agent_run(cls, state: Dict, agent_name: str) -> None:
        """
        记录Agent运行（用于检测重复运行）
        
        Args:
            state: session.state
            agent_name: 当前Agent名称
        """
        if cls.VISIT_COUNT_KEY not in state:
            state[cls.VISIT_COUNT_KEY] = {}
        
        if agent_name not in state[cls.VISIT_COUNT_KEY]:
            state[cls.VISIT_COUNT_KEY][agent_name] = 0
        state[cls.VISIT_COUNT_KEY][agent_name] += 1
        
        logger.debug(f"[LoopPrevention] Agent运行: {agent_name} "
                    f"(访问次数: {state[cls.VISIT_COUNT_KEY][agent_name]})")
    
    @classmethod
    def detect_loop(cls, state: Dict, current_agent: str) -> Optional[Dict[str, Any]]:
        """
        检测是否存在循环
        
        Args:
            state: session.state
            current_agent: 当前Agent名称
            
        Returns:
            None: 无循环
            Dict: 循环信息 {'type': 'loop_type', 'details': {...}, 'message': '...'}
        """
        history = state.get(cls.STATE_KEY, [])
        visit_count = state.get(cls.VISIT_COUNT_KEY, {})
        
        # 检测1: 同一Agent访问次数过多
        agent_visits = visit_count.get(current_agent, 0)
        if agent_visits >= cls.MAX_SAME_AGENT_VISITS:
            return {
                'type': 'same_agent_loop',
                'agent': current_agent,
                'count': agent_visits,
                'details': f"Agent '{current_agent}' 已被访问 {agent_visits} 次",
                'message': cls._generate_same_agent_message(current_agent, agent_visits)
            }
        
        # 检测2: 总转发次数过多
        if len(history) >= cls.MAX_TOTAL_TRANSFERS:
            return {
                'type': 'max_transfers_exceeded',
                'count': len(history),
                'details': f"转发次数已达 {len(history)} 次上限",
                'message': cls._generate_max_transfers_message(len(history))
            }
        
        # 检测3: A→B→A→B 真正的乒乓模式（需要4次才判定）
        # 改进说明（2026-04-14）：
        # - 之前只看最后2条，容易误报（正常的 父→子→父 会被误判）
        # - 现在需要看到 A→B→A→B 这样的4次模式才判定为乒乓
        # - 这样可以区分"正常返回"和"真正的乒乓循环"
        if len(history) >= 4:
            last_four = history[-4:]
            # 提取转发模式 [(from, to), ...]
            pattern = [(h['from'], h['to']) for h in last_four]
            # 检查是否是 A→B, B→A, A→B, B→A 模式
            # 即 pattern[0] == pattern[2] 且 pattern[1] == pattern[3]
            if (pattern[0] == pattern[2] and pattern[1] == pattern[3] and
                pattern[0][0] == pattern[1][1] and pattern[0][1] == pattern[1][0]):
                agents = [pattern[0][0], pattern[0][1]]
                return {
                    'type': 'ping_pong_loop',
                    'agents': agents,
                    'details': f"检测到 {agents[0]} ↔ {agents[1]} 乒乓循环（4次往返）",
                    'message': cls._generate_ping_pong_message(agents)
                }
        
        # 检测4: 连续多次转发到同一Agent
        # 改进说明（2026-04-14 15:00）：
        # - 原来检测连续3次就触发，但这对于多步骤任务来说太严格了
        # - 例如：查询列表 → 查询详情 → 修改 都需要同一个子Agent
        # - 现在移除这个检测规则，依赖"检测1: 同一Agent访问次数过多(5次)"来防止真正的循环
        # - 如果真的出现问题，检测1会在第5次访问时触发
        
        # 已移除：连续转发检测（会导致正常多步骤任务误报）
        # if len(history) >= 3:
        #     last_three_targets = [h['to'] for h in history[-3:]]
        #     if len(set(last_three_targets)) == 1:
        #         ...
        
        return None
    
    @classmethod
    def clear_history(cls, state: Dict) -> None:
        """
        清除转发历史（新请求开始时调用）
        
        Args:
            state: session.state
        """
        if cls.STATE_KEY in state:
            del state[cls.STATE_KEY]
        if cls.VISIT_COUNT_KEY in state:
            del state[cls.VISIT_COUNT_KEY]
        # 【重要修复 2026-04-17】清除无输出返回计数，避免跨请求累积误触发兜底响应
        if cls.NO_OUTPUT_COUNT_KEY in state:
            del state[cls.NO_OUTPUT_COUNT_KEY]
        logger.info("[LoopPrevention] 已清除转发历史和无输出计数")
    
    @classmethod
    def get_history(cls, state: Dict) -> List[Dict]:
        """获取转发历史"""
        return state.get(cls.STATE_KEY, [])
    
    @classmethod
    def get_visit_count(cls, state: Dict, agent_name: str) -> int:
        """获取指定Agent的访问次数"""
        return state.get(cls.VISIT_COUNT_KEY, {}).get(agent_name, 0)
    
    # ======================== 消息生成 ========================
    
    @classmethod
    def _generate_same_agent_message(cls, agent_name: str, count: int) -> str:
        """生成同一Agent重复访问的兜底消息"""
        return f"""抱歉，在处理您的请求时遇到了问题。

**问题**: 系统在尝试处理您的请求时出现了重复循环。

**建议**:
1. 请尝试更明确地描述您的需求
2. 如果问题持续，请刷新页面后重试
3. 或者分步骤完成您的任务

如有其他问题，请随时告诉我。"""
    
    @classmethod
    def _generate_max_transfers_message(cls, count: int) -> str:
        """生成超出最大转发次数的兜底消息"""
        return f"""抱歉，处理您的请求时操作步骤过多。

**问题**: 您的请求涉及太多操作步骤，超出了单次处理能力。

**建议**:
1. 请将复杂任务拆分成多个简单步骤
2. 每次只进行一个操作，完成后再进行下一个
3. 如果问题持续，请刷新页面后重试

如有其他问题，请随时告诉我。"""
    
    @classmethod
    def _generate_ping_pong_message(cls, agents: List[str]) -> str:
        """生成乒乓循环的兜底消息"""
        return f"""抱歉，在处理您的请求时遇到了问题。

**问题**: 系统在处理过程中出现了往返循环。

**可能原因**:
- 请求的功能可能暂不支持
- 请求描述可能不够明确

**建议**:
1. 请检查您的请求是否在系统支持范围内
2. 尝试更明确地描述您的需求
3. 如果问题持续，请刷新页面后重试

**当前支持的功能**:
- 查询和修改工程信息（名称、分辨率等）
- 管理全局配置（背景、滤镜、BGM）
- 管理分镜内容（视频、音频、贴纸、字幕）
- 导出视频

如有其他问题，请随时告诉我。"""
    
    @classmethod
    def _generate_repeated_target_message(cls, agent_name: str) -> str:
        """生成重复目标的兜底消息"""
        return f"""抱歉，在处理您的请求时遇到了问题。

**问题**: 系统在尝试处理时出现了重复操作。

**建议**:
1. 请尝试更明确地描述您的需求
2. 如果问题持续，请刷新页面后重试

如有其他问题，请随时告诉我。"""

    # ======================== 无输出返回检测（2026-04-17新增）========================
    
    @classmethod
    def record_no_output_return(cls, state: Dict, agent_name: str) -> None:
        """
        记录子Agent无输出返回（用于检测"功能不支持但不告知用户"的情况）
        
        Args:
            state: session.state
            agent_name: 子Agent名称
        """
        if cls.NO_OUTPUT_COUNT_KEY not in state:
            state[cls.NO_OUTPUT_COUNT_KEY] = {}
        
        if agent_name not in state[cls.NO_OUTPUT_COUNT_KEY]:
            state[cls.NO_OUTPUT_COUNT_KEY][agent_name] = 0
        state[cls.NO_OUTPUT_COUNT_KEY][agent_name] += 1
        
        logger.warning(f"[LoopPrevention] 记录无输出返回: {agent_name} "
                      f"(累计次数: {state[cls.NO_OUTPUT_COUNT_KEY][agent_name]})")
    
    @classmethod
    def clear_no_output_count(cls, state: Dict, agent_name: str = None) -> None:
        """
        清除无输出返回计数
        
        Args:
            state: session.state
            agent_name: Agent名称，如果为None则清除全部
        """
        if cls.NO_OUTPUT_COUNT_KEY in state:
            if agent_name:
                if agent_name in state[cls.NO_OUTPUT_COUNT_KEY]:
                    del state[cls.NO_OUTPUT_COUNT_KEY][agent_name]
            else:
                del state[cls.NO_OUTPUT_COUNT_KEY]
    
    @classmethod
    def check_no_output_loop(cls, state: Dict, agent_name: str) -> Optional[Dict[str, Any]]:
        """
        检测无输出返回循环
        
        当同一个子Agent多次返回父Agent但没有实际输出时，说明：
        1. 用户请求的功能不支持
        2. 但子Agent没有告知用户
        3. 导致父Agent反复路由到同一子Agent
        
        Returns:
            None: 未检测到问题
            Dict: 循环信息
        """
        no_output_count = state.get(cls.NO_OUTPUT_COUNT_KEY, {}).get(agent_name, 0)
        
        if no_output_count >= cls.MAX_NO_OUTPUT_RETURNS:
            return {
                'type': 'no_output_loop',
                'agent': agent_name,
                'count': no_output_count,
                'details': f"Agent '{agent_name}' 已连续 {no_output_count} 次无输出返回",
                'message': cls._generate_no_output_message(agent_name)
            }
        
        return None
    
    @classmethod
    def _generate_no_output_message(cls, agent_name: str) -> str:
        """生成无输出循环的兜底消息（针对功能不支持的情况）"""
        # 根据agent_name判断是哪个模块
        feature_hint = ""
        if "info" in agent_name:
            feature_hint = """
**暂不支持的功能**:
- 创建新的混剪工程（请在产品界面中手动创建）
- 删除混剪工程（请在产品界面中手动删除）
- 切换到其他混剪工程进行编辑"""
        elif "config" in agent_name:
            feature_hint = """
**暂不支持的功能**:
- 某些高级配置选项"""
        elif "export" in agent_name:
            feature_hint = """
**暂不支持的功能**:
- 某些特殊格式的导出"""
        
        return f"""抱歉，您请求的功能目前暂不支持。
{feature_hint}

**当前支持的功能**:
- 查询和修改工程信息（名称、分辨率等）
- 管理全局配置（背景、滤镜、BGM）
- 管理分镜内容（视频、音频、贴纸、字幕）
- 导出视频到剪映或最终视频

**建议**:
1. 请检查您的需求是否在支持范围内
2. 如果需要创建/删除工程，请在产品界面中操作
3. 有其他问题请随时告诉我

如有其他问题，请随时告诉我。"""


def trigger_loop_interrupt(session_id: str) -> None:
    """
    触发循环中断，通知 run.py 停止后续处理
    
    【重要功能 2026-04-17】
    当检测到循环并生成兜底响应后，调用此函数设置中断标志。
    run.py 的 event_generator 会在下一次循环时检测到中断标志并 break，
    从而避免兜底消息和后续正常输出同时显示的问题。
    
    Args:
        session_id: 会话ID
    """
    if session_id:
        from src.core.redis_keys import RedisKey
        interrupt_key = RedisKey.interrupt(session_id)
        # 设置中断标志，使用特殊值标识是循环检测触发的
        # 60秒过期，足够 run.py 检测到并处理
        redis_client.set(interrupt_key, "loop_detected", ex=60)
        logger.warning(f"[LoopPrevention] 已设置循环中断标志: session_id={session_id}")


def generate_fallback_response(loop_info: Dict[str, Any], session_id: str = None) -> LlmResponse:
    """
    生成兜底响应
    
    【重要更新 2026-04-17】
    增加 session_id 参数，用于触发中断。
    当生成兜底响应时，会自动设置 Redis 中断标志，
    通知 run.py 停止后续处理，避免重复输出。
    
    Args:
        loop_info: 循环检测信息
        session_id: 会话ID（可选，传入后会触发中断）
        
    Returns:
        LlmResponse: 兜底响应对象
    """
    message = loop_info.get('message', '抱歉，处理您的请求时遇到问题。请稍后重试。')
    
    logger.warning(f"[LoopPrevention] 生成兜底响应: type={loop_info.get('type')}, "
                  f"details={loop_info.get('details')}, session_id={session_id}")
    
    # 【关键】设置中断标志，通知 run.py 停止后续处理
    # 这样可以避免兜底消息和后续正常输出同时显示
    if session_id:
        trigger_loop_interrupt(session_id)
    
    return LlmResponse(
        content=types.Content(
            role='model',
            parts=[types.Part(text=message)]
        )
    )


def check_and_handle_loop(state: Dict, current_agent: str, auto_record: bool = False) -> Optional[LlmResponse]:
    """
    检查循环并返回兜底响应（便捷函数）
    
    Args:
        state: session.state
        current_agent: 当前Agent名称
        auto_record: 是否自动记录访问（默认False，因为transfer时已经记录了）
        
    Returns:
        None: 无循环，继续正常流程
        LlmResponse: 检测到循环，返回兜底响应
    """
    # 只有明确要求时才记录（避免与record_transfer重复计数）
    if auto_record:
        AgentTransferTracker.record_agent_run(state, current_agent)
    
    # 检测循环
    loop_info = AgentTransferTracker.detect_loop(state, current_agent)
    
    if loop_info:
        logger.warning(f"[LoopPrevention] 检测到循环! type={loop_info['type']}, "
                      f"agent={current_agent}, details={loop_info['details']}")
        return generate_fallback_response(loop_info)
    
    return None
