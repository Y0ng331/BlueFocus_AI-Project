import logging
from token import OP
from src.utils.auth import get_auth
from conf import cnf
import requests
from typing import List, Dict, Any
from src.tools.get_capital_tool import OP_CREATE
logger = logging.getLogger("avp_agent_service")
logger.info("Anime Tool module loaded...")

# 漫剧工作流初始化流程
def query_binded_external_data(user_uid: int, project_id: str) -> Dict[str, Any]:
    """
    工具名称: query_binded_external_data
    功能描述: 查询关联数据表
    请求参数:
        user_uid: 用户的user_uid
        project_id: 项目id
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "Query success",
            "data": {
                "data_sources": [
                    {
                        "source_id": 55, # copy_id，数据源id
                        "source_name": "eds_55",
                        "source_type": "feishu",
                        "table_id": "tblgwW13avCwDcAx",
                        "app_token": "Zs6YbIozSatOXxsfsUYcUmeinsf",
                        "table_type": "角色资产表", # 表格类型
                        "project_type": "故事创作",
                        "project_id": "cc5e044e6d91482b8c70698af882418f", # 项目id
                        "feishu_app_name": "毕摩资产库agent测试",
                        "feishu_table_name": "tblgwW13avCwDcAx",
                        "local_pull_status": "success",
                        "local_push_status": "never",
                        "local_pull_time": "2025-12-05 16:56:21",
                        "local_total_records": 27,
                        "local_modified_count": 0,
                        "is_editable": false,
                        "created_time": "2025-12-05 16:54:47"
                    }
                ],
                "pager": {
                    "page": 1,
                    "page_size": 20,
                    "total": 5,
                    "total_pages": 1
                }
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/external_data/source/list"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "project_id": project_id,
        }
        response = requests.post(url, json=body, headers=headers)
        if response.status_code != 200:
            return {"error": f"Error querying binded external data: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error querying binded external data: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool query_binded_external_data error: {e}")
        return {"error": str(e)}

def sync_to_xinying_copy(user_uid: int, project_id: str, copy_id: int) -> Dict[str, Any]:
    """
    工具名称: sync_to_xinying_copy
    功能描述: 同步至心影
    请求参数:
        user_uid: 用户的user_uid
        project_id: 项目id
        copy_id: 数据源id
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "status": "success", # 同步状态 success 表示同步成功
                "copy_id": 53, # 心影数据源id
                "row_count": 18 # 同步行数
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/pull"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "project_id": project_id,
            "copy_id": copy_id,
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool sync_to_xinying_copy, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error syncing to xinying copy: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error syncing to xinying copy: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool sync_to_xinying_copy error: {e}")
        return {"error": str(e)}

