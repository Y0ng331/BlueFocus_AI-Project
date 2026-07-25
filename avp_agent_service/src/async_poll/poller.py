"""
AsyncTaskPoller — 后台异步任务轮询引擎。

架构：threading.Timer 定时扫描 DB → ThreadPoolExecutor 并行执行 poll →
      条件命中后复用 callback._run_inject_in_thread 唤醒 AI session。

多 worker 安全：
  - scheduler_lock（Redis NX）保证同一时刻只有一个 worker 扫描 DB
  - per-task lock 保证同一任务不被多个 worker 重复 poll
"""
import json
import logging
import os
import socket
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from typing import Optional

logger = logging.getLogger("avp_agent_service")

SCAN_INTERVAL = 10       # 扫描间隔（秒）
TASK_LOCK_TTL = 60       # 单任务锁 TTL（秒）
SCHEDULER_LOCK_TTL = 10  # 调度锁 TTL（秒），等于 SCAN_INTERVAL 确保一个周期只跑一次
MAX_BATCH = 50           # 单次扫描最多处理的任务数
POOL_WORKERS = 8         # 并行 poll 线程数
INLINE_RESPONSE_MAX = 2000  # 超过此字符数时将响应写入工作区文件


def _write_response_to_workspace(session_id: str, poll_id: str, data: dict) -> str | None:
    """将大型 API 响应写入 session 工作目录文件，返回绝对路径；失败返回 None。

    路径：{cc_session_dir}/{session_id}/.async_poll/{yyyymmdd_HHMMSS}_{poll_id[:8]}.json
    仅在 session 工作目录已存在时写入（不主动创建 session 目录）。
    """
    try:
        from src.common.path_util import get_cc_session_dir
        base = get_cc_session_dir()
        if not base:
            return None
        session_cwd = os.path.join(base, session_id)
        if not os.path.isdir(session_cwd):
            return None
        poll_dir = os.path.join(session_cwd, ".async_poll")
        os.makedirs(poll_dir, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        file_path = os.path.join(poll_dir, f"{ts}_{poll_id[:8]}.json")
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        logger.info(f"[AsyncPoller] 大响应已写入工作区: {file_path}")
        return file_path
    except Exception as e:
        logger.warning(f"[AsyncPoller] 写响应到工作区失败: {e}")
        return None


def _get_redis():
    try:
        from src.core.redis import redis_client
        return redis_client
    except Exception:
        return None


def _make_host_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class AsyncTaskPoller:
    """后台轮询引擎，在 FastAPI startup 时启动，shutdown 时停止。"""

    def __init__(self):
        self.host_id = _make_host_id()
        self._timer: Optional[threading.Timer] = None
        self._stopped = True
        self._pool = ThreadPoolExecutor(max_workers=POOL_WORKERS, thread_name_prefix="async_poll")

    def start(self) -> None:
        if not self._stopped:
            return
        self._stopped = False
        logger.info(f"[AsyncPoller] started on {self.host_id}")
        self._schedule_next()

    def stop(self) -> None:
        self._stopped = True
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._pool.shutdown(wait=False)
        logger.info("[AsyncPoller] stopped")

    def _schedule_next(self) -> None:
        if self._stopped:
            return
        self._timer = threading.Timer(SCAN_INTERVAL, self._scan_and_run)
        self._timer.daemon = True
        self._timer.start()

    # ── 扫描 ──

    def _scan_and_run(self) -> None:
        """主循环：抢调度锁 → 查 DB → 分发任务 → 重新调度。"""
        try:
            self._do_scan()
        except Exception as e:
            logger.error(f"[AsyncPoller] scan error: {e}", exc_info=True)
        finally:
            self._schedule_next()

    def _do_scan(self) -> None:
        redis = _get_redis()
        if not redis:
            return

        from src.core.redis_keys import RedisKey

        # 抢调度锁，多 worker 只有一个扫描
        lock_key = RedisKey.async_poll_scheduler()
        acquired = redis.set(lock_key, self.host_id, nx=True, ex=SCHEDULER_LOCK_TTL)
        if not acquired:
            return

        from src.sql.database import SessionLocal
        from src.sql.models import CcAsyncPoll
        from sqlalchemy import func

        now = datetime.now(timezone.utc)

        with SessionLocal() as db:
            # 统计当前轮询中的任务总数
            total_polling = db.query(func.count(CcAsyncPoll.id)).filter(
                CcAsyncPoll.status == "polling",
            ).scalar() or 0

            # 超时任务批量标记
            expired_rows = db.query(CcAsyncPoll).filter(
                CcAsyncPoll.status == "polling",
                CcAsyncPoll.expire_time <= now,
            ).all()
            expired_data = []
            for row in expired_rows:
                row.status = "timeout"
                row.complete_time = now
                expired_data.append({
                    "user_uid": row.user_uid,
                    "query_api_code": row.query_api_code,
                    "exec_api_code": row.exec_api_code,
                    "context_message": row.context_message,
                    "app_name": row.app_name,
                    "session_id": row.session_id,
                    "poll_count": row.poll_count,
                    "last_error": row.last_error,
                    "last_poll_result": row.last_poll_result,
                    "poll_id": row.poll_id,
                })
                logger.info(f"[AsyncPoller] task {row.poll_id} expired → timeout")
            if expired_rows:
                db.commit()

            # 查待轮询任务
            ready_rows = db.query(CcAsyncPoll).filter(
                CcAsyncPoll.status == "polling",
                CcAsyncPoll.next_poll_time <= now,
            ).order_by(CcAsyncPoll.next_poll_time).limit(MAX_BATCH).all()

            task_ids = [(row.id, row.poll_id) for row in ready_rows]

            # 汇总日志
            remaining = total_polling - len(expired_rows)
            if total_polling > 0 or expired_rows or task_ids:
                logger.info(
                    f"[AsyncPoller] scan: "
                    f"轮询中={total_polling}, 本轮到期超时={len(expired_rows)}, "
                    f"本轮待执行={len(task_ids)}, 剩余等待={remaining - len(task_ids)}"
                )

        # 为超时任务触发注入（DB session 已关闭）
        for td in expired_data:
            self._pool.submit(
                self._do_inject_terminal, td, td["poll_count"], td["last_error"], td["last_poll_result"],
            )

        # 在线程池中并行执行（DB session 已关闭，每个任务自开 session）
        for row_id, poll_id in task_ids:
            self._pool.submit(self._process_task, row_id, poll_id)

    # ── 单任务处理 ──

    def _process_task(self, row_id: int, poll_id: str) -> None:
        """执行一次 poll：抢锁 → query API → 评估条件 → 更新 DB。"""
        redis = _get_redis()
        if not redis:
            return

        from src.core.redis_keys import RedisKey

        # per-task 锁
        lock_key = RedisKey.async_poll_lock(poll_id)
        lock_val = f"{self.host_id}:{uuid.uuid4().hex[:8]}"
        acquired = redis.set(lock_key, lock_val, nx=True, ex=TASK_LOCK_TTL)
        if not acquired:
            return

        try:
            self._do_poll(row_id, poll_id)
        except Exception as e:
            logger.error(f"[AsyncPoller] process_task {poll_id} error: {e}", exc_info=True)
        finally:
            # 释放锁（best-effort，只删自己的）
            try:
                if redis.get(lock_key) == lock_val.encode():
                    redis.delete(lock_key)
            except Exception:
                pass

    def _do_poll(self, row_id: int, poll_id: str) -> None:
        from src.sql.database import SessionLocal
        from src.sql.models import CcAsyncPoll
        from src.tools.blue_api_client import call_api
        from src.sql.blue_api_repo import get_api_by_code
        from src.async_poll.condition import evaluate

        now = datetime.now(timezone.utc)

        # ── 阶段 1: 读取任务数据，立即释放 DB 连接 ──
        with SessionLocal() as db:
            row = db.query(CcAsyncPoll).filter(CcAsyncPoll.id == row_id).first()
            if not row or row.status != "polling":
                return
            # 提取所有需要的字段到局部变量，避免 detached instance 访问
            task_data = {
                "poll_id": poll_id,
                "user_uid": row.user_uid,
                "query_api_code": row.query_api_code,
                "query_params": row.query_params or {},
                "completion_config": row.completion_config or {},
                "poll_interval": row.poll_interval,
                "max_polls": row.max_polls,
                "poll_count": row.poll_count,
                "exec_api_code": row.exec_api_code,
                "exec_api_response": row.exec_api_response,
                "context_message": row.context_message,
                "app_name": row.app_name,
                "session_id": row.session_id,
            }

        # ── 阶段 2: 执行 HTTP 查询（不持有 DB 连接）──
        query_api_code = task_data["query_api_code"]
        api_config = get_api_by_code(query_api_code)
        if not api_config:
            with SessionLocal() as db:
                row = db.query(CcAsyncPoll).filter(CcAsyncPoll.id == row_id).first()
                if row:
                    row.status = "failed"
                    row.error_message = f"API '{query_api_code}' 未在注册表中找到"
                    row.end_time = datetime.now(timezone.utc)
                    db.commit()
            return
        try:
            result = call_api(
                api_config, task_data["user_uid"], task_data["query_params"],
            )
        except Exception as e:
            with SessionLocal() as db:
                row = db.query(CcAsyncPoll).filter(CcAsyncPoll.id == row_id).first()
                if row and row.status == "polling":
                    row.poll_count += 1
                    row.last_error = str(e)
                    row.next_poll_time = now + timedelta(seconds=task_data["poll_interval"])
                    db.commit()
            logger.warning(f"[AsyncPoller] {poll_id} query exception: {e}")
            return

        new_poll_count = task_data["poll_count"] + 1

        # ── 阶段 3: 评估结果 + 更新 DB ──
        # query API 返回 error
        if isinstance(result, dict) and "error" in result:
            with SessionLocal() as db:
                row = db.query(CcAsyncPoll).filter(CcAsyncPoll.id == row_id).first()
                if not row or row.status != "polling":
                    return
                row.poll_count = new_poll_count
                row.last_error = result["error"]
                row.last_poll_result = _truncate_json(result)
                if new_poll_count >= task_data["max_polls"]:
                    row.status = "failed"
                    row.complete_time = now
                    db.commit()
                    logger.info(
                        f"[AsyncPoller] {poll_id} max polls reached with errors → failed "
                        f"(api={task_data['query_api_code']}, polls={new_poll_count}, error={result['error'][:200]})"
                    )
                    self._do_inject_terminal(task_data, row.poll_count, row.last_error, row.last_poll_result)
                else:
                    row.next_poll_time = now + timedelta(seconds=task_data["poll_interval"])
                    db.commit()
            return

        # 评估完成条件
        matched, summary = evaluate(task_data["completion_config"], result)

        with SessionLocal() as db:
            row = db.query(CcAsyncPoll).filter(CcAsyncPoll.id == row_id).first()
            if not row or row.status != "polling":
                return
            row.poll_count = new_poll_count
            row.last_error = None
            row.last_poll_result = _truncate_json(result)

            if matched:
                row.status = "completed"
                row.complete_time = now
                db.commit()
                logger.info(
                    f"[AsyncPoller] {poll_id} condition matched: {summary} "
                    f"(api={task_data['query_api_code']}, polls={new_poll_count})"
                )
                self._do_inject_match(task_data, result, summary, new_poll_count)
                return

            if new_poll_count >= task_data["max_polls"]:
                row.status = "timeout"
                row.complete_time = now
                db.commit()
                logger.info(
                    f"[AsyncPoller] {poll_id} max polls reached → timeout "
                    f"(api={task_data['query_api_code']}, polls={new_poll_count})"
                )
                self._do_inject_terminal(task_data, new_poll_count, None, row.last_poll_result)
                return

            row.next_poll_time = now + timedelta(seconds=task_data["poll_interval"])
            db.commit()
            logger.debug(
                f"[AsyncPoller] {poll_id} poll #{new_poll_count} no match, "
                f"next at {row.next_poll_time.isoformat()} "
                f"(api={task_data['query_api_code']}, remaining={task_data['max_polls'] - new_poll_count})"
            )

    # ── 注入（直接使用已有数据，不重新读 DB）──

    def _do_inject_match(
        self, task_data: dict, response: dict, summary: str | None, poll_count: int,
    ) -> None:
        """条件命中 → 注入 session。"""
        response_json = json.dumps(response, ensure_ascii=False, default=str)
        if len(response_json) > INLINE_RESPONSE_MAX:
            file_path = _write_response_to_workspace(
                task_data["session_id"], task_data.get("poll_id", "unknown"), response,
            )
            response_str = (
                f"[响应数据较大，完整结果已写入工作区文件]\n请使用 Read 工具读取：{file_path}"
                if file_path
                else f"[响应过长已省略，请调用 {task_data['query_api_code']} 获取完整数据]"
            )
        else:
            response_str = response_json
        exec_resp_str = (
            json.dumps(task_data["exec_api_response"], ensure_ascii=False, default=str)
            if task_data.get("exec_api_response") else "无"
        )

        query = (
            f"[系统异步轮询通知]\n"
            f"- 触发 exec API: {task_data.get('exec_api_code') or '未知'}\n"
            f"- 查询 API: {task_data['query_api_code']}\n"
            f"- 轮询状态: 条件命中 ({summary})\n"
            f"- 轮询次数: {poll_count}\n"
            f"- 当时 exec 返回: {exec_resp_str}\n"
            f"- 最新查询响应: {response_str}\n"
            f"- AI 上下文: {task_data.get('context_message') or '无'}\n"
            f"请基于以上结果继续用户的工作流。"
        )

        self._inject(task_data["app_name"], task_data["session_id"], task_data["user_uid"], query)

    def _do_inject_terminal(
        self, task_data: dict, poll_count: int,
        last_error: str | None, last_poll_result: dict | None,
    ) -> None:
        """超时或失败 → 注入 session 通知 AI。"""
        last_result_str = (
            json.dumps(last_poll_result, ensure_ascii=False, default=str)[:2000]
            if last_poll_result else "无"
        )
        query_params_str = (
            json.dumps(task_data.get("query_params"), ensure_ascii=False, default=str)
            if task_data.get("query_params") else "无"
        )
        # 判断原因：有 last_error 且 poll_count 到上限 → 失败，否则 → 超时
        reason = "失败" if last_error else "超时"

        query = (
            f"[系统异步轮询通知]\n"
            f"- 触发 exec API: {task_data.get('exec_api_code') or '未知'}\n"
            f"- 查询 API: {task_data['query_api_code']}\n"
            f"- 查询参数: {query_params_str}\n"
            f"- 轮询状态: {reason}\n"
            f"- 轮询次数: {poll_count}\n"
            f"- 最后错误: {last_error or '无'}\n"
            f"- 最后查询响应: {last_result_str}\n"
            f"- AI 上下文: {task_data.get('context_message') or '无'}\n"
            f"请自行调用 {task_data['query_api_code']} 获取最新状态，"
            f"并根据结果继续用户的工作流或告知用户当前进展。"
        )

        self._inject(task_data["app_name"], task_data["session_id"], task_data["user_uid"], query)

    @staticmethod
    def _inject(app_name: str, session_id: str, user_uid: int, query: str) -> None:
        """复用现有 callback 注入链路。"""
        from src.actions.callback import _run_inject_in_thread
        logger.info(f"[AsyncPoller] injecting to session {session_id}")
        _run_inject_in_thread(app_name, session_id, user_uid, query)


def _truncate_json(obj: dict, max_len: int = 4096) -> dict:
    """截断过大的 JSON 再存 DB，避免膨胀。"""
    s = json.dumps(obj, ensure_ascii=False, default=str)
    if len(s) <= max_len:
        return obj
    return {"_truncated": True, "preview": s[:max_len]}


# 模块级单例
async_task_poller = AsyncTaskPoller()
