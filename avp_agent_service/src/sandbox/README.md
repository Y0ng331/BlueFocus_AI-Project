# sandbox — 代码执行沙箱抽象层

为 AVP Agent Service 的程序化工具调用（`run_python_script`）提供统一的代码执行沙箱接口，支持多后端切换。

## 目录结构

```
src/sandbox/
├── __init__.py              # 包入口，导出公共 API
├── base.py                  # SandboxProvider 抽象基类 + FILE_HASH_SCRIPT
├── call_tool_runtime.py     # call_tool() 运行时文件（执行时复制到 rpc_dir）
├── config.py                # 枚举、配置、结果类型（SandboxConfig / SandboxResult / FileInfo）
├── factory.py               # create_sandbox() 工厂函数
├── workspace.py             # WorkspaceManager — 统一工作空间文件预览
├── providers/
│   ├── __init__.py
│   ├── local_provider.py    # LocalSandboxProvider — 宿主机子进程（当前实现）
│   ├── docker_provider.py   # DockerSandboxProvider — Docker 容器（预留）
│   └── e2b_provider.py      # E2BSandboxProvider — E2B 云端沙箱（预留）
└── README.md
```

## 快速使用

```python
from src.sandbox import create_sandbox, SandboxConfig, WorkspaceManager

# 1. 创建 provider（默认 LOCAL 后端）
config = SandboxConfig(timeout=120)
provider = create_sandbox(config)

# 2. 初始化（绑定 session 和工作目录）
await provider.initialize(session_id="abc123", workdir="/tmp/session_abc123")

# 3. 执行脚本
result = await provider.execute_script(
    script_path="/tmp/session_abc123/task.py",
    tool_dispatcher=my_tool_dispatcher,
)
print(result.stdout, result.exit_code)

# 4. 工作空间预览
ws = WorkspaceManager(provider, workdir="/tmp/session_abc123")
tree = await ws.list_tree()            # 递归文件列表
content = await ws.preview_file("output.csv")  # 文本文件预览
stats = await ws.summary()             # 文件统计摘要

# 5. 关闭
await provider.close()
```

门面入口（向后兼容）：

```python
from src.tools.code_executor import execute_python_script

result = await execute_python_script(
    script_path="/tmp/task.py",
    tool_dispatcher=my_dispatcher,
    timeout=120,
)
```

## 三种后端

| 后端 | 状态 | 文件系统 | 文件 RPC | 适用场景 |
|------|------|----------|----------|----------|
| **local** | 已实现 | 宿主共享 | 文件 RPC（tmp 目录） | 开发/测试，单机部署 |
| **docker** | 预留 | bind-mount | 同 local（挂载共享） | 生产隔离，资源限制 |
| **e2b** | 预留 | 远程 | HTTP 回调 | 云端沙箱，完全隔离 |

通过 `SandboxConfig.backend_type` 切换：

```python
from src.sandbox import SandboxBackendType, SandboxConfig, create_sandbox

config = SandboxConfig(backend_type=SandboxBackendType.DOCKER, docker_image="python:3.12-slim")
provider = create_sandbox(config)
```

## 核心概念

### SandboxProvider 抽象接口

所有后端必须实现以下抽象方法：

| 方法 | 说明 |
|------|------|
| `initialize(session_id, workdir)` | 初始化沙箱，绑定 session 工作目录 |
| `execute_script(script_path, tool_dispatcher)` | 执行 Python 脚本，返回 `SandboxResult` |
| `execute_command(command)` | 执行 shell 命令 |
| `list_files(path)` | 列出工作空间文件，返回 `List[FileInfo]` |
| `upload_file(local_path, sandbox_path)` | 上传文件到沙箱（local/docker 为 noop） |
| `download_file(sandbox_path, local_path)` | 从沙箱下载文件（local/docker 为 noop） |
| `close()` | 释放沙箱资源 |
| `is_alive()` | 检查沙箱存活状态 |

基类还提供两个**默认实现方法**（local/docker 无需覆写）：

| 方法 | 默认行为 | 云端沙箱覆写 |
|------|----------|-------------|
| `install_hash_script()` | noop | 将 `FILE_HASH_SCRIPT` 写入沙箱 `/usr/local/bin/_file_hash.py` |
| `trigger_file_hash_scan()` | 返回 `[]` | 执行哈希脚本，对比快照返回变更文件列表 |

### 文件 RPC（call_tool）

`call_tool()` 的实现已独立为 `call_tool_runtime.py` 文件（非字符串模板）。执行脚本时：

1. 将 `call_tool_runtime.py` 复制到 `rpc_dir`（local）或通过 File API 写入（E2B）
2. 注入一段短 preamble 到用户脚本头部（~6 行）：
   - `sys.path.insert` — 使 `call_tool_runtime` 可被 import
   - `builtins.call_tool = call_tool` — 注册为 Python 内建函数，所有嵌套 import 的模块均可直接调用
   - `os.chdir(workdir)` — 锁定工作目录到 session workspace

