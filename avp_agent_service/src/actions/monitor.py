"""
监控 API 路由 — 暴露 Claude SDK 调用的实时指标。
"""
import logging
from fastapi import APIRouter

from src.actions.base import BaseResponse, RespCode, RespStatus
from src.monitor import claude_monitor, ClaudeMonitor

logger = logging.getLogger("avp_agent_service")

router = APIRouter()


class MonitorDataResponse(BaseResponse):
    data: dict = {}


@router.get("/claude/instances", response_model=MonitorDataResponse)
async def get_claude_instances():
    """列出所有活跃实例及各自指标，按 hostname 聚合。"""
    try:
        instances = ClaudeMonitor.get_all_instances()
        result = ClaudeMonitor.aggregate_instances(instances)
        result["instances"] = instances
        return MonitorDataResponse(
            code=RespCode.SUCCESS,
            status=RespStatus.SUCCESS,
            data=result,
        )
    except Exception as e:
        logger.error(f"[Monitor] 查询实例失败: {e}", exc_info=True)
        return MonitorDataResponse(
            code=RespCode.FAIL,
            status=RespStatus.FAIL,
            message=f"查询失败: {str(e)}",
        )


@router.get("/claude/errors", response_model=MonitorDataResponse)
async def get_claude_errors():
    """汇总所有实例最近的错误记录。"""
    try:
        instances = ClaudeMonitor.get_all_instances()
        all_errors = []
        for inst in instances:
            host_id = inst.get("host_id", "unknown")
            for err in inst.get("recent_errors", []):
                err["host_id"] = host_id
                all_errors.append(err)
        # 按时间倒序
        all_errors.sort(key=lambda x: x.get("time", ""), reverse=True)
        return MonitorDataResponse(
            code=RespCode.SUCCESS,
            status=RespStatus.SUCCESS,
            data={"errors": all_errors, "total": len(all_errors)},
        )
    except Exception as e:
        logger.error(f"[Monitor] 查询错误记录失败: {e}", exc_info=True)
        return MonitorDataResponse(
            code=RespCode.FAIL,
            status=RespStatus.FAIL,
            message=f"查询失败: {str(e)}",
        )


@router.get("/claude/health", response_model=MonitorDataResponse)
async def get_claude_health():
    """当前实例健康检查（直接读内存，不经过 Redis）。"""
    try:
        snap = claude_monitor.snapshot()
        status = "healthy"
        if snap["error_rate"] > 0.5:
            status = "degraded"
        if snap["error_rate"] > 0.8:
            status = "unhealthy"
        snap["status"] = status
        return MonitorDataResponse(
            code=RespCode.SUCCESS,
            status=RespStatus.SUCCESS,
            data=snap,
        )
    except Exception as e:
        logger.error(f"[Monitor] 健康检查失败: {e}", exc_info=True)
        return MonitorDataResponse(
            code=RespCode.FAIL,
            status=RespStatus.FAIL,
            message=f"健康检查失败: {str(e)}",
        )
