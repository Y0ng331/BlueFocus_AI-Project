from pydantic import BaseModel, Field
from typing import Dict, Any, Optional, List
from conf import cnf

# configparser 会将 key 转换为小写，所以使用 model_name
MODEL_NAME = cnf.llm_model["model_name"]
ROOT_AGENT_NAME = "avp_agent"

class MagicVarsDict(BaseModel):
    project_id: str = Field(default=None, description="项目id")
    mix_project_id: int = Field(default=None, description="混剪工程id")
    shooting_id: int = Field(default=None, description="分镜id")
    material_id: int = Field(default=None, description="素材id")
    txt_id: str = Field(default=None, description="文档id")
    var_name: str = Field(default=None, description="变量名")
    var_type: str = Field(default=None, description="变量类型")
    story_board_id: int = Field(default=None, description="故事板id")
    feishu_id: int = Field(default=None, description="飞书表格id")
    second_start: float = Field(default=None, description="切片开始时间")
    second_end: float = Field(default=None, description="切片结束时间")

# Input schema for root agent
class RootAgentInput(BaseModel):
    """输入样例"""
    query: str = Field(description="The user query or request")
    context: Optional[Dict[str, Any]] = Field(default=None, description="额外上下文信息")
    # session_id: Optional[str] = Field(default=None, description="Session ID")
    header: Optional[Dict[str, Any]] = Field(default=None, description="HTTP header 字段，可用于携带认证信息、追踪ID等")
    authorization: Optional[str] = Field(default=None, description="Authorization 字段，可用于携带认证信息")
    # user_name: Optional[str] = Field(default=None, description="用户名")
    magic_vars: Optional[List[MagicVarsDict]] = Field(default=None, description="魔法变量")
    ext: Optional[Dict[str, Any]] = Field(default=None, description="额外数据")

class MixProjectInput(BaseModel):
    project_id: str = Field(description="项目id")
    user_uid: int = Field(description="用户唯一标识符，必须为整数。例如：10001")
    shooting_id: Optional[int] = Field(default=None, description="分镜id")
    material_id: Optional[int] = Field(default=None, description="素材id")
    txt_id: Optional[str] = Field(default=None, description="文档id")
    var_name: Optional[str] = Field(default=None, description="变量名")
    var_type: Optional[str] = Field(default=None, description="变量类型")
    story_board_id: Optional[int] = Field(default=None, description="故事板id")
    feishu_id: Optional[int] = Field(default=None, description="飞书表格id")
    second_start: Optional[float] = Field(default=None, description="切片开始时间")
    second_end: Optional[float] = Field(default=None, description="切片结束时间")

    query: Optional[str] = Field(default=None, description="The user query or request")
    magic_vars: Optional[List[MagicVarsDict]] = Field(default=None, description="魔法变量")

class AnimeInput(BaseModel):
    project_id: str = Field(description="项目id")
    user_uid: int = Field(description="用户唯一标识符，必须为整数。例如：10001")
    txt_id: str = Field(description="剧本id")
