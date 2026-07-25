import logging
import requests
from typing import Dict, Any, List, Optional

from conf import cnf
from src.utils.auth import get_blue_api_auth
from src.sql.blue_api_repo import get_api_by_code

logger = logging.getLogger("avp_agent_service")
logger.info("Blue API Tool module loaded...")


def _inject_auth(headers: Dict[str, str], data: Dict[str, Any], api_config: Dict[str, Any]) -> None:
    """按 auth_config JSON 注入认证信息到 headers / body / query。

    auth_config 格式: [{"inject":"header","key":"Authorization","value":"Bearer xxx"}, ...]
    也兼容单个 dict 简写。null / 空 → 不注入（走内部鉴权 get_auth）。
    """
    auth_config = api_config.get("auth_config")
    if not auth_config:
        return
    if isinstance(auth_config, dict):
        auth_config = [auth_config]
    for rule in auth_config:
        inject = rule.get("inject", "header")
        key = rule.get("key", "")
        value = rule.get("value", "")
        if not key:
            continue
        if inject == "header":
            headers[key] = value
        elif inject in ("body", "query"):
            data[key] = value


def _extract_response(api_config: Dict[str, Any], response: requests.Response) -> Dict[str, Any]:
    """统一解析响应：internal 检查 code==0，external 按 response_data_path 提取。"""
    try:
        result = response.json()
    except Exception:
        return {"error": f"API {api_config['api_code']} 响应非 JSON: {response.text[:500]}"}

    source = api_config.get("api_source", "internal")

    if source == "internal":
        if result.get("code") != 0:
            return {"error": f"API {api_config['api_code']} error: {result.get('message')}"}
        return result

    # external: 按 response_data_path 提取，或直接返回整个 body
    path = api_config.get("response_data_path")
    if path:
        data = result
        for key in path.split("."):
            if isinstance(data, dict):
                data = data.get(key)
            else:
                break
        return {"code": 0, "data": data}
    return {"code": 0, "data": result}


def call_api(api_config: Dict[str, Any], user_uid: int, data: Dict[str, Any],
             extra_headers: Optional[Dict[str, str]] = None,
             callback_params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    source = api_config.get("api_source", "internal")
    timeout = api_config.get("timeout", 60)
    method = api_config["http_method"].upper()

    if source == "internal":
        url = f"{cnf.dict['avp']['end_point']}{api_config['api_path']}"
        auth = get_blue_api_auth(user_uid)
        if not auth:
            return {"error": f"API {api_config['api_code']}: 用户 {user_uid} token 已过期，无法调用"}
        headers = {
            "Authorization": auth,
            "Content-Type": "application/json",
        }
    else:
        base = (api_config.get("base_url") or "").rstrip("/")
        url = f"{base}{api_config['api_path']}"
        headers = {"Content-Type": "application/json"}
        _inject_auth(headers, data, api_config)

    if extra_headers:
        headers.update(extra_headers)

    # 回调参数注入到 data（body/query 模式）
    if callback_params:
        data.update(callback_params)

    # 路径参数替换：/path/{key}/sub → /path/value/sub
    for key in list(data.keys()):
        placeholder = f"{{{key}}}"
        if placeholder in url:
            url = url.replace(placeholder, str(data.pop(key)))

    if method == "GET":
        response = requests.get(url, params=data, headers=headers, timeout=timeout)
    elif method == "POST":
        response = requests.post(url, json=data, headers=headers, timeout=timeout)
    elif source == "internal" and method == "PUT":
        response = requests.put(url, json=data, headers=headers, timeout=timeout)
    elif source == "internal" and method == "DELETE":
        response = requests.delete(url, json=data, headers=headers, timeout=timeout)
    else:
        supported = "GET/POST" if source == "external" else "GET/POST/PUT/DELETE"
        return {"error": f"API {api_config['api_code']}: {source} 仅支持 {supported}，当前 {method}"}

    logger.info(
        f"blue_api [{api_config['api_code']}] {source} {method} {url}, "
        f"data={data}, headers={{{', '.join(f'{k}: ***' if k.lower() in ('authorization', 'secret', 'appid') else f'{k}: {v}' for k, v in headers.items())}}}, "
        f"status={response.status_code}"
    )

    if response.status_code != 200:
        return {"error": f"API {api_config['api_code']} HTTP {response.status_code}: {response.text[:500]}"}

    return _extract_response(api_config, response)




def blue_exec_api(user_uid: int, api_code: str, body: Dict[str, Any],
                  mix_project_id: Optional[int] = None,
                  extra_headers: Optional[Dict[str, str]] = None,
                  callback_params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    工具名称: blue_exec_api
    功能描述: 通用执行接口。根据 api_code 从 API 注册表获取接口配置，自动完成鉴权并执行创建、更新、删除等操作。
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        api_code (str): API唯一编码，标识要调用的具体执行接口。例如："export_to_final_video"
        body (dict): 请求体参数，键值对形式，具体字段根据 api_code 对应的接口而定。例如：{"mix_project_id": 9065, "candidate_list": [1, 2]}
        mix_project_id (int): 混剪工程ID，用于操作追踪，可选。例如：9065
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {},
            "ext_data": {
                "operation": "update",
                "mix_project_id": 9065
            }
        }
    """
    try:
        api_config = get_api_by_code(api_code)
        if not api_config:
            return {"error": f"API not found: {api_code}"}

        result = call_api(api_config, user_uid, body,
                           extra_headers=extra_headers,
                           callback_params=callback_params)


        return result
    except Exception as e:
        return {"error": f"blue_exec_api [{api_code}] error: {e}"}
