"""call_tool 运行时 — 沙箱子进程内的宿主工具调用桥梁。

===========================================================================
整体执行链路（代码是怎么跑起来的）
===========================================================================

  Claude AI
    │  调用 MCP 工具 run_python_script(script_path)
    ▼
  MCP Server (blue_api_mcp_server.py:run_script_tool)
    │  取出当前会话上下文 CCToolCallCtx（user_uid, project_id, session_cwd …）
    ▼
  do_run_script (blue_api_mcp_impl.py)
    │  构造 tool_dispatcher 闭包（内部绑定 user_uid / mix_project_id，脚本无法伪造身份）
    ▼
  execute_python_script (code_executor.py)
    │  创建 SandboxProvider（local / docker / e2b）, 绑定 session workdir
    ▼
  SandboxProvider.execute_script (local_provider.py / e2b_provider.py)
    │  1. safe_code_check — 静态黑名单 + LLM 语义审查
    │  2. 复制本文件 (call_tool_runtime.py) 到 rpc_dir
    │  3. 注入 preamble: sys.path + builtins.call_tool + os.chdir(workdir)
    │  4. 启动子进程执行用户脚本
    │  5. 宿主侧启动 watcher 协程，轮询 rpc_dir 下的 tool_request_*.json
    ▼
  子进程（本文件生效的位置）
    │  用户脚本 or 被 import 的模块调用 call_tool(...)
    │  → 写 tool_request_{uuid}.json → 轮询等待 tool_response_{uuid}.json
    ▼
  宿主 watcher (_handle_rpc_request / _poll_and_dispatch_rpc)
    │  读取 request → 调用 tool_dispatcher(tool_name, args) → 写回 response
    ▼
  tool_dispatcher 闭包 (blue_api_mcp_impl.py:do_run_script)
    │  统一走 _raw_exec_api → 心影后端 HTTP API
    ▼
  心影后端（Blue API）
    │  执行实际业务操作（创建项目、调用 LLM、生成视频等）
    ▼
  结果原路返回: Blue API → tool_dispatcher → JSON file → call_tool() 返回值

===========================================================================
心影接管位置
===========================================================================

  ┌─────────────────────────────────────────────────────────────────────┐
  │ 安全门禁层                                                         │
  │  • safe_code_check          — 静态 + LLM 双重审查用户脚本安全性     │
  │  • preamble os.chdir        — 锁定工作目录，防止路径越权            │
  │  • tool_dispatcher 闭包      — 身份信息由宿主注入，脚本无法伪造     │
  │    位置: blue_api_mcp_impl.py:do_run_script                        │
  ├─────────────────────────────────────────────────────────────────────┤
  │ 文件 RPC 通信层（本文件）                                           │
  │  • 子进程写 tool_request → 宿主读取并分发 → 写 tool_response        │
  │  • 通信目录: 环境变量 _CODE_EXEC_WORKDIR 指向的 rpc_dir             │
  │  • local: rpc_dir = /tmp/code_exec_xxx/  (tempfile.mkdtemp)        │
  │  • e2b:   rpc_dir = {workspace}/_rpc/    (远程沙箱内)              │
  │    位置: 本文件 call_tool() + local_provider._handle_rpc_request    │
  ├─────────────────────────────────────────────────────────────────────┤
  │ 业务路由层                                                         │
  │  • tool_dispatcher 将所有调用统一转发到 _raw_exec_api               │
  │  • _raw_exec_api 通过 HTTP 调用心影后端 Blue API                   │
  │  • 支持两种调用形式:                                                │
  │      call_tool("blue_exec_api", api_code="xxx", body={...})        │
  │      call_tool("xxx", body={...})    ← api_code 简写               │
  │    位置: blue_api_mcp_impl.py:_raw_exec_api                        │
  └─────────────────────────────────────────────────────────────────────┘

===========================================================================
注入机制
===========================================================================

本文件在脚本执行前被复制到 rpc_dir，通过 preamble 注入:

  import sys, os, builtins
  sys.path.insert(0, os.environ["_CODE_EXEC_WORKDIR"])  # rpc_dir
  from call_tool_runtime import call_tool
  builtins.call_tool = call_tool   # 注册为内建函数
  os.chdir(workdir)                # 锁定工作目录

因此:
  - 主脚本可直接调用 call_tool()（builtins 注入，无需 import）
  - 被 import 的子模块也可直接调用（builtins 全局生效）
  - 也可显式 ``from call_tool_runtime import call_tool``（sys.path 已包含 rpc_dir）

===========================================================================
关键文件索引
===========================================================================

  本文件              src/sandbox/call_tool_runtime.py     子进程侧 call_tool 实现
  preamble 构建       src/sandbox/providers/local_provider.py:_build_preamble
  Local 沙箱执行      src/sandbox/providers/local_provider.py:LocalSandboxProvider
  E2B 沙箱执行        src/sandbox/providers/e2b_provider.py:E2BSandboxProvider
  RPC 请求处理(local) src/sandbox/providers/local_provider.py:_handle_rpc_request
  RPC 请求处理(e2b)   src/sandbox/providers/e2b_provider.py:_poll_and_dispatch_rpc
  执行门面            src/tools/code_executor.py:execute_python_script
  MCP 工具注册        src/tools/blue_api_mcp_server.py:run_script_tool
  dispatcher 构建     src/tools/blue_api_mcp_impl.py:do_run_script
  Blue API 调用       src/tools/blue_api_mcp_impl.py:_raw_exec_api
  安全校验            src/tools/safe_code_check.py:full_safe_code_check
"""
import json as _json
import uuid as _uuid
import time as _time
import os as _os

