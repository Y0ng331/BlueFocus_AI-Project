"""
用户意图检测与安全防护模块

功能：
1. 模糊意图检测 - 当用户请求不明确时，提示需要澄清
2. 危险操作意图验证 - 检查用户请求是否真的包含危险操作意图
3. 危险操作二次确认 - 即使意图匹配，也需要用户确认

使用方式：
- 在 before_model_callback 中调用 check_intent_safety() 检测意图问题
- 在工具调用前调用 validate_dangerous_operation() 验证危险操作

解决的问题：
- LLM 幻觉导致的危险操作（用户说"打开咖啡"但LLM执行删除）
- 用户请求不明确导致的循环和错误执行
"""

import re
import logging
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime

from google.adk.models.llm_response import LlmResponse
from google.genai import types

logger = logging.getLogger("avp_agent_service")


# ============================================================================
# 配置定义
# ============================================================================

# 危险操作及其对应的用户意图关键词
DANGEROUS_OPERATIONS = {
    # 删除操作
    'delete_shot_video_material': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉', '干掉', '移走'],
        'description': '删除分镜视频',
        'risk_level': 'high'
    },
    'delete_global_bgm': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除背景音乐',
        'risk_level': 'high'
    },
    'delete_global_sticker': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除全局贴纸',
        'risk_level': 'high'
    },
    'delete_global_audio': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除全局音频',
        'risk_level': 'high'
    },
    'delete_shooting': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除分镜',
        'risk_level': 'high'
    },
    'delete_shot_sticker': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除分镜贴纸',
        'risk_level': 'medium'
    },
    'delete_shot_sound_effect': {
        'keywords': ['删除', '移除', '清除', '去掉', '删掉'],
        'description': '删除分镜音效',
        'risk_level': 'medium'
    },
}

# 模糊意图检测模式
# 这些模式表示用户请求可能不够明确，需要进一步澄清
AMBIGUOUS_INTENT_PATTERNS = [
    # 模糊的"打开/查看"请求（只有对象，没有具体操作）
    {
        'pattern': r'^(打开|查看|看看|进入|切换到?)\s*(.+)$',
        'type': 'open_ambiguous',
        'clarify_template': '您想对「{target}」做什么操作？\n1. 查看详情信息\n2. 进入编辑模式\n3. 其他（请说明）',
    },
    # 非常简短的请求（可能只是名称或代号）
    {
        'pattern': r'^[\u4e00-\u9fa5a-zA-Z0-9]{1,6}$',
        'type': 'too_short',
        'clarify_template': '请问您想对「{target}」做什么操作？',
    },
]

# 明确意图的关键词（如果包含这些，则认为意图明确）
CLEAR_INTENT_KEYWORDS = [
    # 查询类
    '列出', '查询', '显示', '看一下', '有哪些', '是什么', '告诉我',
    # 修改类
    '修改', '更新', '设置', '改成', '调整', '换成',
    # 添加类
    '添加', '新增', '上传', '导入', '加入',
    # 删除类
    '删除', '移除', '清除', '去掉',
    # 导出类
    '导出', '下载', '生成', '预览',
]

# 问候语和常见简短对话（不应触发模糊意图检测）
GREETING_PATTERNS = [
    '你好', '您好', 'hi', 'hello', '嗨', '哈喽', '早上好', '下午好', '晚上好',
    '谢谢', '感谢', '好的', '收到', '明白', '知道了', '了解',
    '是', '是的', '对', '对的', '确认', '确定', '可以', '行', '嗯', '好',
    '不', '不是', '不对', '取消', '算了', '不要', '不用',
    '帮助', '怎么用', '能做什么', '功能',
]


