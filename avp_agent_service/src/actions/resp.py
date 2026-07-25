from src.actions.base import RespCode, RespStatus, BaseResponse
from pydantic import BaseModel, Field

class SessionCreateResponse(BaseResponse):
    data: dict

class SessionListResponse(BaseResponse):
    data: dict

class SessionItem(BaseModel):
    id: str = Field(description="Session ID")
    appName: str = Field(description="App Name")
    userId: str = Field(description="User ID")
    createTime: int = Field(description="Create Time")
    lastUpdateTime: int = Field(description="Last Update Time")
    state: dict = Field(description="State")

class SessionDetailResponse(BaseResponse):
    data: SessionItem