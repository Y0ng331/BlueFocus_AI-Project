import logging
from re import DEBUG
import requests
import asyncio
import jwt
from typing import Dict, Any, List
logger = logging.getLogger("avp_agent_service")
logger.info("Mix Project Tool module loaded...")
from conf import cnf
from datetime import datetime, timedelta
from google.adk.tools.tool_context import ToolContext
from src.core.redis import redis_client
from src.utils.auth import get_auth  # noqa: F401 — re-export for backward compat
from .get_capital_tool import OP_QUERY, OP_UPDATE, OP_CREATE, OP_DELETE

#
# 混剪工程-本地音频
#
def parse_global_audio(user_uid: int, project_id: str, material_id: int) -> Dict[str, Any]:
    """
    工具名称: parse_global_audio
    功能描述: 解析本地音频素材id，获取音频信息
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        material_id (int): 素材id，必须为整数。例如：71108
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"local_audio": {"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0.0, "volume": 100, "duration": 239.34848, "duration_time": 0.0, "duration_type": "default", "vlc_id": "v02807g10004d28ur2iljht1nmd4qmbg"}}}
    """
    try:
        auth = get_auth(user_uid)
        cnf_endpoint = cnf.dict['avp']['end_point']
        parse_url = f"{cnf_endpoint}/api/materials/parse"
        parse_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        parse_body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "local_audio"
        }
        parse_resp = requests.post(parse_url, json=parse_body, headers=parse_headers, timeout=10)
        logger.info(f"Tool parse_global_audio, material parse url: '{parse_url}', body: '{parse_body}', headers: '{parse_headers}', response: '{parse_resp.text}'")
        if parse_resp.status_code != 200:
            return {"error": f"Error parsing material: {parse_resp.text}"}
        parse_result = parse_resp.json()
        if not parse_result.get("code") == 0:
            return {"error": f"Error parsing material: {parse_result.get('message')}"}
        audio_obj = parse_result.get("data", {}).get("local_audio")
        if not audio_obj:
            return {"error": "No audio data found for the material"}
        return audio_obj
    except Exception as e:
        return {"error": f"Error parsing local audio: {str(e)}"}