class IntentSafetyChecker:
    """用户意图安全检查器"""
    
    # Session state中的key
    CURRENT_USER_MESSAGE_KEY = '_current_user_message'
    PENDING_DANGEROUS_OP_KEY = '_pending_dangerous_operation'
    PENDING_CLARIFICATION_KEY = '_pending_clarification'
    
    @classmethod
    def save_user_message(cls, state: Dict, user_message: str) -> None:
        """
        保存当前用户消息（在请求入口处调用）
        
        Args:
            state: session.state
            user_message: 用户消息
        """
        state[cls.CURRENT_USER_MESSAGE_KEY] = user_message
        logger.info(f"[IntentSafety] 保存用户消息: {user_message[:50]}...")
    
    @classmethod
    def get_user_message(cls, state: Dict) -> str:
        """获取当前用户消息"""
        return state.get(cls.CURRENT_USER_MESSAGE_KEY, '')
    
    @classmethod
    def clear_pending_states(cls, state: Dict) -> None:
        """清除待确认状态（新请求开始时调用）"""
        if cls.PENDING_DANGEROUS_OP_KEY in state:
            del state[cls.PENDING_DANGEROUS_OP_KEY]
        if cls.PENDING_CLARIFICATION_KEY in state:
            del state[cls.PENDING_CLARIFICATION_KEY]
    
    # ======================== 模糊意图检测 ========================
    
    @classmethod
    def check_intent_clarity(cls, user_message: str, state: Dict) -> Optional[str]:
        """
        检查用户意图是否明确
        
        Args:
            user_message: 用户消息
            state: session.state
            
        Returns:
            None: 意图明确，可以继续
            str: 需要澄清的问题
        """
        message = user_message.strip()
        message_lower = message.lower()  # 用于大小写不敏感匹配
        
        # 检查是否正在等待澄清的回复
        if cls.PENDING_CLARIFICATION_KEY in state:
            # 用户已经回复了澄清问题，清除状态
            del state[cls.PENDING_CLARIFICATION_KEY]
            logger.info("[IntentSafety] 用户回复了澄清问题，继续处理")
            return None
        
        # 【重要】检查是否是问候语或常见简短对话
        # 这些不应该触发模糊意图检测
        for greeting in GREETING_PATTERNS:
            if message_lower == greeting.lower() or message == greeting:
                logger.debug(f"[IntentSafety] 检测到问候语/常见对话: {message}")
                return None
        
        # 检查是否包含明确意图关键词
        for keyword in CLEAR_INTENT_KEYWORDS:
            if keyword in message:
                logger.debug(f"[IntentSafety] 检测到明确意图关键词: {keyword}")
                return None
        
        # 检查是否匹配模糊意图模式
        for pattern_info in AMBIGUOUS_INTENT_PATTERNS:
            match = re.match(pattern_info['pattern'], message)
            if match:
                # 提取目标对象
                if match.lastindex and match.lastindex >= 1:
                    if pattern_info['type'] == 'open_ambiguous' and match.lastindex >= 2:
                        target = match.group(2).strip()
                    else:
                        target = match.group(0).strip()
                else:
                    target = message
                
                # 生成澄清问题
                clarify_question = pattern_info['clarify_template'].format(target=target)
                
                # 记录待澄清状态
                state[cls.PENDING_CLARIFICATION_KEY] = {
                    'type': pattern_info['type'],
                    'target': target,
                    'original_message': message,
                    'timestamp': datetime.now().isoformat()
                }
                
                logger.info(f"[IntentSafety] 检测到模糊意图: type={pattern_info['type']}, target={target}")
                return clarify_question
        
        return None
    
    # ======================== 危险操作意图验证 ========================
    
    @classmethod
    def validate_dangerous_operation(
        cls, 
        tool_name: str, 
        args: Dict, 
        state: Dict
    ) -> Tuple[bool, Optional[str]]:
        """
        验证危险操作是否与用户意图匹配
        
        Args:
            tool_name: 工具名称
            args: 工具参数
            state: session.state
            
        Returns:
            (True, None): 可以执行
            (False, message): 不能执行，返回提示消息
        """
        # 检查是否是危险操作
        if tool_name not in DANGEROUS_OPERATIONS:
            return (True, None)
        
        op_config = DANGEROUS_OPERATIONS[tool_name]
        user_message = cls.get_user_message(state)
        
        # 检查用户请求是否包含删除意图
        has_delete_intent = any(kw in user_message for kw in op_config['keywords'])
        
        if not has_delete_intent:
            # 用户没有删除意图，但 LLM 要执行删除 → 幻觉！
            logger.warning(f"[IntentSafety] 🚨 检测到LLM幻觉！")
            logger.warning(f"[IntentSafety] 用户请求: {user_message}")
            logger.warning(f"[IntentSafety] LLM尝试执行: {tool_name} ({op_config['description']})")
            
            return (False, f"""⚠️ **检测到异常操作**

您的请求是：「{user_message}」

但系统准备执行：**{op_config['description']}**

这与您的请求不符。如果您确实需要{op_config['description']}，请明确说明，例如：
- "删除XXX"
- "移除XXX"
""")
        
        # 用户有删除意图，检查是否已确认
        pending_op = state.get(cls.PENDING_DANGEROUS_OP_KEY)
        
        if pending_op and pending_op.get('tool_name') == tool_name:
            # 检查用户是否确认了
            if '确认' in user_message or '是的' in user_message or '确定' in user_message:
                # 已确认，清除状态并执行
                del state[cls.PENDING_DANGEROUS_OP_KEY]
                logger.info(f"[IntentSafety] 用户确认了{op_config['description']}操作")
                return (True, None)
            else:
                # 用户没有明确确认，可能是新的请求
                # 如果新请求也是删除，则需要重新确认
                pass
        
        # 需要用户确认
        state[cls.PENDING_DANGEROUS_OP_KEY] = {
            'tool_name': tool_name,
            'args': args,
            'description': op_config['description'],
            'timestamp': datetime.now().isoformat()
        }
        
        logger.info(f"[IntentSafety] 要求用户确认{op_config['description']}操作")
        
        return (False, f"""⚠️ **请确认删除操作**

您确定要**{op_config['description']}**吗？

此操作**不可撤销**，删除后内容将永久丢失。

请回复「确认」继续执行，或说明其他需求。""")
    
    # ======================== 综合安全检查 ========================
    
    @classmethod
    def check_before_model(cls, state: Dict, agent_name: str) -> Optional[LlmResponse]:
        """
        模型调用前的综合安全检查（在before_model_callback中调用）
        
        Args:
            state: session.state
            agent_name: 当前Agent名称
            
        Returns:
            None: 安全检查通过
            LlmResponse: 需要返回给用户的响应（澄清问题或警告）
        """
        user_message = cls.get_user_message(state)
        
        if not user_message:
            # 没有用户消息，可能是系统调用
            return None
        
        # 检查意图是否明确（仅在根Agent或父Agent级别检查）
        # 子Agent不做此检查，因为请求已经被路由过来了
        if agent_name in ['avp_agent', 'mix_project_agent_v3']:
            clarify_question = cls.check_intent_clarity(user_message, state)
            if clarify_question:
                logger.info(f"[IntentSafety] 需要澄清用户意图")
                return LlmResponse(
                    content=types.Content(
                        role='model',
                        parts=[types.Part(text=clarify_question)]
                    )
                )
        
        return None
    
    @classmethod
    def check_before_tool_call(
        cls, 
        tool_name: str, 
        args: Dict, 
        state: Dict
    ) -> Optional[LlmResponse]:
        """
        工具调用前的安全检查
        
        Args:
            tool_name: 工具名称
            args: 工具参数
            state: session.state
            
        Returns:
            None: 安全检查通过，可以执行工具
            LlmResponse: 需要返回给用户的响应（确认请求或警告）
        """
        can_execute, message = cls.validate_dangerous_operation(tool_name, args, state)
        
        if not can_execute:
            return LlmResponse(
                content=types.Content(
                    role='model',
                    parts=[types.Part(text=message)]
                )
            )
        
        return None


