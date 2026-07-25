"""DockerSandboxProvider — Docker 容器沙箱（预留实现）。

  - 基于 llm_sandbox 库或 docker-py 操作容器
  - bind-mount 宿主 session workdir 到容器 /workspace
  - 文件 RPC 通过 mount 目录共享（与 local 一致）
  - 资源限制通过 Docker runtime_configs 控制
"""
import logging
from typing import Any, Callable, Dict, List

from ..base import SandboxProvider
from ..config import SandboxConfig, SandboxResult, FileInfo

logger = logging.getLogger("avp_agent_service")


class DockerSandboxProvider(SandboxProvider):
    """Docker 容器沙箱。

    TODO: 实现要点
      - initialize: docker.from_env().containers.run(image, detach=True, mounts=[...])
      - execute_script: docker exec + 文件 RPC（通过 bind-mount 共享 rpc_dir）
      - execute_command: docker exec /bin/sh -c 'timeout Ns cmd'
      - list_files: 操作宿主 workdir（bind-mount 语义）
      - close: container.stop() + container.remove()
      - cleanup: 定时清理过期容器
    """

    def __init__(self, config: SandboxConfig):
        super().__init__(config)
        self._container_id: str = ""
        self._session_id: str = ""
        self._workdir: str = ""

    async def initialize(self, session_id: str, workdir: str) -> None:
        self._session_id = session_id
        self._workdir = workdir
        # TODO: 创建 Docker 容器
        # import docker
        # client = docker.from_env()
        # container = client.containers.run(
        #     image=self.config.docker_image,
        #     detach=True,
        #     mounts=[docker.types.Mount(
        #         target="/workspace", source=workdir, type="bind",
        #     )],
        #     mem_limit=f"{self.config.memory_mb}m",
        #     cpu_quota=self.config.cpu_quota,
        #     working_dir="/workspace",
        # )
        # self._container_id = container.id
        raise NotImplementedError("Docker sandbox not implemented yet")

    async def execute_script(
        self,
        script_path: str,
        tool_dispatcher: Callable[[str, Dict[str, Any]], Any],
    ) -> SandboxResult:
        # TODO: docker exec python /workspace/xxx.py
        # 文件 RPC 通过 bind-mount 目录共享，watcher 逻辑与 local 相同
        raise NotImplementedError

    async def execute_command(self, command: str) -> SandboxResult:
        # TODO: docker exec /bin/sh -c 'timeout {n}s {command}'
        raise NotImplementedError

    async def list_files(self, path: str = ".") -> List[FileInfo]:
        # Docker bind-mount 语义：直接操作宿主 workdir
        raise NotImplementedError

    async def upload_file(self, local_path: str, sandbox_path: str) -> bool:
        # bind-mount 共享，无需额外同步
        return True

    async def download_file(self, sandbox_path: str, local_path: str) -> bool:
        # bind-mount 共享，无需额外同步
        return True

    async def close(self) -> None:
        # TODO: container.stop() + container.remove()
        pass

    async def is_alive(self) -> bool:
        # TODO: docker inspect container status
        return False