#
# 混剪工程-删除全局音频
#
def delete_global_audio(user_uid: int, mix_project_id: int, mix_project_config_id: int, global_audio_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    工具名称: delete_global_audio
    功能描述: 删除全局音频
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        global_audio_config (dict): 全局音频配置，必须为dict。例如：{"main_audio_config": {"tts": {"voice_id": "", "voice_label": "", "volume": 1, "speed": 1, "start_time": 0, "user_input": "", "url": "", "tts_id": 0, "audio_len": 0, "__isAll": false, "sync_mouth_range": [], "lip_sync_model_name": "v-3.0", "is_sync_caption": false}, "local_audio": {"material_id": 71117, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Pew Pew！.MP3", "material_name": "Pew Pew！.MP3", "start_time": 0, "volume": 100, "duration": 33.88100051879883, "duration_time": 0, "duration_type": "default", "vlc_id": "v02807g10004d3st6qqljht0do7dsmlg"}, "local_audio_config": [], "audio_type": "local_audio", "range": {"range_type": "custom", "start_time": 0, "end_time": 10}, "original_type": {"header": true, "main_content": false, "footer": true}}}
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "global_audio_config": {
            "main_audio_config": { 
                "tts": {
                    "voice_id": "", # 音频id or 语音id
                    "voice_label": "", # 语音标签
                    "volume": 1, # 音量
                    "speed": 1, # 语速
                    "start_time": 0, # 开始时间
                    "user_input": "", # 用户输入的文案内容
                    "url": "", # 音频url
                    "tts_id": 0, # tts id
                    "audio_len": 0, # 音频时长
                    "sync_mouth_range": [], # 同步嘴型范围
                    "lip_sync_model_name": "v-3.0", # 唇形同步模型名称
                    "is_sync_caption": false # 是否同步字幕
                }
            },
            "local_audio": {
            },
            "local_audio_config": [],
            "audio_type": "local_audio", # 音频类型，要么是"local_audio"，要么是"tts", "local_audio"表示本地音频，"tts"表示使用tts音频，local_audio和tts只能二选一，要么不传
            "range": {
                "range_type": "custom", # 范围类型，要么是"custom"，要么是"default"，"custom"表示自定义范围，"default"表示默认范围
                "start_time": 0, # 开始时间
                "end_time": 10
            },
            "original_type": {
                "header": true, # 分镜视频片头原声 true表示开启，false表示关闭
                "main_content": false, # 分镜视频正片原声 true表示开启，false表示关闭，默认关闭
                "footer": true, # 分镜视频片尾原声 true表示开启，false表示关闭
            }
        }
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        delete_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        global_audio_config["local_audio"] = {}
        global_audio_config["audio_type"] = "tts"

        delete_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "global_audio_config": global_audio_config
        }
        delete_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        delete_resp = requests.post(delete_url, json=delete_body, headers=delete_headers, timeout=10)
        logger.info(f"Tool delete_global_audio, url: '{delete_url}', body: '{delete_body}', headers: '{delete_headers}', response: '{delete_resp.text}'")
        if delete_resp.status_code != 200:
            return {"error": f"Error deleting global audio: {delete_resp.text}"}
        delete_result = delete_resp.json()
        if not delete_result.get("code") == 0:
            return {"error": f"Error deleting global audio: {delete_result.get('message')}"}
        delete_result = delete_result or {}
        delete_result["ext_data"] = {
            "operation": OP_UPDATE,
            "mix_project_id": mix_project_id,
        }
        return delete_result
    except Exception as e:
        return {"error": f"Error deleting global audio: {str(e)}"}

#
# 混剪工程-上传本地音频
#
def update_global_audio_config(user_uid: int, mix_project_id: int, mix_project_config_id: int, global_audio_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    工具名称: update_global_audio_config
    功能描述: 更新本地音频素材id，获取音频信息，也能用于更新全局tts音频
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        global_audio_config (dict): 全局音频配置，必须为dict。例如：{"main_audio_config": {"tts": {"voice_id": "", "voice_label": "", "volume": 1, "speed": 1, "start_time": 0, "user_input": "", "url": "", "tts_id": 0, "audio_len": 0, "__isAll": false, "sync_mouth_range": [], "lip_sync_model_name": "v-3.0", "is_sync_caption": false}, "local_audio": {"material_id": 71117, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Pew Pew！.MP3", "material_name": "Pew Pew！.MP3", "start_time": 0, "volume": 100, "duration": 33.88100051879883, "duration_time": 0, "duration_type": "default", "vlc_id": "v02807g10004d3st6qqljht0do7dsmlg"}, "local_audio_config": [], "audio_type": "local_audio", "range": {"range_type": "custom", "start_time": 0, "end_time": 10}, "original_type": {"header": true, "main_content": false, "footer": true}}}
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "global_audio_config": {
            "main_audio_config": { 
                "tts": {
                    "voice_id": "", # 音频id or 语音id
                    "voice_label": "", # 语音标签
                    "volume": 1, # 音量
                    "speed": 1, # 语速
                    "start_time": 0, # 开始时间
                    "user_input": "", # 用户输入的文案内容
                    "url": "", # 音频url
                    "tts_id": 0, # tts id
                    "audio_len": 0, # 音频时长
                    "sync_mouth_range": [], # 同步嘴型范围
                    "lip_sync_model_name": "v-3.0", # 唇形同步模型名称
                    "is_sync_caption": false # 是否同步字幕
                }
            },
            "local_audio": {
                "material_id": 71117, # 素材id
                "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Pew Pew！.MP3", # 素材url
                "material_name": "Pew Pew！.MP3", # 素材名称
                "start_time": 0, # 开始时间
                "volume": 100, # 音量
                "duration": 33.88100051879883, # 时长
                "duration_time": 0, # 时长时间
                "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
                "vlc_id": "v02807g10004d3st6qqljht0do7dsmlg", # vlc id
            },
            "local_audio_config": [],
            "audio_type": "local_audio", # 音频类型，要么是"local_audio"，要么是"tts", "local_audio"表示本地音频，"tts"表示使用tts音频，local_audio和tts只能二选一，要么不传
            "range": {
                "range_type": "custom", # 范围类型，要么是"custom"，要么是"default"，"custom"表示自定义范围，"default"表示默认范围
                "start_time": 0, # 开始时间
                "end_time": 10
            },
            "original_type": {
                "header": true, # 分镜视频片头原声 true表示开启，false表示关闭
                "main_content": false, # 分镜视频正片原声 true表示开启，false表示关闭，默认关闭
                "footer": true, # 分镜视频片尾原声 true表示开启，false表示关闭
            }
        }
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        # if not global_audio_config:
        #     return {"error": "Global audio config is required"}
        # if not local_audio:
        #     return {"error": "Local audio is required"}
        # global_audio_config["local_audio"] = local_audio
        # global_audio_config["audio_type"] = "local_audio"

        update_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        update_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        update_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "global_audio_config": global_audio_config
        }
        update_resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
        logger.info(f"Tool update_global_audio_config, url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{update_resp.text}'")
        if update_resp.status_code != 200:
            return {"error": f"Error updating local audio: {update_resp.text}"}
        update_result = update_resp.json()
        if not update_result.get("code") == 0:
            return {"error": f"Error updating local audio: {update_result.get('message')}"}
        update_result = update_result or {}
        update_result["ext_data"] = {
            "operation": OP_UPDATE,
            "mix_project_id": mix_project_id,
        }
        return update_result
    except Exception as e:
        return {"error": f"Error updating local audio: {str(e)}"}

#
# 混剪工程-查询全局音频
#
def query_global_audio_config(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_global_audio_config
    功能描述: 查询视频混剪工程的全局音频配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "global_audio_config": {
            "main_audio_config": { 
                "tts": {
                    "voice_id": "", # 音频id or 语音id
                    "voice_label": "", # 语音标签
                    "volume": 1, # 音量
                    "speed": 1, # 语速
                    "start_time": 0, # 开始时间
                    "user_input": "", # 用户输入的文案内容
                    "url": "", # 音频url
                    "tts_id": 0, # tts id
                    "audio_len": 0, # 音频时长
                    "sync_mouth_range": [], # 同步嘴型范围
                    "lip_sync_model_name": "v-3.0", # 唇形同步模型名称
                    "is_sync_caption": false # 是否同步字幕
                }
            },
            "local_audio": {
                "material_id": 71117, # 素材id
                "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Pew Pew！.MP3", # 素材url
                "material_name": "Pew Pew！.MP3", # 素材名称
                "start_time": 0, # 开始时间
                "volume": 100, # 音量
                "duration": 33.88100051879883, # 时长
                "duration_time": 0, # 时长时间
                "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
                "vlc_id": "v02807g10004d3st6qqljht0do7dsmlg", # vlc id
            },
            "local_audio_config": [],
            "audio_type": "local_audio", # 音频类型，要么是"local_audio"，要么是"tts", "local_audio"表示本地音频
            "range": {
                "range_type": "custom", # 范围类型，要么是"custom"，要么是"default"，"custom"表示自定义范围，"default"表示默认范围
                "start_time": 0, # 开始时间
                "end_time": 10
            },
            "original_type": {
                "header": true, # 分镜视频片头原声 true表示开启，false表示关闭
                "main_content": false, # 分镜视频正片原声 true表示开启，false表示关闭，默认关闭
                "footer": true, # 分镜视频片尾原声 true表示开启，false表示关闭
            }
        }
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_audio_config, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying global audio: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying global audio: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying global audio: {e}"}

#
# 混剪工程-全局贴纸
#
def query_global_sticker(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_global_sticker
    功能描述: 查询视频混剪工程的全局贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "sticker": [
        {
            "material_id": 71108, # 素材id
            "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif",
            "material_name": "cta.gif", # 素材名称
            "start_time": 0.0, # 开始时间
            "duration": 0.0, # 时长
            "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
            "x": 140.0, # x坐标
            "y": 0.0, # y坐标
            "w": 800.0, # 宽度
            "h": 600.0, # 高度
            "r": 0.0, # 旋转角度
            "keywordSearch": ""
        }
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_sticker, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying global sticker: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying global sticker: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying global sticker: {e}"}

def parse_global_sticker(user_uid: int, project_id: str, material_id: int, position: str) -> Dict[str, Any]:
    """
    工具名称: parse_global_sticker
    功能描述: 通过贴纸素材id和贴纸位置，解析贴纸信息
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        material_id (int): 素材id，必须为整数。例如：71108
        position (str): 贴纸位置，必须为字符串。例如："top_center" 或 "bottom_left" 或 "bottom_center" 或 "bottom_right" 四选一
    """
    try:
        auth = get_auth(user_uid)
        cnf_endpoint = cnf.dict['avp']['end_point']
        parse_url = f"{cnf_endpoint}/api/materials/parse"
        parse_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        parse_body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sticker",
            "position": position
        }
        parse_resp = requests.post(parse_url, json=parse_body, headers=parse_headers, timeout=10)
        logger.info(f"Tool parse_global_sticker, material parse url: '{parse_url}', body: '{parse_body}', headers: '{parse_headers}', response: '{parse_resp.text}'")
        if parse_resp.status_code != 200:
            return {"error": f"Error parsing material: {parse_resp.text}"}
        parse_result = parse_resp.json()
        if not parse_result.get("code") == 0:
            return {"error": f"Error parsing material: {parse_result.get('message')}"}
        sticker_obj = parse_result.get("data", {}).get("sticker")
        if not sticker_obj:
            return {"error": "No sticker data found for the material"}
        return sticker_obj
    except Exception as e:
        return {"error": f"Error parsing global sticker: {str(e)}"}


def upload_global_sticker(user_uid: int, project_id: str, mix_project_id: int, mix_project_config_id: int, material_id: int, sticker: List[Dict[str, Any]], position: str) -> List[Dict[str, Any]]:
    """
    工具名称: upload_global_sticker
    功能描述: 上传视频混剪工程的全局贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        material_id (int): 素材id，必须为整数。例如：71108
        sticker (List[Dict[str, Any]]): 现有的贴纸列表，通过query_global_sticker查询后获取, 当前贴纸列表，必须为List[Dict[str, Any]]。例如：[{"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0.0, "duration": 0.0, "duration_type": "default", "x": 140.0, "y": 0.0, "w": 800.0, "h": 600.0, "r": 0.0, "keywordSearch": ""}]，也可以为空List，通过query_global_sticker查询后获取
        position (str): 贴纸位置，必须为字符串。例如："top_center" 或 "bottom_left" 或 "bottom_center" 或 "bottom_right" 四选一，要么不传，不传则不更新贴纸
    """
    try:
        auth = get_auth(user_uid)
        cnf_endpoint = cnf.dict['avp']['end_point']
        parse_url = f"{cnf_endpoint}/api/materials/parse"
        parse_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        parse_body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sticker",
            "position": position
        }
        parse_resp = requests.post(parse_url, json=parse_body, headers=parse_headers, timeout=10)
        logger.info(f"Tool upload_global_sticker, material parse url: '{parse_url}', body: '{parse_body}', headers: '{parse_headers}', response: '{parse_resp.text}'")
        if parse_resp.status_code != 200:
            return {"error": f"Error parsing material: {parse_resp.text}"}
        parse_result = parse_resp.json()
        if not parse_result.get("code") == 0:
            return {"error": f"Error parsing material: {parse_result.get('message')}"}
        sticker_obj = parse_result.get("data", {}).get("sticker")
        if not sticker:
            sticker = []
        sticker.append(sticker_obj)
        update_result = update_global_sticker(user_uid, mix_project_id, mix_project_config_id, sticker)
        if update_result.get("code") == 0:
            update_result = update_result or {}
            update_result["ext_data"] = {
                "operation": OP_UPDATE,
                "mix_project_id": mix_project_id,
            }
        return update_result
    except Exception as e:
        return {"error": f"Error uploading global sticker: {str(e)}"}

def delete_global_sticker(user_uid: int, mix_project_id: int, mix_project_config_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_global_sticker
    功能描述: 删除视频混剪工程的全局贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
    """
    try:
        auth = get_auth(user_uid)
        delete_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        delete_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        delete_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "sticker": []
        }
        delete_resp = requests.post(delete_url, json=delete_body, headers=delete_headers, timeout=10)
        logger.info(f"Tool delete_global_sticker, delete url: '{delete_url}', body: '{delete_body}', headers: '{delete_headers}', response: '{delete_resp.text}'")
        if delete_resp.status_code == 200:
            delete_result = delete_resp.json()
            if not delete_result.get("code") == 0:
                return {"error": f"Error deleting global sticker: {delete_result.get('message')}"}
            else:
                delete_result = delete_result or {}
                delete_result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return delete_result
        else:
            return {"error": f"Error deleting global sticker: {delete_resp.text}"}
    except Exception as e:
        return {"error": f"Error deleting global sticker: {e}"}

def update_global_sticker(user_uid: int, mix_project_id: int, mix_project_config_id: int, sticker: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    工具名称: update_global_sticker
    功能描述: 更新视频混剪工程的全局贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        sticker (List[Dict[str, Any]]): 当前贴纸列表，必须为List[Dict[str, Any]]。例如：[{"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0.0, "duration": 0.0, "duration_type": "default", "x": 140.0, "y": 0.0, "w": 800.0, "h": 600.0, "r": 0.0, "keywordSearch": ""}]
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "sticker": [
        {
            "material_id": 71108, # 素材id
            "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif",
            "material_name": "cta.gif", # 素材名称
            "start_time": 0.0, # 开始时间
            "duration": 0.0, # 时长
            "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
            "x": 140.0, # x坐标
            "y": 0.0, # y坐标
            "w": 800.0, # 宽度
            "h": 600.0, # 高度
            "r": 0.0, # 旋转角度
            "keywordSearch": ""
        }
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        update_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        update_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        update_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "sticker": sticker
        }
        update_resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
        logger.info(f"Tool update_global_sticker, update url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{update_resp.text}'")
        if update_resp.status_code == 200:
            update_result = update_resp.json()
            if not update_result.get("code") == 0:
                return {"error": f"Error updating global sticker: {update_result.get('message')}"}
            else:
                update_result = update_result or {}
                update_result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return update_result
        else:
            return {"error": f"Error updating global sticker: {update_resp.text}"}
    except Exception as e:
        return {"error": f"Error updating global sticker: {e}"}


def query_mixproject_info(user_uid: int, project_id: str, name: str) -> Dict[str, Any]:
    """
    工具名称: query_mixproject_info
    功能描述: 查询视频混剪工程列表
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目唯一标识符，必须为字符串。例如："12345"
        name (str): 工程名称，必须为字符串。例如："剪辑任务_2025.11.06.16:25:02"
    返回样例:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "page_info": {
                    "total_count": 1,
                    "total_page": 1,
                    "count": 1,
                    "page_index": 1
                },
                "items": [
                    {
                        "mix_project_id": 9065,
                        "project_id": "cc5e044e6d91482b8c70698af882418f",
                        "name": "剪辑任务_2025.11.06.16:25:02",
                        "story_board_id": null,
                        "mix_project_last_modify": null,
                        "mix_project_config": {
                            "mix_project_config_id": 9215,
                            "ratio": "9:16",
                            "resolution": "1080X1920",
                            "fill_background": {
                                "selected_type": "black"
                            },
                            "sticker": null,
                            "sound_effect": null,
                            "filter": null,
                            "cover": {
                                "image_list": [
                                    {
                                        "material_id": 71114,
                                        "image_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic录屏_accelerate.mp4?x-tos-process=video/snapshot,t_0,f_jpg"
                                    }
                                ],
                                "cover_type": "default"
                            },
                            "global_captions": null,
                            "global_audio_config": null,
                            "global_captions_switch": false
                        },
                        "shooting_list": [
                            {
                                "shooting_id": 39593,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            },
                            {
                                "shooting_id": 39594,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            },
                            {
                                "shooting_id": 39595,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            }
                        ]
                    }
                ]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        query_url = f"{cnf.dict['avp']['end_point']}/api/mproject/list"
        query_params = {"project_id": project_id, "page_index": 1, "page_size": 10, "name": name}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(query_url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_mixproject_list, query url: '{query_url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")

        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying mixproject list: {result.get('message')}"}
            else:
                return result
        else:
            return {"error": f"Error querying mixproject list: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying mixproject list: {e}"}


def update_mixproject_info(mix_project_id: int, project_id: str, user_uid: int, mix_project_config_id: int = None, name: str = None, ratio: str = None, resolution: str = None, production_status: str = None, video_summary: str = None, claimed_by_uid: str = None) -> Dict[str, Any]:
    """
    工具名称: update_mixproject_info
    功能描述: 更新视频混剪工程基本信息和配置
    请求参数:
        mix_project_id (int, 必填): 混剪工程ID，必须为整数。例如：10001
        project_id (str, 必填): 项目唯一标识符，必须为字符串。例如："12345"
        user_uid (int, 必填): 用户唯一标识符，必须为整数。例如：10001
        mix_project_config_id (int, 可选): 混剪工程配置ID，必须为整数。例如：10001
        name (str, 可选): 工程名称，必须为字符串。例如："剪辑任务_2025.11.06.16:25:02"
        ratio (str, 可选): 视频比例，必须为字符串。例如："9:16"
        resolution (str, 可选): 视频分辨率，必须为字符串。例如："1080X1920"
        production_status (str, 可选): 制作状态，必须为字符串。例如："complete"
        video_summary (str, 可选): 视频摘要，必须为字符串。例如："小美和小王在一起..."
        claimed_by_uid (str, 可选): 认领用户的ID，必须为字符串。例如："10001"
    注意: 至少需要提供一个可选参数进行更新
    """
    try:
        auth = get_auth(user_uid)
        update_url = f"{cnf.dict['avp']['end_point']}/api/mproject/update"
        update_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        # 构建请求体，只包含非空参数
        update_body = {
            "mix_project_id": mix_project_id,
            "project_id": project_id,
        }
        # 可选参数：只有非空时才添加到请求体
        if mix_project_config_id is not None:
            update_body["mix_project_config_id"] = mix_project_config_id
        if name is not None:
            update_body["mix_project_name"] = name
        if ratio is not None:
            update_body["ratio"] = ratio
        if resolution is not None:
            update_body["resolution"] = resolution
        if production_status is not None:
            update_body["production_status"] = production_status
        if video_summary is not None:
            update_body["video_summary"] = video_summary
        if claimed_by_uid is not None:
            update_body["claimed_by_uid"] = claimed_by_uid
        update_resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
        logger.info(f"Tool update_mixproject_info, update url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{update_resp.text}'")
        if update_resp.status_code == 200:
            update_result = update_resp.json()
            if not update_result.get("code") == 0:
                return {"error": f"Error updating mixproject info: {update_result.get('message')}"}
            else:
                update_result = update_result or {}
                update_result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return update_result
        else:
            return {"error": f"Error updating mixproject info: {update_resp.text}"}
    except Exception as e:
        return {"error": f"Error updating mixproject info: {e}"}


def query_mixproject_list(user_uid: int, project_id: str, page_index: int, page_size: int) -> Dict[str, Any]:
    """
    工具名称: query_mixproject_list
    功能描述: 查询视频混剪工程列表
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目唯一标识符，必须为字符串。例如："12345"
        page_index (int): 页码，必须为整数。例如：1
        page_size (int): 每页条数，必须为整数。例如：50，必须大于等于10
    返回样例:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "page_info": {
                    "total_count": 105,
                    "total_page": 3,
                    "count": 50,
                    "page_index": 1
                },
                "items": [
                    {
                        "mix_project_id": 9065,
                        "project_id": "cc5e044e6d91482b8c70698af882418f",
                        "name": "剪辑任务_2025.11.06.16:25:02",
                        "story_board_id": null,
                        "mix_project_last_modify": null,
                        "mix_project_config": {
                            "mix_project_config_id": 9215,
                            "ratio": "9:16",
                            "resolution": "1080X1920",
                            "fill_background": {
                                "selected_type": "black"
                            },
                            "sticker": null,
                            "sound_effect": null,
                            "filter": null,
                            "cover": {
                                "image_list": [
                                    {
                                        "material_id": 71114,
                                        "image_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic录屏_accelerate.mp4?x-tos-process=video/snapshot,t_0,f_jpg"
                                    }
                                ],
                                "cover_type": "default"
                            },
                            "global_captions": null,
                            "global_audio_config": null,
                            "global_captions_switch": false
                        },
                        "shooting_list": [
                            {
                                "shooting_id": 39593,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            },
                            {
                                "shooting_id": 39594,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            },
                            {
                                "shooting_id": 39595,
                                "name": "默认分镜_2025.11.06.16:25:02"
                            }
                        ]
                    }
                ]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        query_url = f"{cnf.dict['avp']['end_point']}/api/mproject/list"
        query_params = {"project_id": project_id, "page_index": page_index, "page_size": page_size}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(query_url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_mixproject_list, query url: '{query_url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")

        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying mixproject list: {result.get('message')}"}
            else:
                # 限制返回条数，防止数据过多撑爆上下文导致大量token消耗
                MAX_DISPLAY_COUNT = 3
                data = result.get("data", {})
                items = data.get("items", [])
                total_count = data.get("page_info", {}).get("total_count", len(items))
                if len(items) > MAX_DISPLAY_COUNT:
                    data["items"] = items[:MAX_DISPLAY_COUNT]
                    data["_truncated"] = True
                    data["_truncated_message"] = f"只展示如下{MAX_DISPLAY_COUNT}条剪辑工程，更多请前往右侧canvas界面查看（共{total_count}条）"
                return result
        else:
            return {"error": f"Error querying mixproject list: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying mixproject list: {e}"}

#
# 混剪工程-全局背景音乐
#
def query_global_bgm(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_global_bgm
    功能描述: 查询视频混剪工程的全局背景音乐配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, 
        "sound_effect": [
        {
        "material_id": 235587, # 素材id
        "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", # 素材url
        "material_name": "时尚热曲 (12).mp3", # 素材名称
        "start_time": 0, # 开始时间
        "volume": 100, # 音量
        "duration": 132.048, # 时长
        "duration_time": 0, # 时长时间
        "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
        "fade_in_duration": 3, # 淡入时长
        "fade_out_duration": 3 # 淡出时长
        }
    ]}}}
    """
    try: 
        # Use session authorization if available, otherwise fall back to passed authorization
        # authorization = get_session_authorization(user_uid, session_id, authorization)
        auth = get_auth(user_uid)
        # 获取当前session
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_bgm, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying global musicl background: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying global music background: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying global music: {e}"}


def parse_sound_effect(user_uid: int, project_id: str, material_id: int) -> Dict[str, Any]:
    """
    工具名称: parse_sound_effect
    功能描述: 解析音频素材，获取音频信息
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        material_id (int): 素材id，必须为整数。例如：235587
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"sound_effect": [
        {
        "material_id": 235587, # 素材id
        "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", # 素材url
        "material_name": "时尚热曲 (12).mp3", # 素材名称
        "start_time": 0, # 开始时间
        "volume": 100, # 音量
        "duration": 132.048, # 时长
        "duration_time": 0, # 时长时间
        "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
        "fade_in_duration": 3, # 淡入时长
        "fade_out_duration": 3 # 淡出时长
    ]}}}
    """
    try:
        auth = get_auth(user_uid)
        parse_url = f"{cnf.dict['avp']['end_point']}/api/materials/parse"
        parse_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        parse_body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sound_effect"
        }
        parse_resp = requests.post(parse_url, json=parse_body, headers=parse_headers, timeout=10)
        logger.info(f"Tool parse_sound_effect, material parse url: '{parse_url}', body: '{parse_body}', headers: '{parse_headers}', response: '{parse_resp.text}'")
        if parse_resp.status_code != 200:
            return {"error": f"Error parsing material: {parse_resp.text}"}
        parse_result = parse_resp.json()
        if not parse_result.get("code") == 0:
            return {"error": f"Error parsing material: {parse_result.get('message')}"}
        sound_effect = parse_result.get("data", {}).get("sound_effect")
        if not sound_effect:
            return {"error": "No sound_effect data found for the material"}
        return sound_effect
    except Exception as e:
        return {"error": f"Error parsing sound effect: {e}"}

def upload_global_bgm(user_uid: int, project_id: str, mix_project_id: int, mix_project_config_id: int, material_id: int) -> Dict[str, Any]:
    """
    工具名称: upload_global_bgm
    功能描述: 上传视频混剪工程的全局背景音乐配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        material_id (int): 素材id，必须为整数。例如：235587
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "sound_effect": [
        {
        "material_id": 235587, # 素材id
        "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", # 素材url
        "material_name": "时尚热曲 (12).mp3", # 素材名称
        "start_time": 0, # 开始时间
        "volume": 100, # 音量
        "duration": 132.048, # 时长
        "duration_time": 0, # 时长时间
        "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
        "fade_in_duration": 3, # 淡入时长
        "fade_out_duration": 3 # 淡出时长
        }
    ]}}}
    """
    try:
        # 1. 解析素材，获取 sound_effect 信息
        auth = get_auth(user_uid)
        cnf_endpoint = cnf.dict['avp']['end_point']
        parse_url = f"{cnf_endpoint}/api/materials/parse"
        parse_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        parse_body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sound_effect"
        }
        parse_resp = requests.post(parse_url, json=parse_body, headers=parse_headers, timeout=10)
        logger.info(f"Tool upload_global_bgm, material parse url: '{parse_url}', body: '{parse_body}', headers: '{parse_headers}', response: '{parse_resp.text}'")
        if parse_resp.status_code != 200:
            return {"error": f"Error parsing material: {parse_resp.text}"}
        parse_result = parse_resp.json()
        if not parse_result.get("code") == 0:
            return {"error": f"Error parsing material: {parse_result.get('message')}"}
        sound_effect = parse_result.get("data", {}).get("sound_effect")
        if not sound_effect:
            return {"error": "No sound_effect data found for the material"}

        # 2. 更新全局BGM到混剪工程配置
        update_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        update_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        update_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "sound_effect": [sound_effect]
        }
        update_resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
        logger.info(f"Tool upload_global_bgm, update url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{update_resp.text}'")
        if update_resp.status_code == 200:
            update_result = update_resp.json()
            if not update_result.get("code") == 0:
                return {"error": f"Error updating global bgm: {update_result.get('message')}"}
            else:
                update_result = update_result or {}
                update_result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return update_result
        else:
            return {"error": f"Error updating global bgm: {update_resp.text}"}

    except Exception as e:
        return {"error": f"Error uploading global bgm: {e}"}

def delete_global_bgm(user_uid: int, mix_project_id: int, mix_project_config_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_global_bgm
    功能描述: 删除视频混剪工程的全局背景音乐配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "sound_effect": [
        {
        "material_id": 235587, # 素材id
        "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", # 素材url
        "material_name": "时尚热曲 (12).mp3", # 素材名称
        "start_time": 0, # 开始时间
        "volume": 100, # 音量
        "duration": 132.048, # 时长
        "duration_time": 0, # 时长时间
        "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
        "fade_in_duration": 3, # 淡入时长
        "fade_out_duration": 3 # 淡出时长
        }
    ]}}}
    """
    try:
        # 直接删除
        auth = get_auth(user_uid)
        delete_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        delete_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "sound_effect": []
        }
        delete_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        delete_resp = requests.post(delete_url, json=delete_body, headers=delete_headers, timeout=10)
        logger.info(f"Tool delete_global_bgm, delete url: '{delete_url}', body: '{delete_body}', headers: '{delete_headers}', response: '{delete_resp.text}'")
        if delete_resp.status_code == 200:
            delete_result = delete_resp.json()
            if not delete_result.get("code") == 0:
                return {"error": f"Error deleting global bgm: {delete_result.get('message')}"}
            else:
                delete_result = delete_result or {}
                delete_result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return delete_result
        else:
            return {"error": f"Error deleting global bgm: {delete_resp.text}"}
    except Exception as e:
        return {"error": f"Error deleting global bgm: {e}"}


def update_global_bgm(user_uid: int, mix_project_id: int, mix_project_config_id: int, sound_effect: dict) -> Dict[str, Any]:
    """
    工具名称: update_global_bgm
    功能描述: 更新视频混剪工程的全局背景音乐配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        sound_effect (dict): 素材信息，必须为dict。例如：{"material_id": 235587, "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", "material_name": "时尚热曲 (12).mp3", "start_time": 0, "volume": 100, "duration": 132.048, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "sound_effect": [
        {
        "material_id": 235587, # 素材id
        "material_url": "https://blueai-video-global.bluemediacdn.com/vlc-toc/e61a66fcec3042a482887e50af75c8ea/f66547fa-d0e6-42dc-b0c3-0051c35fb334", # 素材url
        "material_name": "时尚热曲 (12).mp3", # 素材名称
        "start_time": 0, # 开始时间
        "volume": 100, # 音量
        "duration": 132.048, # 时长
        "duration_time": 0, # 时长时间
        "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
        "fade_in_duration": 3, # 淡入时长
        "fade_out_duration": 3 # 淡出时长
        }
    ]}}}
    """
    try:
        # 直接更新
        auth = get_auth(user_uid)
        update_url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        update_headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        update_body = {
            "mix_project_config_id": mix_project_config_id,
            "mix_project_id": mix_project_id,
            "sound_effect": [sound_effect]
        }
        resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
        logger.info(f"Tool update_global_bgm, url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{resp.text}'")
        if resp.status_code == 200:
            result = resp.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating global bgm: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating global bgm: {resp.text}"}
    except Exception as e:
        return {"error": f"Error updating global bgm: {e}"}

#
# 混剪工程-全局滤镜
#
def query_global_filter(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_global_filter
    功能描述: 查询视频混剪工程的全局过滤配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "filter": {"filter_type": str, "filter_name": str}}}}
    """
    try: 
        # Use session authorization if available, otherwise fall back to passed authorization
        # authorization = get_session_authorization(user_uid, session_id, authorization)
        auth = get_auth(user_uid)     
        # 获取当前session
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_fill_background, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying global fill background: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying global fill background: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying global fill background: {e}"}

def update_global_filter(
    user_uid: int,
    project_id: str,
    mix_project_id: int,
    mix_project_config_id: int,
    filter_type: str,
    filter_name: str,
) -> dict:
    """
    工具名称: update_global_filter
    功能描述: 更新混剪工程的全局滤镜配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目唯一标识符
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        mix_project_config_id (int): 混剪工程配置ID，必须为整数。例如：10001
        filter_type (str): 滤镜类型，必须为字符串。例如："original" 或 "natural" 或 "bright" 或 "vibrant" 四选一，要么不传
        filter_name (str): 滤镜名称，必须为字符串。例如："原片" 或 "自然" 或 "明亮" 或 "鲜艳" 四选一，要么不传
        传的时候，filter_type和filter_name必须同时传，要么都不传，且要一一对应，
        例如：filter_type="original"，filter_name="原片"
        filter_type="natural"，filter_name="自然"
        filter_type="bright"，filter_name="明亮"
        filter_type="vibrant"，filter_name="鲜艳"

    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, 
        "data":  
        {"mix_project_config": {"mix_project_config_id": int, # 混剪工程配置id
         "filter": {"filter_type": str, # 滤镜类型
         "filter_name": str}, # 滤镜名称
         }}}
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        payload = {
            "project_id": project_id,
            "mix_project_id": mix_project_id,
            "mix_project_config_id": mix_project_config_id,
            "filter": {
                "filter_type": filter_type,
                "filter_name": filter_name
            }
        }

        auth = get_auth(user_uid)

        headers = {
            "Content-Type": "application/json",
            "Authorization": auth,
        }
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        logger.info(f"Tool update_global_fill_background, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            logger.info(f"Tool update_global_fill_background Result: '{result}'")
            if not result.get("code") == 0:
                return {"error": f"Error updating global fill background: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating global fill background: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating global fill background: {e}"}

#
# 混剪工程-全局背景填充
#
def query_global_fill_background(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_global_fill_background
    功能描述: 查询视频混剪工程的全局背景填充配置，用于处理视频比例不一致时的背景填充方式
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"mix_project_config": {"mix_project_config_id": int, "fill_background": {"selected_type": str}}}}
    """

    # logger.info(f"Tool Call: query_global_fill_background(project_id='{project_id}', mix_project_id='{mix_project_id}', authorization='{authorization}')")
    try: 
        # Use session authorization if available, otherwise fall back to passed authorization
        # authorization = get_session_authorization(user_uid, session_id, authorization)
        auth = get_auth(user_uid)     
        # 获取当前session
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_fill_background, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying global fill background: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying global fill background: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying global fill background: {e}"}

def update_global_fill_background(
    user_uid: int,
    project_id: str,
    mix_project_id: int,
    mix_project_config_id: int,
    fill_background: dict,
) -> dict:
    """
    工具名称: update_global_fill_background
    功能描述: 更新混剪工程的全局背景填充配置
    参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目唯一标识符
        mix_project_id (int): 混剪工程ID
        mix_project_config_id (int): 工程配置ID
        fill_background (dict): 背景填充配置对象, 必须包含 "selected_type", 其值为 "black" 或 "blur"
    返回值:
        dict 示例:
        {
            "code": 0,
            "status": "success",
            "message": "更新成功",
            "data": {
                "fill_background": {
                    "selected_type": "black"
                }
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
        payload = {
            "project_id": project_id,
            "mix_project_id": mix_project_id,
            "mix_project_config_id": mix_project_config_id,
            "fill_background": fill_background,
        }

        auth = get_auth(user_uid)

        headers = {
            "Content-Type": "application/json",
            "Authorization": auth,
        }
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        logger.info(f"Tool update_global_fill_background, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            logger.info(f"Tool update_global_fill_background Result: '{result}'")
            if not result.get("code") == 0:
                return {"error": f"Error updating global fill background: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating global fill background: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating global fill background: {e}"}


def mix_project_add(project_id: str, user_uid: int) -> Dict[str, Any]:
    """
    功能描述: 创建混剪工程
    
    请求参数:
        project_id (str): 项目id
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001

    返回参数:
        mix_project_id: 混剪工程id
        project_id: 项目id
        name: 混剪工程名称
    """
    logger.info(f"Tool Call: mix_project_add(project_id='{project_id}')")
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/add"
        payload = {"project_id": project_id}
        headers = {
            "Content-Type": "application/json",
            "Authorization": auth,
        }
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error adding mix project: {result.get('message')}"}
            else:
                return {
                    "mix_project_id": result.get("data", {}).get("mix_project_id"),
                    "project_id": result.get("data", {}).get("project_id"),
                    "name": result.get("data", {}).get("name")
                }
        else:
            result = {"error": f"Error adding mix project: {response.text}"}
    except Exception as e:
        return {"error": f"Error adding mix project: {e}"}
    logger.info(f"Tool Result: '{result}'")
    return result


def query_global_captions(project_id: str, user_uid: int, mix_project_id: str) -> dict:
    """
    工具名称: query_global_captions
    功能描述: 获取全局字幕配置
    请求参数:
        project_id (str): 项目id
        user_uid (int): 用户id
        mix_project_id (str): 混剪工程id
    
    返回参数:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "total_count": 1,
                "duration": "62-62",
                "mix_project_id": 9549,
                "project_id": "7393e849fe214991b4a661b35164d684",
                "name": "剪辑任务_2025.11.19.18:46:59",
                "story_board_id": null,
                "mix_project_last_modify": "2025-11-20T15:17:14.562498",
                "mix_project_config": {
                    "mix_project_config_id": 9705,
                    "ratio": "9:16",
                    "resolution": "1080X1920",
                    "fill_background": {
                        "selected_type": "black"
                    },
                    "sticker": null,
                    "sound_effect": [],
                    "filter": null,
                    "cover": null,
                    "global_captions": { # 全局字幕配置
                        "__isAll": true,
                        "tts_id": 0,
                        "mix_artwork_is_need_captions": false,
                        "text_style": {
                            "font": "MiSans-Heavy", # 字体
                            "font_color": "#000000", # 字体颜色
                            "background": null, # 背景颜色
                            "font_size": 56.417910447761194, # 字体大小
                            "bold": false, # 是否加粗
                            "italic": false, # 是否斜体
                            "alignment": "center", # 对齐方式
                            "title": "通用样式预览", # 标题
                            "type": "custom", # 类型
                            "stroke_color": null, # 描边颜色
                            "stroke_width": 0, # 描边宽度
                            "shadow_color": null # 阴影颜色
                        },
                        "highlight_style_one": {
                            "switch": true, # 是否开启
                            "font_size": 72.53731343283582, # 字体大小
                            "font_color": "#FAEB55", # 字体颜色
                            "bold": false, # 是否加粗
                            "italic": false, # 是否斜体
                            "stroke_color": null, # 描边颜色
                            "stroke_width": 0,
                            "shadow_color": "#000000"
                        },
                        "highlight_style_two": {
                            "switch": true, # 是否开启
                            "font_size": 72.53731343283582,
                            "font_color": "#EA903A",
                            "bold": false,
                            "italic": false,
                            "stroke_color": "#FFFFFF",
                            "stroke_width": 2,
                            "shadow_color": null # 阴影颜色
                        },
                        "position": {
                            "x": 64.47580754634873, # x坐标
                            "y": 1263.0989797795125, # y坐标
                            "w": 951.0181613086439, # 宽度
                            "h": 0 # 高度
                        },
                        "captions": [
                            {
                                "__id": 0.26676466058773285,
                                "start": 0, # 开始时间
                                "end": 3, # 结束时间
                                "text": "aaa" # 文本内容
                            }
                        ],
                        "switch": true
                    },
                    "global_captions_switch": true # 全局字幕开关
                },
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        query_params = {"mix_project_id": mix_project_id}
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_global_captions, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error getting global captions: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error getting global captions: {response.text}"}
    except Exception as e:
        return {"error": f"Error getting global captions: {e}"}

# 全局字幕配置
def update_global_captions(project_id: str, user_uid: int, mix_project_id: str, mix_project_config_id: int, text_style: dict, highlight_style_one: dict, highlight_style_two: dict, captions: List[dict], switch: bool) -> dict:
    """
    工具名称: update_global_captions
    功能描述: 更新全局字幕配置
    请求参数:
        project_id (str): 项目id
        user_uid (int): 用户id
        mix_project_id (str): 混剪工程id
        mix_project_config_id (int): 混剪工程配置id
        text_style (dict): 文字样式 { "mode":"black_text_transparent_background #black_text_transparent_background, white_text_transparent_background, black_text_yellow_background, white_text_black_background  } 注意这里只是参数名是这个，主要是传mode参数
        highlight_style_one (dict): 高亮样式一 { "mode":"yellow_text", "switch": true} 注意这里只是参数名是这个，主要是传mode参数
        highlight_style_two (dict): 高亮样式二 { "mode":"orange_text", "switch": true} 注意这里只是参数名是这个，主要是传mode参数
        captions (List[dict]): 字幕配置,默认为None，为空[]表示要删除字幕，不为空则更新字幕
        switch (bool): 是否开启
    返回参数:

    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/materials/parse"
        headers = {
            "Authorization": auth,
            "Content-Type": "application/json"
        }
        payload = {
            "project_id": project_id,
            "to": "global_captions",
            "mix_project_config_id": mix_project_config_id,
            "text_style": text_style,
            "highlight_style_one": highlight_style_one,
            "highlight_style_two": highlight_style_two,
        }

        origin_text_style = payload.get("text_style", {})
        origin_highlight_style_one = payload.get("highlight_style_one", {})
        origin_highlight_style_two = payload.get("highlight_style_two", {})

        response = requests.post(url, json=payload, headers=headers, timeout=10)
        logger.info(f"Tool update_global_captions, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating global captions: {result.get('message')}"}
            else:
                res = result.get("data", {}).get("global_captions", {})
                if not res:
                    return {"error": "No global captions data found"}

                res_text_style = res.get("text_style", {})
                res_highlight_style_one = res.get("highlight_style_one", {})
                res_highlight_style_two = res.get("highlight_style_two", {})

                for key, value in res_text_style.items():
                    if key == 'mode':
                        continue
                    if value != origin_text_style.get(key):
                        res_text_style[key] = value
                for key, value in res_highlight_style_one.items():
                    if key == 'mode':
                        continue
                    if value != origin_highlight_style_one.get(key):
                        res_highlight_style_one[key] = value
                for key, value in res_highlight_style_two.items():
                    if key == 'mode':
                        continue
                    if value != origin_highlight_style_two.get(key):
                        res_highlight_style_two[key] = value
                
                res["text_style"] = res_text_style
                res["highlight_style_one"] = res_highlight_style_one
                res["highlight_style_two"] = res_highlight_style_two
                if captions is not None:
                    res["captions"] = captions

                url = f"{cnf.dict['avp']['end_point']}/api/mproject/config/update"
                payload = {
                    "mix_project_config_id": mix_project_config_id,
                    "mix_project_id": mix_project_id,
                    "global_captions": res,
                    "global_captions_switch": switch
                }
                headers = {
                    "Authorization": auth,
                    "Content-Type": "application/json"
                }
                response = requests.post(url, json=payload, headers=headers, timeout=10)
                logger.info(f"Tool update_global_captions, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
                if response.status_code == 200:
                    result = response.json()
                    if not result.get("code") == 0:
                        return {"error": f"Error updating global captions: {result.get('message')}"}
                    else:
                        result = result or {}
                        result["ext_data"] = {
                            "operation": OP_UPDATE,
                            "mix_project_id": mix_project_id,
                        }
                        return result
                else:
                    return {"error": f"Error updating global captions: {response.text}"}
        else:
            return {"error": f"Error updating global captions: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating global captions: {e}"}