def sync_copy_to_external_source(user_uid: int, project_id: str, copy_id: int) -> Dict[str, Any]:
    """
    工具名称: sync_copy_to_external_source
    功能描述: 同步至外部数据源
    请求参数:
        user_uid: 用户的user_uid
        project_id: 项目id
        copy_id: 数据源id，调用接口时传source_id
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/external_data/source/push"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "project_id": project_id,
            "source_id": copy_id, # 外部数据源id
            "executor": "anime_agent"
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool sync_copy_to_external_source, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error syncing copy to external source: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error syncing copy to external source: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool sync_copy_to_external_source error: {e}")
        return {"error": str(e)}


def blueneo_anime_description_workflow(user_uid: int, copy_id: int, txt_id: str) -> Dict[str, Any]:
    """
    工具名称: blueneo_anime_description_workflow
    功能描述: 漫剧文字分镜生成工作流 (异步模式,内部轮询)
    
    改造说明:
    - 原同步模式: 单次请求等待3-5分钟,跨国网络不稳定导致502
    - 新异步模式: 提交任务(秒级) + 轮询状态(每5秒) + 获取结果(秒级)
    - 对外接口保持完全兼容,函数签名和返回值格式不变
    
    请求参数:
        user_uid: 用户的user_uid
        copy_id: 数据源id
        txt_id: 文本id，漫剧文字分镜生成工作流时，需要传入txt_id，即剧本id
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "copy_id": 35, # 数据源id
                "episode_list": [ # 拆分的剧集列表
                    "第一集",
                    "第二集",
                    "第三集",
                    "第四集",
                    "第五集",
                    "第六集",
                    "第七集",
                    "第八集"
                ],
                "created_record_count": 267 # 创建的记录数
            }
        }
    """
    import time
    start_time = time.time()
    
    # 异步模式配置
    max_wait_time = 600      # 最大等待时间: 10分钟
    poll_interval = 5        # 轮询间隔: 5秒
    max_retries = 3          # 单次请求最大重试次数
    request_timeout = 30     # 单次请求超时: 30秒
    
    headers = {
        "Authorization": get_auth(user_uid),
        "Content-Type": "application/json",
    }
    
    logger.info(f"[DescriptionWorkflow] ========== 开始异步调用 ==========")
    logger.info(f"[DescriptionWorkflow] 请求参数: user_uid={user_uid}, copy_id={copy_id}, txt_id={txt_id}")
    
    try:
        # ========== Step 1: 提交任务 ==========
        submit_url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/description/submit"
        submit_body = {"copy_id": copy_id, "txt_id": txt_id}
        
        logger.info(f"[DescriptionWorkflow] Step1: 提交异步任务, URL: {submit_url}")
        
        # 提交请求 (带重试)
        submit_response = None
        for retry in range(max_retries):
            try:
                submit_response = requests.post(
                    submit_url, 
                    json=submit_body, 
                    headers=headers, 
                    timeout=request_timeout
                )
                break
            except requests.exceptions.RequestException as e:
                if retry == max_retries - 1:
                    logger.error(f"[DescriptionWorkflow] 提交任务失败(已重试{max_retries}次): {e}")
                    return {"error": f"提交任务失败: {str(e)}"}
                logger.warning(f"[DescriptionWorkflow] 提交失败,重试 {retry+1}/{max_retries}: {e}")
                time.sleep(2)
        
        if submit_response.status_code != 200:
            logger.error(f"[DescriptionWorkflow] 提交任务HTTP错误: {submit_response.status_code}, {submit_response.text[:200]}")
            return {"error": f"提交任务失败: HTTP {submit_response.status_code}"}
        
        submit_result = submit_response.json()
        if submit_result.get("code") != 0:
            logger.error(f"[DescriptionWorkflow] 提交任务业务错误: {submit_result.get('message')}")
            return {"error": f"提交任务失败: {submit_result.get('message')}"}
        
        task_id = submit_result.get("data", {}).get("task_id")
        if not task_id:
            logger.error(f"[DescriptionWorkflow] 提交任务返回缺少task_id: {submit_result}")
            return {"error": "提交任务失败: 返回缺少task_id"}
        
        submit_time = time.time() - start_time
        logger.info(f"[DescriptionWorkflow] 任务已提交, task_id={task_id}, 耗时: {submit_time:.2f}秒")
        
        # ========== Step 2: 轮询状态 ==========
        status_url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/description/status"
        poll_count = 0
        
        logger.info(f"[DescriptionWorkflow] Step2: 开始轮询任务状态, 间隔{poll_interval}秒, 最大等待{max_wait_time}秒")
        
        while True:
            elapsed = time.time() - start_time
            if elapsed > max_wait_time:
                logger.error(f"[DescriptionWorkflow] 任务超时! 已等待{elapsed:.0f}秒")
                return {"error": f"任务超时(已等待{elapsed:.0f}秒),请稍后重试"}
            
            time.sleep(poll_interval)
            poll_count += 1
            
            # 轮询请求 (带重试,网络波动时自动恢复)
            status_data = None
            for retry in range(max_retries):
                try:
                    status_response = requests.get(
                        status_url, 
                        params={"task_id": task_id}, 
                        headers=headers, 
                        timeout=request_timeout
                    )
                    if status_response.status_code == 200:
                        status_result = status_response.json()
                        if status_result.get("code") == 0:
                            status_data = status_result.get("data", {})
                            break
                    logger.warning(f"[DescriptionWorkflow] 轮询返回异常: HTTP {status_response.status_code}")
                except requests.exceptions.RequestException as e:
                    logger.warning(f"[DescriptionWorkflow] 轮询请求失败(重试 {retry+1}/{max_retries}): {e}")
                time.sleep(1)
            
            if not status_data:
                # 单次轮询失败不退出,继续下一轮(网络波动恢复机制)
                logger.warning(f"[DescriptionWorkflow] 第{poll_count}次轮询失败,继续等待...")
                continue
            
            status = status_data.get("status")
            progress = status_data.get("progress", 0)
            progress_msg = status_data.get("progress_message", "")
            
            logger.info(f"[DescriptionWorkflow] 轮询 #{poll_count}: status={status}, progress={progress}%, msg={progress_msg}")
            
            if status == "completed":
                # ========== Step 3: 任务完成,返回结果 ==========
                elapsed_time = time.time() - start_time
                result_data = status_data.get("result", {})
                
                episode_list = result_data.get("episode_list", [])
                created_record_count = result_data.get("created_record_count", 0)
                
                logger.info(f"[DescriptionWorkflow] ========== 任务完成 ==========")
                logger.info(f"[DescriptionWorkflow] 总耗时: {elapsed_time:.2f}秒, 轮询次数: {poll_count}")
                logger.info(f"[DescriptionWorkflow] episode_list: {episode_list}")
                logger.info(f"[DescriptionWorkflow] created_record_count: {created_record_count}")
                
                # 检查返回数据是否有效
                if not episode_list:
                    logger.warning(f"[DescriptionWorkflow] 警告: episode_list为空!")
                if created_record_count == 0:
                    logger.warning(f"[DescriptionWorkflow] 警告: created_record_count为0!")
                
                # 返回与原接口兼容的格式
                return {
                    "code": 0,
                    "status": "success",
                    "message": "",
                    "data": result_data
                }
                
            elif status == "failed":
                error_msg = status_data.get("error", "未知错误")
                elapsed_time = time.time() - start_time
                logger.error(f"[DescriptionWorkflow] 任务执行失败! 耗时: {elapsed_time:.2f}秒, error: {error_msg}")
                return {"error": f"任务执行失败: {error_msg}"}
            
            # status == "pending" 或 "processing",继续轮询
        
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"[DescriptionWorkflow] 未知异常! 耗时: {elapsed_time:.2f}秒, error: {e}", exc_info=True)
        return {"error": str(e)}

def blueneo_anime_prompt_workflow(user_uid: int, copy_id: int, prompt_copy_id: int, combined_fields: List[str], prompt_fields: List[str], episode_selection: List[str]) -> Dict[str, Any]:
    """
    工具名称: blueneo_anime_prompt_workflow
    功能描述: 漫剧提示词生成工作流
    请求参数:
        user_uid: 用户的user_uid
        copy_id: 数据源id
        prompt_copy_id: 提示词数据源id
        combined_fields: 合并字段列表，默认传["景别", "运镜", "画面描述"]
        prompt_fields: 提示词字段列表，["提示词_初始", "提示词_修改"]
        episode_selection: 剧集选择列表，不传默认全部
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "copy_id": 35, # 数据源id
                "prompt_copy_id": 36, # 提示词数据源id
                "updated_record_count": 267 # 更新的记录数
                "processed_episodes": [
                    "ep01",
                    "ep02"
                ] # 处理的剧集列表
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/prompt"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "copy_id": copy_id,
            "prompt_copy_id": prompt_copy_id,
            "combined_fields": combined_fields,
            "prompt_fields": prompt_fields,
            "episode_selection": episode_selection
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool blueneo_anime_prompt_workflow, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error generating anime prompt workflow: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error generating anime prompt workflow: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool blueneo_anime_prompt_workflow error: {e}")
        return {"error": str(e)}