# ============================================================================
# 子Agent输出检查
# ============================================================================

class SubAgentOutputChecker:
    """
    子Agent输出检查器 - 解决"调用工具后不输出结果就返回"的问题
    
    重要设计原则：
    1. 只检查"查询类工具调用成功后没有输出"的情况
    2. 如果子Agent判断无法处理任务，**必须告知用户**后才能返回
    3. 如果工具调用失败，子Agent可以不输出数据（因为没有数据可输出）
    
    重要改进（2026-04-17）：
    - 增加"不支持功能检测"：如果用户请求不支持的功能，子Agent必须告知用户
    - 防止"静默返回"导致的循环：任何情况下返回父Agent前都应有输出
    """
    
    # Session state中的key
    TOOL_CALLED_KEY = '_sub_agent_tool_called'
    TOOL_SUCCESS_KEY = '_sub_agent_tool_success'
    TEXT_OUTPUT_KEY = '_sub_agent_text_output'
    TRANSFER_COUNT_KEY = '_sub_agent_transfer_count'  # 新增：记录连续返回次数
    
    # 查询类工具（这些工具成功后应该有数据输出给用户）
    QUERY_TOOLS = {
        'query_mixproject_list',
        'query_mixproject_info',
        'query_shooting_list',
        'query_global_fill_background',
        'query_global_filter',
        'query_global_bgm',
        'query_global_sticker',
        'query_global_audio_config',
        'query_global_captions',
        'get_shot_video_info',
        'get_shot_audio_config',
        'query_shot_sticker',
        'get_shot_sound_effects',
        'get_shot_caption_info',
    }
    
    @classmethod
    def record_tool_call(cls, state: Dict, agent_name: str, tool_name: str) -> None:
        """记录工具调用"""
        # 只记录查询类工具
        if tool_name not in cls.QUERY_TOOLS:
            return
            
        if cls.TOOL_CALLED_KEY not in state:
            state[cls.TOOL_CALLED_KEY] = {}
        state[cls.TOOL_CALLED_KEY][agent_name] = {
            'tool_name': tool_name,
            'has_output': False,
            'tool_success': False  # 等待工具返回结果后更新
        }
        logger.debug(f"[OutputChecker] 记录查询工具调用: {agent_name} -> {tool_name}")
    
    @classmethod
    def record_tool_success(cls, state: Dict, agent_name: str, tool_name: str) -> None:
        """记录工具调用成功（有数据返回）"""
        if cls.TOOL_CALLED_KEY in state and agent_name in state[cls.TOOL_CALLED_KEY]:
            if state[cls.TOOL_CALLED_KEY][agent_name].get('tool_name') == tool_name:
                state[cls.TOOL_CALLED_KEY][agent_name]['tool_success'] = True
                logger.debug(f"[OutputChecker] 记录工具成功: {agent_name} -> {tool_name}")
    
    @classmethod
    def record_text_output(cls, state: Dict, agent_name: str) -> None:
        """记录文本输出"""
        if cls.TOOL_CALLED_KEY in state and agent_name in state[cls.TOOL_CALLED_KEY]:
            state[cls.TOOL_CALLED_KEY][agent_name]['has_output'] = True
            logger.debug(f"[OutputChecker] 记录文本输出: {agent_name}")
    
    @classmethod
    def check_before_transfer(cls, state: Dict, agent_name: str) -> Optional[str]:
        """
        在子Agent返回父Agent前检查是否有输出
        
        【重要更新 2026-04-17】简化检测逻辑
        
        只要调用了查询类工具，就认为应该有输出。
        如果没有输出就返回父Agent，强制要求输出。
        
        原因：
        - 之前依赖 tool_success 判断，但这个字段从未被正确设置
        - 从实际场景来看，如果子Agent调用了查询工具（如 query_mixproject_list），
          说明它正在尝试获取数据，成功与否都应该向用户说明情况
        - 即使查询失败，也应该告知用户"查询失败"，而不是静默返回
        
        Returns:
            None: 检查通过，可以返回
            str: 需要输出，返回提示消息
        """
        tool_info = state.get(cls.TOOL_CALLED_KEY, {}).get(agent_name)
        if not tool_info:
            # 没有调用查询工具，或者调用的不是查询类工具，可以直接返回
            return None
        
        tool_name = tool_info.get('tool_name', '未知工具')
        has_output = tool_info.get('has_output', False)
        
        # 【简化逻辑】只要调用了查询工具且没有输出，就要求输出
        # 不再依赖 tool_success，因为：
        # 1. 工具成功：应该输出查询结果
        # 2. 工具失败：应该告知用户查询失败
        # 无论哪种情况都不应该静默返回
        if not has_output:
            logger.warning(f"[OutputChecker] 子Agent {agent_name} 调用了 {tool_name} 但没有输出结果")
            return f"您调用了查询工具 {tool_name}，必须将结果（无论成功或失败）告知用户后才能返回。请输出查询结果。"
        
        return None
    
    @classmethod
    def clear_agent_state(cls, state: Dict, agent_name: str) -> None:
        """清除指定Agent的状态"""
        if cls.TOOL_CALLED_KEY in state and agent_name in state[cls.TOOL_CALLED_KEY]:
            del state[cls.TOOL_CALLED_KEY][agent_name]


