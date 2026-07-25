"""沙箱配置、枚举、结果类型。"""
import hashlib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict


class SandboxBackendType(str, Enum):
    """沙箱后端类型。"""
    LOCAL = "local"       # 宿主机子进程
    DOCKER = "docker"     # Docker 容器
    E2B = "e2b"           # E2B 云端沙箱


@dataclass
class SandboxConfig:
    """沙箱配置。

    命名规则：
      - 通用配置（所有 provider 共享）：直接命名，如 timeout / memory_mb / cpu_quota
      - 平台特有配置：{plat}_ 前缀，如 docker_image / e2b_api_key / e2b_template
    """
    backend_type: SandboxBackendType = SandboxBackendType.LOCAL
    # ── 通用 ──
    timeout: int = 120                    # 执行超时（秒），所有 provider 统一
    max_output_len: int = 50000           # stdout/stderr 截断长度
    memory_mb: int = 512                  # 内存限制（MB）
    cpu_quota: int = 50000                # CPU 配额（微秒/周期）
    # ── Docker 特有 ──
    docker_image: str = "python:3.12-slim"
    # ── E2B 特有 ──
    e2b_api_key: str = ""
    e2b_template: str = "base"
    e2b_sandbox_ttl: int = 86400           # 沙箱空闲保活时长（秒），close 时续期，默认 24h

    @staticmethod
    def from_conf() -> "SandboxConfig":
        """从 conf/config.conf [claude_sandbox] 读取沙箱配置。

        缺失项使用 SandboxConfig 默认值。
        """
        from conf import cnf
        cfg = cnf.dict.get("claude_sandbox", {})

        backend_str = str(cfg.get("backend", "local")).strip().lower()
        try:
            backend_type = SandboxBackendType(backend_str)
        except ValueError:
            backend_type = SandboxBackendType.LOCAL

        return SandboxConfig(
            backend_type=backend_type,
            timeout=int(cfg.get("timeout", 120)),
            max_output_len=int(cfg.get("max_output_len", 50000)),
            memory_mb=int(cfg.get("memory_mb", 512)),
            cpu_quota=int(cfg.get("cpu_quota", 50000)),
            docker_image=str(cfg.get("docker_image", "python:3.12-slim")).strip(),
            e2b_api_key=str(cfg.get("e2b_api_key", "")).strip(),
            e2b_template=str(cfg.get("e2b_template", "base")).strip(),
            e2b_sandbox_ttl=int(cfg.get("e2b_sandbox_ttl", 3600)),
        )


@dataclass
class SandboxResult:
    """代码执行结果。"""
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    success: bool = True
    duration_ms: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def error(msg: str) -> "SandboxResult":
        return SandboxResult(stdout="", stderr=msg, exit_code=-1, success=False)

    @staticmethod
    def timeout(timeout_sec: int) -> "SandboxResult":
        return SandboxResult(
            stdout="", stderr=f"执行超时 ({timeout_sec}s)", exit_code=-9, success=False,
        )


@dataclass
class FileInfo:
    """工作空间文件信息。"""
    path: str                   # 相对路径
    name: str                   # 文件名
    is_directory: bool = False
    size: int = 0               # 字节
    hash: str = ""              # MD5
    modified_at: float = 0.0    # Unix timestamp


def compute_file_hash(filepath: str) -> str:
    """计算文件 MD5 哈希。"""
    h = hashlib.md5()
    try:
        with open(filepath, "rb") as f:
            while chunk := f.read(8192):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""