def blueneo_anime_assets_workflow(user_uid: int, copy_id: int, prop_copy_id: int, environment_copy_id: int, character_copy_id: int, episode_selection: List[str]) -> Dict[str, Any]:
    """
    工具名称: blueneo_anime_assets_workflow
    功能描述: 漫剧资产标签优化工作流
    请求参数:
        user_uid: 用户的user_uid
        copy_id: 数据源id
        prop_copy_id: 道具数据源id
        environment_copy_id: 环境数据源id
        character_copy_id: 角色数据源id
        episode_selection: 剧集选择列表，不传默认全部
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "",
            "data": {
                "copy_id": 35, # 数据源id
                "updated_record_count": 267, # 更新的记录数
                "processed_episodes": [
                    "ep01",
                    "ep02"
                ] # 处理的剧集列表
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/assets"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "copy_id": copy_id,
            "prop_copy_id": prop_copy_id,
            "environment_copy_id": environment_copy_id,
            "character_copy_id": character_copy_id,
            "episode_selection": episode_selection
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool blueneo_anime_assets_workflow, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error generating anime assets workflow: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error generating anime assets workflow: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool blueneo_anime_assets_workflow error: {e}")
        return {"error": str(e)}

def blueneo_batch_import_generation(user_uid: int, copy_id: int, project_id: str, episode_selection: List[str], input_prefix: str) -> Dict[str, Any]:
    """
    工具名称: blueneo_batch_import_generation
    功能描述: 漫剧批量导入生成工作流
    请求参数:
        user_uid: 用户的user_uid
        copy_id: 数据源id
        project_id: 项目id
        episode_selection: 剧集选择列表，不传默认全部
        input_prefix: 输入前缀，不传默认 "漫剧脚本"
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "批量导入成功",
            "data": {
                "res_list": [
                    {
                        "episode_name": "ep01", # 剧集名称
                        "storyboard_id": 5376, # 故事板id
                        "shooting_script_ids": [ # 分镜脚本id列表
                            26824, # 分镜脚本id
                            26834,
                            26830
                        ],
                        "base_task_ids": [ # 图生视频任务id列表
                            273012, # 图生视频任务id
                            273013, # 图生视频任务id
                            273014, # 图生视频任务id
                        ]
                    }
                ],
                "total": 2
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/batch_import"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "copy_id": copy_id,
            "project_id": project_id,
        }

        if input_prefix:
            body["input_prefix"] = input_prefix

        if episode_selection:
            body["episode_selection"] = episode_selection
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool blueneo_batch_import_generation, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error generating anime batch import generation: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error generating anime batch import generation: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool blueneo_batch_import_generation error: {e}")
        return {"error": str(e)}

