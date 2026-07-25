#!/usr/bin/env python3
"""
启动脚本
"""
import sys
sys.path.insert(0, ".")
import os

# # ============================================================================
# # 重要：在导入任何其他模块之前设置 ADK 环境变量
# # 启用 Progressive SSE Streaming 以修复 ThinkingConfig 模式下 function_call 丢失的问题
# # 问题描述：当使用 ThinkingConfig(include_thoughts=True) 时，流式响应中的 function_call 会在 StreamingResponseAggregator.close() 方法中丢失
# # 解决方案：启用 Progressive SSE Streaming 特性
# # ============================================================================
os.environ.setdefault("ADK_ENABLE_PROGRESSIVE_SSE_STREAMING", "true")
import uvicorn
import multiprocessing
import warnings
from conf import cnf
import platform
system = platform.system()

# Monkey-patch ADK 内部英文 prompt 为中文（必须在导入 agent/runner 之前）
import src.agents.adk_prompt_zh_patch  # noqa: F401

# 导入 FastAPI 应用实例，使其可以通过 avp_agent_service:app 访问
from src.app import app

import conf

app_str = "avp_agent_service:app"

# 设置 Google Cloud 认证环境变量
os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = "./conf/vertex_auth.json"
os.environ['GOOGLE_CLOUD_PROJECT'] = 'blueaitech'
os.environ['GOOGLE_CLOUD_LOCATION'] = 'global'
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"

# 配置日志
# logging.basicConfig(level=logging.INFO)
import logging
logger = logging.getLogger("avp_agent_service")

# 检查认证文件
if not os.path.exists(os.environ['GOOGLE_APPLICATION_CREDENTIALS']):
    logger.error(f"认证文件不存在: {os.environ['GOOGLE_APPLICATION_CREDENTIALS']}")
    sys.exit(1)

logger.info(f"Google Cloud 认证配置:")
logger.info(f"  GOOGLE_APPLICATION_CREDENTIALS: {os.environ['GOOGLE_APPLICATION_CREDENTIALS']}")
logger.info(f"  GOOGLE_CLOUD_PROJECT: {os.environ['GOOGLE_CLOUD_PROJECT']}")
logger.info(f"  VERTEX_AI_LOCATION: {os.environ['GOOGLE_CLOUD_LOCATION']}")


def __run():
    # 开始监控
    # svc_name = "avp_agent_service"  # 服务名称
    # monitor_port = cnf.service["monitor_port"]  # monitor监控用到的端口
    # pwd = os.getcwd()  # 服务当前运行路径
    # version = "__BUILD_VERSION__"  # 服务版本
    # 接入监控下面的一行代码必须有
    # monitor.start_with_version(svc_name, monitor_port, pwd, version)
    print(conf.conf_file)
    port = cnf.dict["service"]["port"]
    # 如果是windows系统或者develop模式，使用uvicorn启动
    if system == 'Windows' or system == 'Darwin':
        uvicorn.run(app_str, host="0.0.0.0", port=port, log_level="debug", reload=True)
    else:
        from gunicorn.app.wsgiapp import run
        #进程数
        workers = multiprocessing.cpu_count() * 2 + 1
        # os.system("gunicorn -w {} -b 0.0.0.0:{} ai_video_producer:app".format(workers, cnf.service["port"]))
        sys.argv = ["gunicorn", app_str, "--workers", str(workers), "--timeout", "300", "--worker-class", "uvicorn.workers.UvicornWorker", "--bind", f"0.0.0.0:{port}", "--keep-alive", "300"]
        run()
        # uvicorn.run(app_str, host="0.0.0.0", port=port, log_level="debug", reload=True)

if __name__ == "__main__":
    __run()
