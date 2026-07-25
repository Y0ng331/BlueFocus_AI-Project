"""
Todo Planner - 基于ADK Planner机制的任务规划器

功能：
1. 根据Agent转移自动生成TODO List
2. 将TODO List持久化到session.state
3. 在后续响应中更新TODO List状态

session.state存储格式：
{
    "task_todo_list": {
        "task_id": "xxx",
        "created_at": 1234567890,
        "items": [
            {"step": 1, "title": "任务A", "status": "pending"},
            {"step": 2, "title": "任务B", "status": "completed"},
        ],
        "text_output": "[已完成] 任务1: xxx\n[执行中] 任务2: xxx"
    }
}
"""
import logging
import uuid
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum

from google.genai import types
from pydantic import BaseModel, Field
from typing_extensions import override

from google.adk.planners.plan_re_act_planner import PlanReActPlanner
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.models.llm_request import LlmRequest

logger = logging.getLogger("avp_agent_service")


# ============================================================================
# 数据模型
# ============================================================================

class TodoStatus(str, Enum):
    """Todo项状态枚举"""
    PENDING = "pending"      # 待执行
    IN_PROGRESS = "in_progress"  # 执行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"        # 失败


class TodoItem(BaseModel):
    """单个Todo项"""
    step: int = Field(description="步骤序号")
    title: str = Field(description="任务标题")
    status: TodoStatus = Field(default=TodoStatus.PENDING, description="状态")
    agent_name: Optional[str] = Field(default=None, description="负责的子Agent")