通信流程不变：

```
子进程: call_tool("llm_chat", body={...})
  → 写入 tool_request_{uuid}.json（原子: tmp → rename）
  → 轮询等待 tool_response_{uuid}.json

宿主 watcher:
  → 监听 tool_request_*.json
  → 调用 tool_dispatcher(tool_name, args)
  → 写入 tool_response_{uuid}.json（原子: tmp → rename）
```

子进程可通过 `call_tool` 调用所有已注册的 api_code（如 `llm_chat`、`ecom_vidu_create` 等）。

### 文件哈希同步（云端沙箱）

E2B 等远程沙箱无法通过 bind-mount 共享文件系统，采用 MD5 哈希增量同步策略：

```
initialize:
  1. upload 宿主 workdir 文件到沙箱 /workspace
  2. install_hash_script() → 写入 _file_hash.py 到沙箱

execute_script 前:
  3. _sync_to_sandbox() → 比对本地 hash vs 快照，增量 upload

execute_script 后:
  4. trigger_file_hash_scan() → 沙箱内执行 _file_hash.py
  5. 对比上次快照，找出变更文件 → 增量 download

close:
  6. _sync_from_sandbox() → 最终全量同步
```

`FILE_HASH_SCRIPT` 是内置到基类的 Python 脚本，扫描目录输出 JSON：

```json
[{"path": "output/result.csv", "hash": "a1b2c3...", "size": 1234}, ...]
```

local/docker 后端共享宿主文件系统，`install_hash_script` 和 `trigger_file_hash_scan` 保持默认 noop 即可。

### 安全校验

`LocalSandboxProvider.execute_script` 执行前调用 `full_safe_code_check(code)`（位于 `src/tools/safe_code_check.py`），两层校验：

1. **静态检查** — 字符串黑名单（`subprocess`/`os.system`/`__import__` 等）
2. **LLM 护栏** — 静态命中时交由 ADK LlmAgent 做语义复审，避免误杀

### WorkspaceManager

与后端无关的工作空间文件管理器，委托给底层 `SandboxProvider`：

| 方法 | 说明 |
|------|------|
| `list_tree(path, max_depth)` | 递归列出文件树（扁平化 `FileInfo` 列表） |
| `preview_file(rel_path, max_bytes)` | 预览文本文件内容（限 `.py`/`.json`/`.csv` 等） |
| `file_info(rel_path)` | 查询单文件信息 |
| `summary(path)` | 工作空间摘要：文件数/目录数/总大小 |

## 配置

沙箱配置独立在 `conf/config.conf` 的 `[claude_sandbox]` section 下。

命名规则：通用配置直接命名，平台特有配置加 `{plat}_` 前缀。

```ini
[claude_sandbox]
# 后端类型: local / docker / e2b
backend= local
# ── 通用配置（所有 provider 共享） ──
timeout= 120
max_output_len= 50000
memory_mb= 512
cpu_quota= 50000
# ── Docker 特有 ──
docker_image= python:3.12-slim
# ── E2B 特有 ──
e2b_api_key=
e2b_template= python-3.12
```

代码中通过 `SandboxConfig.from_conf()` 加载：

```python
from src.sandbox import SandboxConfig

config = SandboxConfig.from_conf()  # 读取 [claude_sandbox] section
```

| 配置项 | 范围 | 类型 | 默认值 | 说明 |
|--------|------|------|--------|------|
| `backend` | 通用 | str | `local` | 后端类型：`local` / `docker` / `e2b` |
| `timeout` | 通用 | int | `120` | 执行超时（秒），所有 provider 统一 |
| `max_output_len` | 通用 | int | `50000` | stdout/stderr 截断长度 |
| `memory_mb` | 通用 | int | `512` | 内存限制（MB） |
| `cpu_quota` | 通用 | int | `50000` | CPU 配额（微秒/周期） |
| `docker_image` | Docker | str | `python:3.12-slim` | Docker 镜像 |
| `e2b_api_key` | E2B | str | 空 | E2B API Key |
| `e2b_template` | E2B | str | `python-3.12` | E2B 沙箱模板 |

## 扩展新后端

1. 在 `providers/` 下新建模块，继承 `SandboxProvider` 并实现所有抽象方法
2. 如果是远程文件系统（非 bind-mount），覆写 `install_hash_script()` 和 `trigger_file_hash_scan()`
3. 在 `SandboxBackendType` 枚举中新增类型
4. 在 `factory.py` 的 `create_sandbox()` 中添加分支
5. 在 `providers/__init__.py` 中导出
