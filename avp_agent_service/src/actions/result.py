from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse
import asyncio
from src.core.redis import redis_client
from src.core.redis_keys import RedisKey

router = APIRouter()


async def read_redis_stream(session_id: str):
    key = RedisKey.adk_stream_response(session_id)
    message_id = 0
    retries = 0
    max_retries = 3 * 60
    while retries < max_retries:
        result = redis_client.xread({key: message_id}, count=50)
        if not result:
            # No data, sleep for 1 second and increment retries
            await asyncio.sleep(1)
            retries += 1
            continue
        stream, messages = result[0]
        # print("Stream:", stream)
        for message_id, fields in messages:
            # print("Message ID:", message_id)
            if fields.get("end"):
                yield {
                    "event": "end",
                    "id": message_id,
                    "retry": 15000,
                    "data": "end",
                }
                return
            yield {
                "event": fields.get("event", "message"),
                "id": message_id,
                "retry": 15000,
                "data": fields["value"],
            }
        retries = 0


# 由 session_id 查询任务执行状态
@router.get("/", name="查询session的流式结果", description="通过session_id查询流式结果")
async def query_execute_stream_result(session_id: str):
    return EventSourceResponse(read_redis_stream(session_id))