class AgentTodoList(BaseModel):
    """Agent任务列表"""
    task_id: str = Field(description="任务ID")
    created_at: float = Field(default_factory=lambda: datetime.now().timestamp())
    updated_at: float = Field(default_factory=lambda: datetime.now().timestamp())
    items: List[TodoItem] = Field(default_factory=list, description="Todo项列表")
    text_output: str = Field(default="", description="文本输出格式")
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典，用于存储到session.state"""
        return self.model_dump()
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentTodoList":
        """从字典创建实例"""
        return cls.model_validate(data)
    
    def generate_text_output(self) -> str:
        """生成文本输出格式"""
        lines = []
        for item in self.items:
            # 使用ASCII兼容的状态标记，避免Windows GBK编码问题
            status_icon = {
                TodoStatus.PENDING: "[待执行]",
                TodoStatus.IN_PROGRESS: "[执行中]",
                TodoStatus.COMPLETED: "[已完成]",
                TodoStatus.FAILED: "[失败]",
            }.get(item.status, "[待执行]")
            lines.append(f"{status_icon} 任务{item.step}: {item.title}")
        self.text_output = "\n".join(lines)
        return self.text_output
    
    def update_status(self, step: int, status: TodoStatus) -> None:
        """更新指定步骤的状态"""
        for item in self.items:
            if item.step == step:
                item.status = status
                break
        self.updated_at = datetime.now().timestamp()
        self.generate_text_output()
    
    def mark_step_completed(self, step: int) -> None:
        """标记步骤完成"""
        self.update_status(step, TodoStatus.COMPLETED)
    
    def mark_step_in_progress(self, step: int) -> None:
        """标记步骤进行中"""
        self.update_status(step, TodoStatus.IN_PROGRESS)
    
    def get_current_step(self) -> Optional[int]:
        """获取当前正在执行的步骤"""
        for item in self.items:
            if item.status == TodoStatus.IN_PROGRESS:
                return item.step
        # 如果没有进行中的，返回第一个待执行的
        for item in self.items:
            if item.status == TodoStatus.PENDING:
                return item.step
        return None


# ============================================================================
# TODO List 管理器
# ============================================================================

class TodoListManager:
    """Todo List管理器"""
    
    STATE_KEY = "task_todo_list"
    
    @classmethod
    def get_todo_list(cls, state: Dict[str, Any]) -> Optional[AgentTodoList]:
        """从session.state获取todo list"""
        data = state.get(cls.STATE_KEY)
        if data:
            try:
                return AgentTodoList.from_dict(data)
            except Exception as e:
                logger.error(f"[TodoPlanner] 解析todo list失败: {e}")
        return None
    
    @classmethod
    def save_todo_list(cls, state: Dict[str, Any], todo_list: AgentTodoList, log_message: str = None) -> None:
        """保存todo list到session.state"""
        todo_list.updated_at = datetime.now().timestamp()
        todo_list.generate_text_output()
        state[cls.STATE_KEY] = todo_list.to_dict()
        if log_message:
            logger.info(f"[TodoPlanner] {log_message}")
    
    @classmethod
    def clear_todo_list(cls, state: Dict[str, Any]) -> None:
        """清除todo list"""
        if cls.STATE_KEY in state:
            del state[cls.STATE_KEY]
    
    @classmethod
    def has_todo_list(cls, state: Dict[str, Any]) -> bool:
        """检查是否已有todo list"""
        return cls.STATE_KEY in state and state[cls.STATE_KEY] is not None
    
    @classmethod
    def create_from_agent_transfer(
        cls, 
        state: Dict[str, Any], 
        task_id: str, 
        agent_name: str,
        task_description: str = None
    ) -> AgentTodoList:
        """
        根据Agent转移创建单任务todo list
        """
        # Agent名称到任务描述的映射
        agent_task_mapping = {
            "mixproject_info_manager": "管理工程信息",
            "mixproject_global_config_manager": "配置全局设置",
            "mixproject_global_media_manager": "管理全局媒体",
            "mixproject_shot_config_manager": "配置分镜",
            "mixproject_shot_video_manager": "管理分镜视频",
            "mixproject_shot_media_manager": "管理分镜媒体",
            "mixproject_video_export_manager": "导出视频",
        }
        
        title = task_description or agent_task_mapping.get(agent_name, f"执行{agent_name}任务")
        
        todo_list = AgentTodoList(
            task_id=task_id,
            items=[
                TodoItem(step=1, title=title, agent_name=agent_name, status=TodoStatus.IN_PROGRESS)
            ],
        )
        todo_list.generate_text_output()
        cls.save_todo_list(state, todo_list, f"创建任务: {title}")
        
        return todo_list
    
    @classmethod
    def update_by_agent_transfer(cls, state: Dict[str, Any], target_agent: str) -> Optional[AgentTodoList]:
        """
        根据Agent转移更新todo list状态
        """
        todo_list = cls.get_todo_list(state)
        if not todo_list:
            return None
        
        # 找到匹配目标agent的任务，标记为进行中
        for item in todo_list.items:
            if item.agent_name == target_agent and item.status == TodoStatus.PENDING:
                item.status = TodoStatus.IN_PROGRESS
                break
        
        # 将之前进行中的任务标记为完成
        for item in todo_list.items:
            if item.status == TodoStatus.IN_PROGRESS and item.agent_name != target_agent:
                item.status = TodoStatus.COMPLETED
        
        cls.save_todo_list(state, todo_list)
        return todo_list
    
    @classmethod
    def complete_all(cls, state: Dict[str, Any]) -> Optional[AgentTodoList]:
        """标记所有任务完成"""
        todo_list = cls.get_todo_list(state)
        if not todo_list:
            return None
        
        for item in todo_list.items:
            if item.status in [TodoStatus.PENDING, TodoStatus.IN_PROGRESS]:
                item.status = TodoStatus.COMPLETED
        
        cls.save_todo_list(state, todo_list)
        return todo_list


# ============================================================================
# 自定义Planner - 任务规划器
# ============================================================================

class TodoPlanner(PlanReActPlanner):
    """
    任务规划器 - 基于ADK PlanReActPlanner机制
    
    功能：
    1. 根据Agent转移自动生成TODO List
    2. 在响应后更新TODO List状态并持久化
    """
    
    def __init__(self, *, thinking_config: Optional[types.ThinkingConfig] = None):
        """
        初始化任务规划器
        
        Args:
            thinking_config: 可选的thinking配置，用于启用模型内置思考功能
        """
        super().__init__()
        self.thinking_config = thinking_config
    
    def apply_thinking_config(self, llm_request: LlmRequest) -> None:
        """应用thinking配置到LLM请求"""
        if self.thinking_config:
            llm_request.config = llm_request.config or types.GenerateContentConfig()
            llm_request.config.thinking_config = self.thinking_config
    
    @override
    def build_planning_instruction(
        self,
        readonly_context: ReadonlyContext,
        llm_request: LlmRequest,
    ) -> Optional[str]:
        """
        构建规划指令 - 不添加额外指令
        """
        return None
    
    @override
    def process_planning_response(
        self,
        callback_context: CallbackContext,
        response_parts: List[types.Part],
    ) -> Optional[List[types.Part]]:
        """
        处理LLM响应，根据Agent转移自动生成/更新TODO List
        """
        state = callback_context.state
        
        # 如果已经有todo list，检查是否需要更新状态
        if TodoListManager.has_todo_list(state):
            self._update_todo_status(state, response_parts)
            return None
        
        # 检查是否有transfer_to_agent调用，自动生成单任务todo list
        agent_name, task_desc = self._extract_agent_transfer(response_parts)
        if agent_name:
            task_id = f"task_{uuid.uuid4().hex[:8]}"
            TodoListManager.create_from_agent_transfer(
                state, task_id, agent_name, task_desc
            )
            logger.info(f"[TodoPlanner] 根据Agent转移自动生成任务: {agent_name}")
        
        return None
    
    def _extract_agent_transfer(self, response_parts: List[types.Part]) -> tuple[Optional[str], Optional[str]]:
        """
        从响应中提取transfer_to_agent调用信息
        
        Returns:
            (agent_name, task_description) 或 (None, None)
        """
        for part in response_parts:
            if hasattr(part, 'function_call') and part.function_call:
                func_call = part.function_call
                if func_call.name == 'transfer_to_agent':
                    args = func_call.args or {}
                    agent_name = args.get('agent_name', '')
                    return agent_name, None
        
        return None, None
    
    def _update_todo_status(self, state: Dict[str, Any], response_parts: List[types.Part]) -> None:
        """
        更新todo list状态
        
        检测：
        1. transfer_to_agent - 更新对应步骤为进行中
        2. 最终文本响应（无function_call）- 标记任务完成
        """
        # 检查是否有transfer_to_agent
        agent_name, _ = self._extract_agent_transfer(response_parts)
        if agent_name:
            TodoListManager.update_by_agent_transfer(state, agent_name)
            return
        
        # 检查是否是最终响应（没有function_call，有文本内容）
        has_function_call = any(
            hasattr(part, 'function_call') and part.function_call
            for part in response_parts
        )
        has_text = any(
            hasattr(part, 'text') and part.text
            for part in response_parts
        )
        
        if not has_function_call and has_text:
            # 最终响应，标记所有任务完成
            TodoListManager.complete_all(state)
            logger.info("[TodoPlanner] 检测到最终响应，标记所有任务完成")


# ============================================================================
# 便捷函数 - 供外部调用
# ============================================================================

def get_todo_text_output(state: Dict[str, Any]) -> Optional[str]:
    """获取TODO List的文本输出"""
    todo_list = TodoListManager.get_todo_list(state)
    if todo_list:
        return todo_list.text_output
    return None


def get_todo_progress(state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """获取TODO List进度摘要"""
    todo_list = TodoListManager.get_todo_list(state)
    if not todo_list:
        return None
    
    completed = sum(1 for item in todo_list.items if item.status == TodoStatus.COMPLETED)
    total = len(todo_list.items)
    
    return {
        "task_id": todo_list.task_id,
        "total_steps": total,
        "completed_steps": completed,
        "progress_percent": (completed / total * 100) if total > 0 else 0,
        "text_output": todo_list.text_output,
    }