# RPC 通信目录 — 由宿主通过环境变量注入，指向隔离的临时目录（非用户工作目录）。
# 在 import 时读取并固定，后续脚本修改此环境变量不会影响已创建的 call_tool 实例。
_WORKDIR = _os.environ.get("_CODE_EXEC_WORKDIR", ".")


def call_tool(tool_name, **kwargs):
    """调用宿主注册的工具（仅支持执行类 API）。

    通信机制: 文件 RPC
      1. 本函数写入 tool_request_{uuid}.json 到 rpc_dir（原子写: .tmp → rename）
      2. 宿主 watcher 协程检测到请求文件，调用 tool_dispatcher 执行
      3. 宿主写回 tool_response_{uuid}.json（同样原子写）
      4. 本函数轮询检测到响应文件，解析并返回结果

    用法:
      # 完整形式
      call_tool("blue_exec_api", api_code="get_project_info", body={"project_id": "xxx"})

      # 简写形式 — tool_name 直接作为 api_code
      call_tool("get_project_info", body={"project_id": "xxx"})

      # 调用 LLM
      call_tool("llm_chat", body={"messages": [{"role": "user", "content": "你好"}]})

    注意:
      - 仅支持执行类 API（写操作），查询类 API 不可用
      - 身份信息（user_uid, mix_project_id）由宿主自动注入，脚本无法伪造
      - 超时 120 秒，超时后抛出 TimeoutError
      - 工具调用是串行的（一次只能等待一个响应）
    """
    task_id = _uuid.uuid4().hex
    req = {"task_id": task_id, "tool_name": tool_name, "args": kwargs}
    req_path = _os.path.join(_WORKDIR, f"tool_request_{task_id}.json")
    resp_path = _os.path.join(_WORKDIR, f"tool_response_{task_id}.json")
    # 原子写入请求文件（先写 .tmp 再 rename，防止宿主读到半写文件）
    tmp = req_path + ".tmp"
    with open(tmp, "w") as _f:
        _json.dump(req, _f, ensure_ascii=False)
    _os.rename(tmp, req_path)
    # 轮询等待宿主写回响应（50ms 间隔，120s 超时）
    _deadline = _time.monotonic() + 120
    while _time.monotonic() < _deadline:
        if _os.path.exists(resp_path):
            for _retry in range(3):
                try:
                    with open(resp_path) as _f:
                        resp = _json.load(_f)
                    break
                except _json.JSONDecodeError:
                    _time.sleep(0.05)
            else:
                _os.remove(resp_path)
                raise RuntimeError(f"call_tool({tool_name}): response JSON decode failed")
            _os.remove(resp_path)
            if resp.get("success"):
                return resp["result"]
            raise RuntimeError(resp.get("error", f"call_tool({tool_name}) failed"))
        _time.sleep(0.05)
    raise TimeoutError(f"call_tool({tool_name}) timed out (120s)")