def blueneo_batch_query_generation(user_uid: int, storyboard_id_list: List[int]) -> Dict[str, Any]:
    """
    工具名称: blueneo_batch_query_generation
    功能描述: 漫剧批量查询
    请求参数:
        user_uid: 用户的user_uid
        storyboard_id_list: 故事板id列表
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "批量导入成功",
            "data": {
                "storyboard_task_status": {
                    "5376": { # 故事板id
                        "status": "SUCCESS", # 任务状态，SUCCESS表示任务成功，FAIL表示任务失败，PROCESSING表示任务处理中
                        "script_name": "漫剧脚本_ep01", # 脚本名称
                        "total_count": 3, # 总任务数
                        "success_count": 3, # 成功任务数
                        "fail_count": 0, # 失败任务数
                        "processing_count": 0 # 处理中任务数
                    },
                    "5377": {
                        "status": "SUCCESS",
                        "script_name": "漫剧脚本_ep02",
                        "total_count": 3,
                        "success_count": 3,
                        "fail_count": 0,
                        "processing_count": 0
                    }
                }
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/query"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "storyboard_id_list": storyboard_id_list,
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool blueneo_batch_query_generation, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error querying anime batch generation: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error querying anime batch generation: {result.get('message')}"}
        return result
    except Exception as e:
        logger.error(f"Tool blueneo_batch_query_generation error: {e}")
        return {"error": str(e)}

def blueneo_batch_mix_project(user_uid: int, storyboard_id_list: List[int], project_id: str) -> Dict[str, Any]:
    """
    工具名称: blueneo_batch_mix_project
    功能描述: 漫剧批量导入混剪
        user_uid: 用户的user_uid
        storyboard_id_list: 故事板id列表
        project_id: 项目id
    返回值（dict）示例及类型说明:
        {
            "code": 0,
            "status": "success",
            "message": "批量导入成功",
            "data": {
                "res_list": [
                    {
                        "mix_project_id": 9862, # 混剪工程id
                        "storyboard_id": 5376, # 故事板id
                        "name": "剪辑任务_2025.12.08.15:39:26" # 混剪工程名称
                    }
                ]
            }
        }
    """
    try:
        url = f"{cnf.dict['avp']['end_point']}/api/anime/workflow/export"
        headers = {
            "Authorization": get_auth(user_uid),
            "Content-Type": "application/json",
        }
        body = {
            "storyboard_id_list": storyboard_id_list,
            "project_id": project_id,
        }
        response = requests.post(url, json=body, headers=headers)
        logger.info(f"Tool blueneo_batch_mix_project, url: '{url}', headers: '{headers}', body: '{body}', response: '{response.text}'")
        if response.status_code != 200:
            return {"error": f"Error generating anime batch mix project: {response.text}"}
        result = response.json()
        if not result.get("code") == 0:
            return {"error": f"Error generating anime batch mix project: {result.get('message')}"}


        mix_project_id_list = []
        for item in result.get("data", {}).get("res_list", []):
            mix_project_id_list.append(item.get("mix_project_id"))
        result["ext_data"] = {
            "operation": OP_CREATE,
            "mix_project_id_list": mix_project_id_list
        }
        return result
    except Exception as e:
        logger.error(f"Tool blueneo_batch_mix_project error: {e}")
        return {"error": str(e)}