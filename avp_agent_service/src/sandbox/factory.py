"""沙箱工厂 — 根据 backend_type 创建对应 SandboxProvider。"""
from .base import SandboxProvider
from .config import SandboxBackendType, SandboxConfig


def create_sandbox(config: SandboxConfig | None = None) -> SandboxProvider:
    """根据配置创建沙箱 provider 实例。

    Args:
        config: 沙箱配置，为 None 时使用默认配置（LOCAL 后端）。

    Returns:
        SandboxProvider 实例（未初始化，需调用 initialize）。
    """
    if config is None:
        config = SandboxConfig()

    if config.backend_type == SandboxBackendType.LOCAL:
        from .providers.local_provider import LocalSandboxProvider
        return LocalSandboxProvider(config)

    elif config.backend_type == SandboxBackendType.DOCKER:
        from .providers.docker_provider import DockerSandboxProvider
        return DockerSandboxProvider(config)

    elif config.backend_type == SandboxBackendType.E2B:
        from .providers.e2b_provider import E2BSandboxProvider
        return E2BSandboxProvider(config)

    else:
        raise ValueError(f"不支持的沙箱后端类型: {config.backend_type}")
