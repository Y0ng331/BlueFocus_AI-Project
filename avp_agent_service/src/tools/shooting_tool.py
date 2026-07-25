import logging
import requests
from typing import Dict, Any, List
logger = logging.getLogger("avp_agent_service")
logger.info("Mix Project Tool module loaded...")
from conf import cnf

from src.utils.auth import get_auth
from .get_capital_tool import OP_QUERY, OP_UPDATE, OP_CREATE, OP_DELETE

def query_shooting_list(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_shooting_list
    功能描述: 查询混剪工程分镜列表
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {
        "shooting_list": [
            {
                "shooting_id": 39043, # 分镜id
                "name": "默认分镜_2025.10.30.14:35:57", # 分镜名称
                "mix_project_id": 8884, # 混剪工程id
                "shooting_script_id": null, # 分镜脚本id
                "video_clips": [
                    {
                        "video_clip_record_id": 43532, # 视频片段记录id
                        "material_id": 71115, # 素材id
                        "video_clip_source": "shooting", # 视频片段来源，要么是"shooting"，要么是"global"，"shooting"表示分镜视频，"global"表示全局视频
                        "second_start": 0.0, # 开始时间
                        "second_end": 1.0, # 结束时间
                        "asr_content": "", # 语音识别内容
                        "cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic换背景_video.mp4", # 视频片段cdn url
                        "post_cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic换背景_video.mp4?x-tos-process=video/snapshot,t_0,f_jpg", # 视频片段post cdn url
                        "material_name": "003_hypic换背景_video.mp4" # 素材名称
                    }
                ],
                "shooting_config_id": 38857, # 分镜配置id
                "index": 1, # 分镜索引，从1开始
                "shooting_config": {
                    "shooting_config_id": 38857, # 分镜配置id
                    "tts": {},
                    "mix_type": "ALL", # RANDOM_ONE，要么是"RANDOM_ONE"，要么是"ALL"，"RANDOM_ONE"表示随机一个，"ALL"表示全部
                    "duration_type": "SLICE_ORIGINAL",
                    "captions": {
                        "tts_id": 0,
                        "text_style": {
                            "font": "MiSans-Heavy",
                            "font_color": "#000000",
                            "background": "#FFC429",
                            "font_size": 40.298507462686565,
                            "bold": true,
                            "italic": false,
                            "alignment": "center"
                        },
                        "highlight_style_one": {
                            "switch": true,
                            "font_size": 72.53731343283582,
                            "font_color": "#FAEB55",
                            "bold": false,
                            "italic": false,
                            "stroke_color": null,
                            "stroke_width": 0,
                            "shadow_color": "#000000"
                        },
                        "highlight_style_two": {
                            "switch": true,
                            "font_size": 72.53731343283582,
                            "font_color": "#EA903A",
                            "bold": false,
                            "italic": false,
                            "stroke_color": "#FFFFFF",
                            "stroke_width": 2,
                            "shadow_color": null
                        },
                        "position": {
                            "x": 64.4776119402985,
                            "y": 1263.1343283582091,
                            "w": 951.0447761194029,
                            "h": 0
                        },
                        "switch": true
                    },
                    "sticker": [{
                            "material_id": 71108, # 素材id
                            "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", # 素材url
                            "material_name": "cta.gif", # 素材名称
                            "start_time": 0, # 开始时间
                            "duration": 0, # 时长
                            "duration_type": "default", # 时长类型，要么是"default"，要么是"custom"
                            "x": 0, # x坐标
                            "y": 1515, # y坐标
                            "w": 540, # 宽度
                            "h": 405, # 高度
                            "r": 0, # 旋转角度
                            "keywordSearch": ""
                        }],
                    "sound_effect": [
                        {
                            "material_id": 71113, # 素材id
                            "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3",
                            "material_name": "Bass in your face.MP3", # 素材名称
                            "start_time": 0, # 开始时间
                            "volume": 100, # 音量
                            "duration": 21.05500030517578, # 时长
                            "duration_time": 0, # 时长时间
                            "duration_type": "default",
                            "fade_in_duration": 3, # 淡入时长
                            "fade_out_duration": 3, # 淡出时长
                        }
                    ],
                    "retain_original_sound": false, # 保留原始声音
                    "main_audio_config": {
                        "main_audio": "original", # 主音频
                        "range": "background_audio" # 范围
                    },
                    "dubbing_config": {},
                    "foreground_video_config": {}
                },
                "shooting_type": 0 # 0表示正片 1表示片头 2表示片尾
            }
        ]}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_shooting_list, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying shooting list: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying shooting list: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying shooting list: {e}"}


def query_shot_sticker(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: query_shot_sticker
    功能描述: 查询分镜贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sticker": [
                    {"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0, "duration": 0, "duration_type": "default", "x": 0, "y": 1515, "w": 540, "h": 405, "r": 0, "keywordSearch": ""}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool query_shot_sticker, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying shooting sticker: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying shooting sticker: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying shooting sticker: {e}"}


def upload_shot_sticker(user_uid: int, project_id: str, shooting_id: int, mix_project_id: int, material_id: int, start_time: float, duration: float, duration_type: str, position: str) -> Dict[str, Any]:
    """
    工具名称: upload_shot_sticker
    功能描述: 上传分镜贴纸配置（追加模式，不会覆盖现有贴纸）
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        material_id: 素材id，必须为整数。例如：71108
        start_time: 开始时间，必须为浮点数。例如：0
        duration: 时长，必须为浮点数。例如：0
        duration_type: 时长类型，必须为字符串。例如："default"，如果duration为0，则duration_type必须为"default"，如果duration不为0，则duration_type必须为"custom"
        position: 位置，必须为字符串。例如："top_center" 或 "bottom_left" 或 "bottom_center" 或 "bottom_right" 四选一
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sticker": [
                    {"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0, "duration": 0, "duration_type": "default", "x": 0, "y": 1515, "w": 540, "h": 405, "r": 0, "keywordSearch": ""}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        
        # 第一步：查询当前分镜的现有贴纸列表
        existing_stickers = []
        try:
            query_url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
            query_params = {"mix_project_id": mix_project_id}
            query_headers = {"Authorization": auth}
            query_response = requests.get(query_url, params=query_params, headers=query_headers, timeout=10)
            logger.info(f"Tool upload_shot_sticker query existing, url: '{query_url}', params: '{query_params}', response: '{query_response.text}'")
            
            if query_response.status_code == 200:
                query_result = query_response.json()
                if query_result.get("code") == 0:
                    shooting_list = query_result.get("data", {}).get("shooting_list", [])
                    for shooting in shooting_list:
                        if shooting.get("shooting_id") == shooting_id:
                            existing_stickers = shooting.get("shooting_config", {}).get("sticker", []) or []
                            break
        except Exception as query_error:
            logger.warning(f"Tool upload_shot_sticker failed to query existing stickers: {query_error}, will proceed with empty list")
            existing_stickers = []
        
        # 第二步：解析新贴纸素材
        url = f"{cnf.dict['avp']['end_point']}/api/materials/parse"
        headers = {
            "Authorization": auth,
        }
        body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sticker",
            "position": position
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool upload_shot_sticker parse, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error uploading shooting sticker: {result.get('message')}"}
            else:
                sticker_obj = result.get("data", {}).get("sticker")
                if not sticker_obj:
                    return {"error": "No sticker data found for the material"}
                # 填充贴纸对象的必要属性
                sticker_obj["start_time"] = start_time
                sticker_obj["duration"] = duration
                sticker_obj["duration_type"] = duration_type

                # 第三步：将新贴纸追加到现有贴纸列表
                all_stickers = existing_stickers + [sticker_obj]
                logger.info(f"Tool upload_shot_sticker merging stickers: existing={len(existing_stickers)}, new=1, total={len(all_stickers)}")

                # 第四步：调用更新分镜贴纸的接口（包含所有贴纸）
                update_url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
                update_headers = {
                    "Authorization": auth,
                }
                update_body = {
                    "shooting_id": shooting_id,
                    "sticker": all_stickers
                }
                update_resp = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
                logger.info(f"Tool upload_shot_sticker update, url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{update_resp.text}'")
                if update_resp.status_code == 200:
                    update_result = update_resp.json()
                    if not update_result.get("code") == 0:
                        return {"error": f"Error updating shooting sticker: {update_result.get('message')}"}
                    else:
                        update_result = update_result or {}
                        update_result["ext_data"] = {
                            "operation": OP_UPDATE,
                            "mix_project_id": mix_project_id,
                        }
                        return update_result
                else:
                    return {"error": f"Error updating shooting sticker: {update_resp.text}"}
        else:
            return {"error": f"Error uploading shooting sticker: {response.text}"}
    except Exception as e:
        return {"error": f"Error uploading shooting sticker: {e}"}

def edit_shot_sticker(user_uid: int, shooting_id: int, mix_project_id: int, sticker: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    工具名称: edit_shot_sticker
    功能描述: 更新分镜贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        sticker: 贴纸列表，必须为List[Dict[str, Any]]。例如：[{"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0, "duration": 0, "duration_type": "default", "x": 0, "y": 1515, "w": 540, "h": 405, "r": 0, "keywordSearch": ""}]
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sticker": [
                    {"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0, "duration": 0, "duration_type": "default", "x": 0, "y": 1515, "w": 540, "h": 405, "r": 0, "keywordSearch": ""}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id,
            "sticker": sticker
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shooting_sticker, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shooting sticker: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shooting sticker: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shooting sticker: {e}"}


def delete_shot_sticker(user_uid: int, shooting_id: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_shot_sticker
    功能描述: 删除分镜贴纸配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sticker": [
                    {"material_id": 71108, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif", "material_name": "cta.gif", "start_time": 0, "duration": 0, "duration_type": "default", "x": 0, "y": 1515, "w": 540, "h": 405, "r": 0, "keywordSearch": ""}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id,
            "sticker": []
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool delete_global_sticker, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error deleting shooting sticker: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error deleting shooting sticker: {response.text}"}
    except Exception as e:
        return {"error": f"Error deleting shooting sticker: {e}"}


def get_shot_sound_effects(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: get_shot_sound_effects
    功能描述: 查询分镜音效配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id，要拿到与输入的分镜id一致的
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sound_effect": [
                    {"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool get_shot_sound_effects, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error querying shooting sound effect: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error querying shooting sound effect: {response.text}"}
    except Exception as e:
        return {"error": f"Error querying shooting sound effect: {e}"}


def upload_shot_sound_effect(user_uid: int, project_id: str, shooting_id: int, mix_project_id: int, material_id: int, start_time: float, duration: float, duration_type: str) -> Dict[str, Any]:
    """
    工具名称: upload_shot_sound_effect
    功能描述: 上传分镜音效配置（追加模式，不会覆盖现有音效）
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        material_id: 素材id，必须为整数。例如：71113
        start_time: 开始时间，必须为浮点数。例如：0
        duration: 时长，必须为浮点数。例如：0
        duration_type: 时长类型，必须为字符串。例如："default"，如果duration为0，则duration_type必须为"default"，如果duration不为0，则duration_type必须为"custom"
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sound_effect": [
                    {"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        
        # 第一步：查询当前分镜的现有音效列表
        existing_sound_effects = []
        try:
            query_url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
            query_params = {"mix_project_id": mix_project_id}
            query_headers = {"Authorization": auth}
            query_response = requests.get(query_url, params=query_params, headers=query_headers, timeout=10)
            logger.info(f"Tool upload_shot_sound_effect query existing, url: '{query_url}', params: '{query_params}', response: '{query_response.text}'")
            
            if query_response.status_code == 200:
                query_result = query_response.json()
                if query_result.get("code") == 0:
                    shooting_list = query_result.get("data", {}).get("shooting_list", [])
                    for shooting in shooting_list:
                        if shooting.get("shooting_id") == shooting_id:
                            existing_sound_effects = shooting.get("shooting_config", {}).get("sound_effect", []) or []
                            break
        except Exception as query_error:
            logger.warning(f"Tool upload_shot_sound_effect failed to query existing sound effects: {query_error}, will proceed with empty list")
            existing_sound_effects = []
        
        # 第二步：解析新音效素材
        url = f"{cnf.dict['avp']['end_point']}/api/materials/parse"
        headers = {
            "Authorization": auth,
        }
        body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "sound_effect"
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool upload_shot_sound_effect parse, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error uploading shooting sound effect: {result.get('message')}"}
            else:
                sound_effect = result.get("data", {}).get("sound_effect")
                if not sound_effect:
                    return {"error": "No sound_effect data found for the material"}
                sound_effect["start_time"] = start_time
                sound_effect["duration"] = duration
                sound_effect["duration_type"] = duration_type
                
                # 第三步：将新音效追加到现有音效列表
                all_sound_effects = existing_sound_effects + [sound_effect]
                logger.info(f"Tool upload_shot_sound_effect merging sound effects: existing={len(existing_sound_effects)}, new=1, total={len(all_sound_effects)}")
                
                # 第四步：调用更新分镜音效的接口（包含所有音效）
                update_url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
                update_headers = {
                    "Authorization": auth,
                }
                update_body = {
                    "shooting_id": shooting_id,
                    "sound_effect": all_sound_effects
                }
                response = requests.post(update_url, json=update_body, headers=update_headers, timeout=10)
                logger.info(f"Tool upload_shot_sound_effect update, url: '{update_url}', body: '{update_body}', headers: '{update_headers}', response: '{response.text}'")
                if response.status_code == 200:
                    result = response.json()
                    if not result.get("code") == 0:
                        return {"error": f"Error updating shooting sound effect: {result.get('message')}"}
                    else:
                        result = result or {}
                        result["ext_data"] = {
                            "operation": OP_UPDATE,
                            "mix_project_id": mix_project_id,
                        }
                        return result
                else:
                    return {"error": f"Error updating shooting sound effect: {response.text}"}
        else:
            return {"error": f"Error updating shooting sound effect: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shooting sound effect: {e}"}
    

def delete_shot_sound_effect(user_uid: int, shooting_id: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_shot_sound_effect
    功能描述: 删除分镜音效配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sound_effect": [
                    {"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id,
            "sound_effect": []
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool delete_shot_sound_effect, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error deleting shooting sound effect: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error deleting shooting sound effect: {response.text}"}
    except Exception as e:
        return {"error": f"Error deleting shooting sound effect: {e}"} 


def update_shot_sound_effects(user_uid: int, shooting_id: int, mix_project_id: int, sound_effect: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    工具名称: update_shot_sound_effects
    功能描述: 更新分镜效果音配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        sound_effect: 音效列表，必须为List[Dict[str, Any]]。例如：[{"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}]
    返回值（dict）示例及类型说明:
        {"code": int, "status": str, "message": str, "data": {"shooting_list": {
            "shooting_id": 39043, # 分镜id
            "index": 1, # 分镜索引，从1开始
            "shooting_config": {
                "sound_effect": [
                    {"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
                ]
            }
        }}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id,
            "sound_effect": sound_effect
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shot_sound_effects, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shooting sound effect: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shooting sound effect: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shooting sound effect: {e}"}


def update_shot_audio_tts(user_uid: int, shooting_id: int, mix_project_id: int, config_update_mode: str, user_input: str, voice_id: str, is_sync_caption: bool, sync_mouth_range: str) -> Dict[str, Any]:
    """
    工具名称: update_shot_audio_config
    功能描述: 更新分镜主音频tts配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        config_update_mode: "one" 表示应用于当前分镜，"all" 表示应用于所有分镜，包括其他的
        user_input: 用户输入的文案内容，必传
        voice_id: 音频id or 语音id，必传
        is_sync_caption: 是否同步字幕，必传，没说生成就是false
        sync_mouth_range: 对口型范围，background_video表示背景视频，foreground_video表示前景视频，没说就为空

    返回值（dict）示例及类型说明:
    {
    "code": 0,
    "status": "success",
    "message": "",
    "data": {
        "shooting_id": 39593, # 分镜id
        "tts": {
            "voice_id": "audiobook_female_1", # 音频id or 语音id
            "voice_label": "女性有声书1", # 语音标签
            "volume": 1, # 音量
            "speed": 1, # 语速
            "start_time": 0, # 开始时间
            "user_input": "你好，我是机器人", # 用户输入的文案内容
            "url": "", # 音频url
            "tts_id": 0, # tts id
            "audio_len": 0, # 音频时长
            "__isAll": false,
            "sync_mouth_range": [], # 同步嘴型范围
            "lip_sync_model_name": "v-3.0", # 唇形同步模型名称
            "is_sync_caption": false, # 是否同步字幕
            "pitch": 0, # 音调
            "emotion": "" # 情感
        },
        "retain_original_sound": null,
        "duration_type": null,
        "captions": null,
        "sound_effect": null,
        "sticker": null,
        "mix_type": "ALL",
        "config_update_mode": "one",
        "highlight_config_update_mode": "one",
        "main_audio_config": {
            "main_audio": "tts",
            "range": ""
        },
        "dubbing_config": null,
        "foreground_video_config": null
    }
    }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }

        mouth_range = []
        if sync_mouth_range:
            mouth_range.append(sync_mouth_range)

        body = {
            "config_update_mode": config_update_mode,
            "shooting_id": shooting_id,
            "main_audio_config": {
                "main_audio": "tts",
                "range": ""
            },
            "tts": {
                "voice_id": voice_id,
                "voice_label":"",
                "volume":1,
                "speed":1,
                "start_time":0,
                "user_input": user_input,
                "url":"",
                "tts_id":0,
                "audio_len":0,
                "sync_mouth_range":mouth_range,
                "lip_sync_model_name":"v-3.0",
                "is_sync_caption": is_sync_caption,
                "pitch":0,
                "emotion":""
            }     
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shot_audio_config, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shot audio config: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shot audio config: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shot audio config: {e}"}

def get_shot_audio_config(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: get_shot_audio_config
    功能描述: 获取分镜音频配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "shooting_list": [
                    {
                        "shooting_id": 39043,
                        "name": "你好",
                        "mix_project_id": 8884,
                        "shooting_script_id": null,
                        "video_clips": [
                            {
                                "video_clip_record_id": 43532,
                                "material_id": 71115,
                                "video_clip_source": "shooting",
                                "second_start": 0.0,
                                "second_end": 1.0,
                                "asr_content": "",
                                "cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic换背景_video.mp4",
                                "post_cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic换背景_video.mp4?x-tos-process=video/snapshot,t_0,f_jpg",
                                "material_name": "003_hypic换背景_video.mp4"
                            }
                        ],
                        "shooting_config_id": 38857,
                        "index": 1,
                        "shooting_config": {
                            "shooting_config_id": 38857,
                            "tts": {
                                "voice_id": "audiobook_female_1",
                                "voice_label": "女性有声书1",
                                "volume": 1,
                                "speed": 1,
                                "start_time": 0,
                                "user_input": "你好，我是机器人",
                                "url": "",
                                "tts_id": 0,
                                "audio_len": 0,
                                "__isAll": false,
                                "sync_mouth_range": [
                                    "background_video"
                                ],
                                "lip_sync_model_name": "v-3.0",
                                "is_sync_caption": true,
                                "pitch": 0,
                                "emotion": ""
                            },
                            "mix_type": "ALL",
                            "duration_type": "SLICE_ORIGINAL",
                            "captions": {
                                "tts_id": 0,
                                "text_style": {
                                    "font": "MiSans-Heavy",
                                    "font_color": "#000000",
                                    "background": "#FFC429",
                                    "font_size": 71.64179104477611,
                                    "bold": true,
                                    "italic": false,
                                    "alignment": "center"
                                },
                                "highlight_style_one": {
                                    "switch": true,
                                    "font_size": 72.53731343283582,
                                    "font_color": "#FAEB55",
                                    "bold": false,
                                    "italic": false,
                                    "stroke_color": null,
                                    "stroke_width": 0,
                                    "shadow_color": "#000000"
                                },
                                "highlight_style_two": {
                                    "switch": true,
                                    "font_size": 72.53731343283582,
                                    "font_color": "#EA903A",
                                    "bold": false,
                                    "italic": false,
                                    "stroke_color": "#FFFFFF",
                                    "stroke_width": 2,
                                    "shadow_color": null
                                },
                                "position": {
                                    "x": 114.62686567164178,
                                    "y": 710.5130597014927,
                                    "w": 1690.746268656716,
                                    "h": 0
                                },
                                "switch": true
                            },
                            "sticker": [
                                {
                                    "material_id": 71108,
                                    "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/cta.gif",
                                    "material_name": "cta.gif",
                                    "start_time": 0,
                                    "duration": 0,
                                    "duration_type": "default",
                                    "x": 480.0,
                                    "y": 426.09375,
                                    "w": 960.0,
                                    "h": 227.8125,
                                    "r": 0,
                                    "keywordSearch": ""
                                }
                            ],
                            "sound_effect": [
                                {
                                    "material_id": 71113,
                                    "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3",
                                    "material_name": "Bass in your face.MP3",
                                    "start_time": 0,
                                    "volume": 100,
                                    "duration": 21.05500030517578,
                                    "duration_time": 0,
                                    "duration_type": "default",
                                    "fade_in_duration": 3,
                                    "fade_out_duration": 3
                                }
                            ],
                            "retain_original_sound": false,
                            "main_audio_config": {
                                "main_audio": "tts",
                                "range": ""
                            },
                            "dubbing_config": {
                                "update_mode": false,
                                "is_translate": false,
                                "source_language": "auto",
                                "target_language": "en",
                                "is_sync_mouth": false,
                                "lip_sync_model_name": "v-3.0",
                                "is_sync_denoise": false,
                                "is_sync_caption": true
                            },
                            "foreground_video_config": {}
                        },
                        "shooting_type": 0
                    }
                ]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        query_params = {"mix_project_id": mix_project_id}
        headers = {
            "Authorization": auth,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool get_shot_audio_config, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error getting shot audio config: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error getting shot audio config: {response.text}"}
    except Exception as e:
        return {"error": f"Error getting shot audio config: {e}"}



def update_shot_audio_config(user_uid: int, shooting_id: int, mix_project_id: int, dubbing_config: Dict[str, Any], config_update_mode: str, main_audio_config: Dict[str, Any], tts: Dict[str, Any]) -> Dict[str, Any]:
    """
    工具名称: update_shot_audio_config
    功能描述: 更新分镜主音频配置，包括换口型
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        dubbing_config: 配音配置，必须为Dict[str, Any]。例如：{"material_id": 71113, "material_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/Bass in your face.MP3", "material_name": "Bass in your face.MP3", "start_time": 0, "volume": 100, "duration": 21.05500030517578, "duration_time": 0, "duration_type": "default", "fade_in_duration": 3, "fade_out_duration": 3}
        config_update_mode: "one" 表示应用于当前分镜，"all" 表示应用于所有分镜，包括其他的
        "dubbing_config":
            {
            "update_mode":false, # 默认false
            "is_translate":true, # 是否与翻译同步字幕
            "source_language":"auto", # 源语言，直接传auto即可
            "target_language":"en", # 目标语言，'土耳其语': 'tr', '韩语': 'ko', '菲律宾语': 'tl', '西班牙语': 'es', '葡萄牙语': 'pt', '意大利语': 'it','法语': 'fr','乌克兰语': 'uk', '德语': 'de', '马来语': 'ms', '泰语': 'th', '阿拉伯语': 'ar', '印尼语': 'id', '越南语': 'vi', '英语': 'en', '日语': 'ja', '中文': 'zh_chs', '多语种支持': 'en,zh_chs,vi,th,id,ar,ms,tl,ja,ko,fr,it,de,es,uk,tr,pt'
            "is_sync_mouth":true, # 是否开启对口型，默认false，需要开启时再开启
            "lip_sync_model_name":"v-3.0", "v-3.0"表示火山对口型模型，"v-2.0"表示硅基对口型，"v-1.0"表示facefusion对口型，对口型的话，默认v-3.0
            "is_sync_denoise":false, # 是否同步降噪，默认false
            "is_sync_caption":false # 是否同步生成字幕
            }
        "main_audio_config": 
        {"main_audio":"original", # 表示素材原声，默认original，开启对口型时也需要传这个，tts表示使用tts配置，如果开启tts，这个需要传tts
        "range":"background_audio" # 范围，要么是"background_audio"，表示当前分镜视频，要么是"foreground_audio"，表示前景视频
        }

    返回值（dict）示例及类型说明:
        {
        "code": 0,
        "status": "success",
        "message": "",
        "data": {
            "shooting_id": 39593, # 分镜id
            "tts": {
                "voice_id": "audiobook_female_1",
                "voice_label": "女性有声书1",
                "volume": 1,
                "speed": 1,
                "start_time": 0,
                "user_input": "你好，我是机器人2号3号",
                "url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/tts/xbt17wq2dVRzBiP7.mp3",
                "tts_id": 13670,
                "audio_len": 2.16,
                "__isAll": false,
                "sync_mouth_range": [
                    "background_video"
                ],
                "lip_sync_model_name": "v-3.0",
                "is_sync_caption": true,
                "pitch": 0,
                "emotion": ""
            },
            "retain_original_sound": null,
            "duration_type": null,
            "captions": null,
            "sound_effect": null,
            "sticker": null,
            "mix_type": "ALL",
            "config_update_mode": "one",
            "highlight_config_update_mode": "one",
            "main_audio_config": {
                "main_audio": "original", 
                "range": "background_audio"
            },
            "dubbing_config": {
                "update_mode": false,
                "is_translate": true,
                "source_language": "auto",
                "target_language": "ja",
                "is_sync_mouth": true,
                "lip_sync_model_name": "v-3.0",
                "is_sync_denoise": false,
                "is_sync_caption": false
            },
            "foreground_video_config": null
        }
    }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id,
            "config_update_mode": config_update_mode,
            "dubbing_config": dubbing_config,
            "main_audio_config": main_audio_config,
            "tts": tts
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shot_audio_config, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shot audio config: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shot audio config: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shot audio config: {e}"}

#
# 分镜视频（切片）
#
def parse_shot_video_video_clip(user_uid: int, project_id: str, shooting_id: int, material_id: int) -> Dict[str, Any]:
    """
    工具名称: parse_shot_video_video_clip
    功能描述: 解析分镜视频（切片），用于获取分镜视频的时长等信息，从而才能向分镜中添加切片
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        material_id (int): 素材ID，必须为整数。例如：71108
    返回参数:
        {
        "code": 0,
        "status": "success",
        "message": "",
        "data": {
            "video_clip": {
                "asr_content": "", # 语音识别内容
                "material_id": 71108, # 素材ID
                "shooting_id": 30000, # 分镜ID
                "second_start": 0.0, # 开始时间
                "second_end": 1.2799999713897705, # 结束时间
                "video_clip_source": "shooting" # 视频片段来源
            }
        }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/materials/parse"
        headers = {
            "Authorization": auth,
        }
        body = {
            "project_id": project_id,
            "material_id": material_id,
            "to": "video_clip",
            "shooting_id": shooting_id
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool parse_shot_video_video_clip, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error parsing shot video video clip: {result.get('message')}"}
            else:
                return result
        else:
            return {"error": f"Error parsing shot video video clip: {response.text}"}
    except Exception as e:
        return {"error": f"Error parsing shot video video clip: {e}"}


def get_shot_video_info(user_uid: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: get_shot_video_info
    功能描述: 获取分镜视频（切片）信息
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回参数:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "total_count": 1,
                "duration": "2-2",
                "mix_project_id": 8884,
                "project_id": "cc5e044e6d91482b8c70698af882418f",
                "name": "剪辑任务_2025.10.30.14:35:57",
                "story_board_id": null,
                "mix_project_last_modify": "2025-11-10T17:51:11.232761",
                "shooting_list": [
                    {
                        "shooting_id": 39895,
                        "name": "分镜_2025.11.10.17:47:20",
                        "mix_project_id": 8884,
                        "shooting_script_id": null,
                        "video_clips": [],
                        "shooting_config_id": 39709,
                        "index": 1,
                        "shooting_config": {
                            "shooting_config_id": 39709,
                            "tts": {},
                            "mix_type": "ALL",
                            "duration_type": "SLICE_ORIGINAL",
                            "captions": {
                                "tts_id": 0,
                                "text_style": {
                                    "font": "MiSans-Heavy",
                                    "font_color": "#000000",
                                    "background": "#FFC429",
                                    "font_size": 40.298507462686565,
                                    "bold": true,
                                    "italic": false,
                                    "alignment": "center"
                                },
                                "highlight_style_one": {
                                    "switch": true,
                                    "font_size": 72.53731343283582,
                                    "font_color": "#FAEB55",
                                    "bold": false,
                                    "italic": false,
                                    "stroke_color": null,
                                    "stroke_width": 0,
                                    "shadow_color": "#000000"
                                },
                                "highlight_style_two": {
                                    "switch": true,
                                    "font_size": 72.53731343283582,
                                    "font_color": "#EA903A",
                                    "bold": false,
                                    "italic": false,
                                    "stroke_color": "#FFFFFF",
                                    "stroke_width": 2,
                                    "shadow_color": null
                                },
                                "position": {
                                    "x": 64.4776119402985,
                                    "y": 1263.1343283582091,
                                    "w": 951.044776119403,
                                    "h": 0
                                },
                                "switch": true
                            },
                            "sticker": [],
                            "sound_effect": [],
                            "retain_original_sound": false,
                            "main_audio_config": {
                                "main_audio": "original",
                                "range": "background_audio"
                            },
                            "dubbing_config": {},
                            "foreground_video_config": {}
                        },
                        "shooting_type": 0
                    }
                ]
            }
        }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/mproject/detail"
        headers = {
            "Authorization": auth,
        }
        query_params = {
            "mix_project_id": mix_project_id,
        }

        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool get_shot_video_info, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error getting shot video info: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error getting shot video info: {response.text}"}
    except Exception as e:
        return {"error": f"Error getting shot video info: {e}"}


def update_shot_video_config(user_uid: int, shooting_id: int, mix_project_id: int, config_update_mode: str, main_audio_config: Dict[str, Any], foreground_video_config: Dict[str, Any]) -> Dict[str, Any]:
    """
    工具名称: update_shot_video_config
    功能描述: 更新指定分镜的配置，包括前景视频设置等
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：40596
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        config_update_mode: "one" 表示应用于当前分镜，"all" 表示应用于所有分镜，包括其他的
        main_audio_config: 主音频配置，必须为Dict[str, Any]。例如：{
            "main_audio": "original", # 主音频，要么是"original"，要么是"tts"，"original"表示原始声音，"tts"表示tts声音
            "range": "foreground_audio" # 范围，要么是"background_audio"，要么是"foreground_audio"，"background_audio"表示背景音频，"foreground_audio"表示前景音频
        }
        foreground_video_config: 前景视频配置，必须为Dict[str, Any]。例如：{
            "foreground_video_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/002_hypic录屏_accelerate.mp4", # 前景视频url
            "material_id": 71110, # 素材id
            "vlc_id": "v02807g10004d3st6naljht76hjagiu0", # vlc id
            "post_cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/002_hypic录屏_accelerate_cover.jpg", # 前景视频post cdn url
            "material_name": "002_hypic录屏_accelerate.mp4", # 素材名称
            "start_time": 0, # 开始时间
            "end_time": 13.333999633789062, # 结束时间
            "foreground_video_setting": "matting", # 前景视频设置, 默认matting, 表示前景采用扣像并处理画面  no_foreground表示不采用前景画面, 采用声音
            "foreground_process": {
                "update_mode": false, # 更新模式
                "matting_type": "no_matting", # 抠图类型, 默认no_matting, 表示前景采用原视频不扣像, portrait_segmentation为人像分割, 扣像  green_screen表示绿幕抠像
                "foreground_position": {
                    "x": 91.5, # x坐标
                    "y": 0, # y坐标
                    "w": 897, # 宽度
                    "h": 1920 # 高度
                }
            },
            "dubbing_config": {
                "update_mode": false, # 更新模式
                "is_translate": true, # 是否翻译
                "source_language": "auto", # 源语言
                "target_language": "en", # 目标语言
                "is_sync_mouth": true, # 是否同步嘴型
                "lip_sync_model_name": "v-3.0", # 唇形同步模型名称，默认v-3.0
                "is_sync_denoise": false, # 是否同步降噪
                "is_sync_caption": false, # 是否同步字幕
            }
        }
    }

    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
        headers = {
            "Authorization": auth,
        }

        if foreground_video_config and foreground_video_config.get("foreground_process"):
            foreground_video_config["foreground_process"]["foreground_position"] = {
                "x": 0,
                "y": 0,
                "w": 1080,
                "h": 1920
            }

        body = {
            "shooting_id": shooting_id,
            "config_update_mode": config_update_mode,
            "main_audio_config": main_audio_config,
            "foreground_video_config": foreground_video_config
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shot_video_config, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shot video config: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shot video config: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shot video config: {e}"}


def upload_shot_video_material(mix_project_id: int, user_uid: int, shooting_id: int, video_clip: Dict[str, Any]) -> Dict[str, Any]:
    """
    工具名称: upload_shot_video_material
    功能描述: 上传分镜视频（切片），用于向分镜中添加视频/切片
    请求参数:
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        video_clip: 视频片段，必须为Dict[str, Any]。例如：{
                "asr_content": "", # 语音识别内容
                "material_id": 71108, # 素材ID，必传
                "shooting_id": 30000, # 分镜ID，必传
                "second_start": 0.0, # 开始时间，必传
                "second_end": 1.2799999713897705, # 结束时间，必传
                "video_clip_source": "shooting" # 视频片段来源，必传
            }
    返回参数:
    {
        "code": 0,
        "status": "success",
        "message": "",
        "data": [
            {
                "video_clip_record_id": 43652, # 视频片段记录ID
                "material_id": 71114, # 素材ID
                "video_clip_source": "shooting", # 视频片段来源
                "second_start": 0.0, # 开始时间
                "second_end": 13.005000114440918, # 结束时间
                "asr_content": "", # 语音识别内容
                "cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic录屏_accelerate.mp4", # 视频片段cdn url
                "post_cdn_url": "https://blueai-video-test-global.bluemediacdn.com/vlc-toc/task/local_load/11/003_hypic录屏_accelerate.mp4?x-tos-process=video/snapshot,t_0,f_jpg", # 视频片段post cdn url
                "material_name": "003_hypic录屏_accelerate.mp4" # 素材名称
            }
        ]
    }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/video_clip/add"
        headers = {
            "Authorization": auth,
        }
        body = {
            "mix_project_id": mix_project_id,
            "video_clip_list": [video_clip]
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool upload_shot_video_material, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error uploading shot video material: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error uploading shot video material: {response.text}"}
    except Exception as e:
        return {"error": f"Error uploading shot video material: {e}"}


def delete_shot_video_material(user_uid: int, mix_project_id: int, video_clip_record_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_shot_video_material
    功能描述: 删除分镜视频（切片）
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        video_clip_record_id (int): 视频片段记录ID，就是分镜上面具体切片的id，必须为整数。例如：43652，必传
    返回参数:
        {"code": int, "status": str, "message": str, "data": {}}
        code: 0表示成功，其他表示失败
        status: 成功或失败
        message: 错误信息
        data: 空字典
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/video_clip/delete"
        headers = {
            "Authorization": auth,
        }
        body = {
            "mix_project_id": mix_project_id,
            "video_clip_record_id": video_clip_record_id
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool delete_shot_video_material, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error deleting shot video material: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error deleting shot video material: {response.text}"}
    except Exception as e:
        return {"error": f"Error deleting shot video material: {e}"}

def add_shooting(user_uid: int, mix_project_id: str) -> Dict[str, Any]:
    """
    工具名称: add_shooting
    功能描述: 添加分镜
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回参数:
    {
        "code": 0,
        "status": "success",
        "message": "",
        "data": {
            "shooting_id": 40015, # 分镜id
            "name": "分镜_2025.11.11.14:30:14", # 分镜名称
            "mix_project_id": 8884,
            "shooting_script_id": null,
            "video_clips": [],
            "shooting_config_id": 39829,
            "index": 4, # 分镜索引，从1开始
            "shooting_config": {
                "shooting_config_id": 39829,
                "tts": {},
                "mix_type": "ALL",
                "duration_type": "SLICE_ORIGINAL",
                "captions": {
                    "tts_id": 0,
                    "text_style": {
                        "font": "MiSans-Heavy",
                        "font_color": "#000000",
                        "background": "#FFC429",
                        "font_size": 40.298507462686565,
                        "bold": true,
                        "italic": false,
                        "alignment": "center"
                    },
                    "highlight_style_one": {
                        "switch": true,
                        "font_size": 72.53731343283582,
                        "font_color": "#FAEB55",
                        "bold": false,
                        "italic": false,
                        "stroke_color": null,
                        "stroke_width": 0,
                        "shadow_color": "#000000"
                    },
                    "highlight_style_two": {
                        "switch": true,
                        "font_size": 72.53731343283582,
                        "font_color": "#EA903A",
                        "bold": false,
                        "italic": false,
                        "stroke_color": "#FFFFFF",
                        "stroke_width": 2,
                        "shadow_color": null
                    },
                    "position": {
                        "x": 64.4776119402985,
                        "y": 1263.1343283582091,
                        "w": 951.044776119403,
                        "h": 0
                    },
                    "switch": true
                },
                "sticker": [],
                "sound_effect": [],
                "retain_original_sound": false,
                "main_audio_config": {
                    "main_audio": "original",
                    "range": "background_audio"
                },
                "dubbing_config": {},
                "foreground_video_config": {}
            },
            "shooting_type": 0 # 0表示正片 1表示片头 2表示片尾
        }
    }
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting/add"
        headers = {
            "Authorization": auth,
        }
        body = {
            "mix_project_id": mix_project_id,
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool add_shooting, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error adding shooting: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error adding shooting: {response.text}"}
    except Exception as e:
        return {"error": f"Error adding shooting: {e}"}

def delete_shooting(user_uid: int, shooting_id: int, mix_project_id: int) -> Dict[str, Any]:
    """
    工具名称: delete_shooting
    功能描述: 删除分镜
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
    返回值（dict）示例及类型说明:
    {"code":0,"status":"success","message":"","data":{}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting/delete"
        headers = {
            "Authorization": auth,
        }
        body = {
            "shooting_id": shooting_id
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool delete_shooting, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error deleting shooting: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error deleting shooting: {response.text}"}
    except Exception as e:
        return {"error": f"Error deleting shooting: {e}"}


def update_shooting_structure(user_uid: int, mix_project_id: int, shooting_id: int, index: int) -> Dict[str, Any]:
    """
    工具名称: update_shooting_structure
    功能描述: 更新分镜顺序
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        index: 分镜索引，必须为整数。例如：1
    返回值（dict）示例及类型说明:
    {"code":0,"status":"success","message":"","data":{}}
    """
    try:
        auth = get_auth(user_uid)
        url = f"{cnf.dict['avp']['end_point']}/api/shooting/update"
        headers = {
            "Authorization": auth,
        }
        body = {
            "mix_project_id": mix_project_id,
            "shooting_id": shooting_id,
            "index": index
        }
        response = requests.post(url, json=body, headers=headers, timeout=10)
        logger.info(f"Tool update_shooting_structure, url: '{url}', body: '{body}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shooting structure: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_UPDATE,
                    "mix_project_id": mix_project_id,
                }
                return result
        else:
            return {"error": f"Error updating shooting structure: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shooting structure: {e}"}


def get_shot_caption_info(user_uid: int, project_id: str, shooting_id: int, mix_project_id: str) -> Dict[str, Any]:
    """
    工具名称: get_shot_caption_info
    功能描述: 获取分镜字幕配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目ID，必须为字符串。例如："1234567890"
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (str): 混剪工程ID，必须为字符串。例如："1234567890"
    返回参数:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "mix_project_id": 8884,
                "project_id": "cc5e044e6d91482b8c70698af882418f",
                "name": "剪辑任务_2025.10.30.14:35:57",
                "shooting_list": [
                    {
                        "shooting_id": 39895,
                        "name": "分镜_2025.11.10.17:47:20",
                        "mix_project_id": 8884,
                        "shooting_script_id": null,
                        "video_clips": [],
                        "shooting_config_id": 39709,
                        "index": 1,
                        "shooting_config": {
                            "shooting_config_id": 39709,
                            "tts": {},
                            "mix_type": "ALL",
                            "duration_type": "SLICE_ORIGINAL",
                            "captions": {
                                "captions": [
                                    {
                                        "start": 0, # 开始时间
                                        "end": 1.0, # 结束时间
                                        "text": "你好", # 文本内容
                                    }
                                ],
                                "tts_id": 0, # 语音识别id
                                "text_style": {
                                    "font": "MiSans-Heavy", # 字体
                                    "font_color": "#000000", # 字体颜色
                                    "background": "#FFC429", # 背景颜色
                                    "font_size": 40.298507462686565, # 字体大小
                                    "bold": true, # 是否加粗
                                    "italic": false, # 是否斜体
                                    "alignment": "center" # 对齐方式
                                },
                                "highlight_style_one": {
                                    "switch": true, # 是否开启
                                    "font_size": 72.53731343283582, # 字体大小
                                    "font_color": "#FAEB55", # 字体颜色
                                    "bold": false, # 是否加粗
                                    "italic": false, # 是否斜体
                                    "stroke_color": null, # 描边颜色
                                    "stroke_width": 0, # 描边宽度
                                    "shadow_color": "#000000" # 阴影颜色
                                },
                                "highlight_style_two": {
                                    "switch": true, # 是否开启
                                    "font_size": 72.53731343283582, # 字体大小
                                    "font_color": "#EA903A", # 字体颜色
                                    "bold": false, # 是否加粗
                                    "italic": false, # 是否斜体
                                    "stroke_color": "#FFFFFF", # 描边颜色
                                    "stroke_width": 2, # 描边宽度
                                    "shadow_color": null # 阴影颜色
                                },
                                "position": {
                                    "x": 64.4776119402985, # x坐标
                                    "y": 1263.1343283582091, # y坐标
                                    "w": 951.044776119403, # 宽度
                                    "h": 0 # 高度
                                },
                                "switch": true
                            },
                            "sticker": [],
                            "sound_effect": [],
                            "retain_original_sound": false,
                            "main_audio_config": {
                                "main_audio": "original",
                                "range": "background_audio"
                            },
                            "dubbing_config": {},
                            "foreground_video_config": {}
                        },
                        "shooting_type": 0
                    }
                ]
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
        query_params = {
            "mix_project_id": mix_project_id,
        }
        response = requests.get(url, params=query_params, headers=headers, timeout=10)
        logger.info(f"Tool get_shot_caption_info, url: '{url}', params: '{query_params}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error getting shot caption info: {result.get('message')}"}
            else:
                result = result or {}
                result["ext_data"] = {
                    "operation": OP_QUERY,
                    "mix_project_id": int(mix_project_id),
                }
                return result
        else:
            return {"error": f"Error getting shot caption info: {response.text}"}
    except Exception as e:
        return {"error": f"Error getting shot caption info: {e}"}

def update_shot_captions(user_uid: int, project_id: str, shooting_id: int, mix_project_id: int, text_style: dict, highlight_style_one: dict, highlight_style_two: dict, captions: List[dict], switch: bool) -> Dict[str, Any]:
    """
    工具名称: update_shot_captions
    功能描述: 更新分镜字幕配置
    请求参数:
        user_uid (int): 用户唯一标识符，必须为整数。例如：10001
        project_id (str): 项目id，必须为字符串。例如："10001"
        shooting_id (int): 分镜ID，必须为整数。例如：10001
        mix_project_id (int): 混剪工程ID，必须为整数。例如：10001
        text_style (dict): 文字样式 { "mode":"black_text_transparent_background #black_text_transparent_background, white_text_transparent_background, black_text_yellow_background, white_text_black_background  } 注意这里只是参数名是这个，主要是传mode参数
        highlight_style_one (dict): 高亮样式一 { "mode":"yellow_text", "switch": true} 注意这里只是参数名是这个，主要是传mode参数
        highlight_style_two (dict): 高亮样式二 { "mode":"orange_text", "switch": true} 注意这里只是参数名是这个，主要是传mode参数
        captions (List[dict]): 字幕配置，默认为None，为空[]表示要删除字幕，不为空则更新字幕
        switch (bool): 是否开启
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
            "to": "captions",
            "shooting_id": shooting_id,
            "text_style": text_style,
            "highlight_style_one": highlight_style_one,
            "highlight_style_two": highlight_style_two,
        }
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        logger.info(f"Tool update_shot_captions, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
        if response.status_code == 200:
            result = response.json()
            if not result.get("code") == 0:
                return {"error": f"Error updating shot captions: {result.get('message')}"}
            else:
                res = result.get("data", {}).get("captions", {})
                if not res:
                    return {"error": "No captions data found"}

                res_text_style = res.get("text_style", {})
                res_highlight_style_one = res.get("highlight_style_one", {})
                res_highlight_style_two = res.get("highlight_style_two", {})
                res_captions = res.get("captions", [])

                origin_text_style = payload.get("text_style", {})
                origin_highlight_style_one = payload.get("highlight_style_one", {})
                origin_highlight_style_two = payload.get("highlight_style_two", {})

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

                url = f"{cnf.dict['avp']['end_point']}/api/shooting_config/update"
                payload = {
                    "shooting_id": shooting_id,
                    "captions": res
                }
                headers = {
                    "Authorization": auth,
                    "Content-Type": "application/json"
                }
                response = requests.post(url, json=payload, headers=headers, timeout=10)
                logger.info(f"Tool update_shot_captions, url: '{url}', payload: '{payload}', headers: '{headers}', response: '{response.text}'")
                if response.status_code == 200:
                    result = response.json()
                    if not result.get("code") == 0:
                        return {"error": f"Error updating shot captions: {result.get('message')}"}
                    else:
                        result = result or {}
                        result["ext_data"] = {
                            "operation": OP_UPDATE,
                            "mix_project_id": mix_project_id,
                        }
                        return result
                else:
                    return {"error": f"Error updating shot captions: {response.text}"}
        else:
            return {"error": f"Error updating shot captions: {response.text}"}
    except Exception as e:
        return {"error": f"Error updating shot captions: {e}"}
