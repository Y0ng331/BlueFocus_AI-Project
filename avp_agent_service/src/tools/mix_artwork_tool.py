import logging
import requests
from typing import Dict, Any, List
logger = logging.getLogger("avp_agent_service")
logger.info("Mix Project Tool module loaded...")
from conf import cnf

from src.utils.auth import get_auth
from google.adk.tools.tool_context import ToolContext
from .get_capital_tool import OP_QUERY, OP_UPDATE, OP_CREATE, OP_DELETE

def preview_mix_artwork(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: preview_mix_artwork
    功能描述: 预览混剪工程的备片，导出或者生成成片之前需要先预览
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {
        "code": 0,
        "status": "success",
        "message": "candidates are all the latest and do not need to be regenerated",
        "data": {
            "mix_project_id": 9065, # 混剪工程ID
        }
    }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/preview"
        headers = {
            "Authorization": auth,
        }
        params = {
            "mix_project_id": mix_project_id,
        }
        response = requests.get(url, params=params, headers=headers, timeout=10)
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error previewing mix artwork: {result.get('message')}"}
            else:
                return result
        else:
            return {"error": f"Error previewing mix artwork: {response.text}"}
    except Exception as e:
        return {"error": f"Error previewing mix artwork: {e}"}


def get_candidate_list(mix_project_id: int, user_uid: int) -> Dict[str, Any]:
    """
    工具名称: get_candidate_list
    功能描述: 获取混剪工程的备片列表
    请求参数:
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
    返回值样例:
        {
            "code": int,
            "status": str,
            "message": str,
            "data": {
                "candidate_list": List[int]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/candidate/list"
        headers = {
            "Authorization": auth,
        }
        params = {
            "mix_project_id": mix_project_id,
            "page_index": 1,
            "page_size": 9999,
        }
        response = requests.get(url, params=params, headers=headers, timeout=10)
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error getting candidate list: {result.get('message')}"}
            else:
                items = result.get("data", {}).get("items", [])
                candidate_ids = [item.get("candidate_id") for item in items if "candidate_id" in item]
                return {
                    "code": 0,
                    "status": "success",
                    "message": result.get("message", ""),
                    "data": {
                        "candidate_list": candidate_ids
                    }
                }
        else:
            return {"error": f"Error getting candidate list: {response.text}"}
    except Exception as e:
        return {"error": f"Error getting candidate list: {e}"}


def export_to_final_video(project_id: str, user_uid: int, mix_project_id: int, candidate_list: List[int], name: str) -> Dict[str, Any]:
    """
    工具名称: export_to_final_video
    功能描述: 导出混剪工程的备片到成片
    请求参数:
        project_id (str): 项目唯一标识符，必须为字符串。例如："12345"
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        candidate_list: 备片列表，必须为list。例如：[10001, 10002]
        name: 成片名称，必须为字符串，可以不传，不传为默认原素材命名
    返回值:
        {
            "code": 0,
            "status": "success",
            "message": "1 artworks on the way!",
            "data": {
                "mix_project_id": 9065, # 混剪工程ID
                "candidates": [
                    {
                        "mix_artwork_candidate_id": 40766, # 备片ID
                        "mix_artwork_id": 18197, # 成片ID，返回给用户
                        "task_id": 197548, # 任务ID，返回给用户
                        "task_status": "NEW", # 任务状态
                        "task_type": "TASK_MIX_ARTWORK_EXPORT", # 任务类型
                        "task_name": "混剪视频压制任务 2025-11-07 18:53:05.380042+08:00", # 任务名称
                        "subtask_id": 37610, # 子任务ID
                        "choice": true # 是否选择
                    }
                ],
                "dir_info_list": [
                    {
                        "dir_id": 0,
                        "dir_name": "视频成片"
                    }
                ]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mix-artwork/save"
        headers = {
            "Authorization": auth,
        }

        name_source = "custom" if name else "material"
        body = {
            "mix_project_id": mix_project_id,
            "candidate_list": candidate_list,
            "name": name,
            "dir_id": 0,
            "named_source": name_source,
            "project_id": project_id,
        }

        response = requests.post(url, json=body, headers=headers, timeout=10)
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error exporting mix artwork: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error exporting mix artwork: {response.text}"}
    except Exception as e:
        return {"error": f"Error exporting mix artwork: {e}"}
    

def export_to_capcut(project_id: str, user_uid: int, mix_project_id: int, candidate_list: List[int], capcut_draft_root: str, capcut_draft_name: str, tool_context: ToolContext) -> Dict[str, Any]:
    """
    工具名称: export_to_capcut
    功能描述: 导出混剪工程的备片到capcut剪映草稿
    请求参数:
        project_id (str): 项目唯一标识符，必须为字符串。例如："12345"
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        candidate_list: 备片列表，必须为list。例如：[10001, 10002]
        capcut_draft_root: capcut剪映草稿目录，必须为字符串。例如："aaa"
        capcut_draft_name: capcut剪映草稿名称，必须为字符串。例如："bbb"，可以为空
    返回值:
        {
            "code":0,
            "status":"success",
            "message":"任务创建成功！",
            "data":
            {
            "created_count":1 # 创建的草稿数量
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/capcut_export/add_task"
        headers = {
            "Authorization": auth,
        }

        name_source = "custom" if capcut_draft_name else "material"

        body = {
            "mix_project_id": mix_project_id,
            "candidate_list": candidate_list,
            "capcut_draft_root": capcut_draft_root,
            "capcut_draft_name": capcut_draft_name,
            "named_source": name_source,
            "project_id": project_id,
        }

        response = requests.post(url, json=body, headers=headers, timeout=10)
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error exporting capcut artwork: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }           
                return result
        else:
            return {"error": f"Error exporting capcut artwork: {response.text}"}
    except Exception as e:
        return {"error": f"Error exporting capcut artwork: {e}"}