def check_sub_agent_output(
    llm_response: LlmResponse, 
    state: Dict, 
    agent_name: str
) -> Optional[LlmResponse]:
    """
    检查子Agent的输出是否完整
    
    【重要更新 2026-04-17】修复了 tool_success 未被记录的bug
    
    在 after_model_callback 中调用，检测：
    1. 是否调用了工具
    2. 是否有文本输出
    3. 如果调用了工具但没有文本输出就要返回，则强制要求输出
    
    Returns:
        None: 检查通过
        LlmResponse: 需要强制输出的响应
    """
    if not llm_response.content or not llm_response.content.parts:
        return None
    
    has_text_output = False
    has_tool_call = False
    has_transfer_to_parent = False
    tool_name = None
    
    for part in llm_response.content.parts:
        # 检查是否有文本输出（非thought）
        # 【关键】text 必须有实际内容，不能只是空白字符
        if hasattr(part, 'text') and part.text:
            text_content = part.text.strip()
            # 排除 thought（思考过程）
            is_thought = getattr(part, 'thought', False)
            if text_content and not is_thought:
                has_text_output = True
                SubAgentOutputChecker.record_text_output(state, agent_name)
                logger.debug(f"[OutputChecker] 检测到文本输出: {text_content[:50]}...")
        
        # 检查是否有工具调用
        if hasattr(part, 'function_call') and part.function_call:
            func_name = part.function_call.name
            if func_name == 'transfer_to_agent':
                args = part.function_call.args or {}
                target = args.get('agent_name', '')
                if target == 'mix_project_agent_v3':
                    has_transfer_to_parent = True
            else:
                has_tool_call = True
                tool_name = func_name
                # 记录工具调用
                SubAgentOutputChecker.record_tool_call(state, agent_name, func_name)
    
    # 如果要返回父Agent，检查是否有输出
    if has_transfer_to_parent:
        # 【关键修复】检查这一轮是否已经有了文本输出
        # 如果这一轮就有文本输出，说明LLM已经输出了结果，可以返回
        if has_text_output:
            logger.debug(f"[OutputChecker] 子Agent {agent_name} 有文本输出，允许返回")
            SubAgentOutputChecker.clear_agent_state(state, agent_name)
            return None
        
        # 检查之前是否调用过工具且成功但没有输出
        warning = SubAgentOutputChecker.check_before_transfer(state, agent_name)
        if warning:
            logger.warning(f"[OutputChecker] 子Agent {agent_name} 准备返回但没有输出结果，强制要求输出")
            # 返回一个提示，让LLM输出结果
            return LlmResponse(
                content=types.Content(
                    role='model',
                    parts=[types.Part(text=f"[系统提示] {warning}")]
                )
            )
        # 清除状态
        SubAgentOutputChecker.clear_agent_state(state, agent_name)
    
    return None


# ============================================================================
# 便捷函数
# ============================================================================

def check_intent_safety(state: Dict, agent_name: str) -> Optional[LlmResponse]:
    """
    便捷函数：检查意图安全性
    
    在 before_model_callback 中使用
    """
    return IntentSafetyChecker.check_before_model(state, agent_name)


def validate_tool_call_safety(tool_name: str, args: Dict, state: Dict) -> Optional[LlmResponse]:
    """
    便捷函数：验证工具调用安全性
    
    在工具调用前使用
    """
    return IntentSafetyChecker.check_before_tool_call(tool_name, args, state)


def save_user_message(state: Dict, user_message: str) -> None:
    """
    便捷函数：保存用户消息
    
    在请求入口处使用
    """
    IntentSafetyChecker.save_user_message(state, user_message)


def clear_safety_states(state: Dict) -> None:
    """
    便捷函数：清除安全相关状态
    
    在新请求开始时使用
    """
    IntentSafetyChecker.clear_pending_states(state)
