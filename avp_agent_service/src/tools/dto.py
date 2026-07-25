"""
Blue API MCP 工具输入 DTO 定义。

SDK tool handler 接收 dict，在 mcp_server.py 中解析为 DTO 后传递给 impl 层。
好处：impl 函数签名清晰、IDE 补全友好、默认值集中管理。
"""
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ExecApiInput:
    """blue_exec_api 输入。"""
    api_code: str
    body: dict = field(default_factory=dict)


@dataclass
class ActivateSkillInput:
    """activate_skill 输入。"""
    skill_names: list[str] = field(default_factory=list)


@dataclass
class RegisterAsyncPollInput:
    """register_async_poll 输入。"""
    query_api_code: str
    query_params: dict = field(default_factory=dict)
    completion_config: dict = field(default_factory=dict)
    exec_api_code: str = ""
    exec_api_response: Optional[dict] = None
    poll_interval: int = 30
    max_polls: int = 60
    delay_minutes: int = 0
    context_message: str = ""

    @classmethod
    def from_args(cls, args: dict) -> "RegisterAsyncPollInput":
        return cls(
            query_api_code=args.get("query_api_code", ""),
            query_params=args.get("query_params", {}),
            completion_config=args.get("completion_config", {}),
            exec_api_code=args.get("exec_api_code", ""),
            exec_api_response=args.get("exec_api_response"),
            poll_interval=args.get("poll_interval", 30),
            max_polls=args.get("max_polls", 60),
            delay_minutes=args.get("delay_minutes", 0),
            context_message=args.get("context_message", ""),
        )


@dataclass
class RunScriptInput:
    """run_python_script 输入。"""
    script_path: str
    script_args: Optional[list[str]] = None


@dataclass
class SandboxBashInput:
    """sandbox_bash 输入。"""
    command: str
