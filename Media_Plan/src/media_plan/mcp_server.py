"""
MCP Server 启动配置
"""

import os
import sys


def get_mcp_server_config():
    """返回 MCP Server 的启动配置（供 ADK claude_agent 使用）"""
    server_script = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "mcp_server_impl.py"
    )
    return {
        "command": sys.executable,
        "args": [server_script],
        "env": {
            "PYTHONPATH": os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        }
    }


if __name__ == "__main__":
    import json
    config = get_mcp_server_config()
    print(json.dumps(config, indent=2))
