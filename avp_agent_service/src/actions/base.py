import jwt
import logging
from enum import Enum
import math
from pydantic import BaseModel, Field
from contextlib import contextmanager
from src.sql import database
from datetime import datetime
from sqlalchemy import update, and_
from dataclasses import dataclass, field
from typing import List, Optional
from conf import cnf

from ..sql.database import SessionLocal

logger = logging.getLogger("avp_agent_service")


class BaseAction:
    def __init__(self) -> None:
        self.req_uuid = ""
        self.trace_id = ""
        self.logger = logging.getLogger("avp_agent_service")


class RespStatus(str, Enum):
    SUCCESS = "success"
    FAIL = "fail"


class Pager(BaseModel):
    total_count: int = Field(default=0, description="总条数", examples=[1200])
    total_page: int = Field(default=0, description="总页数", examples=[54])
    page_index: int = Field(default=0, description="当前页码", examples=[2])
    page_size: int = Field(default=0, description="分页大小", examples=[10])


class RespCode(int, Enum):
    SUCCESS = 0  # 成功

    # [通用] 通用错误
    FAIL = 10001  # 系统内部错误
    DATABASE_ERROR = 10002  # 数据库错误
    PARAM_ERROR = 10003  # 请求参数错误
    RECORD_NOT_FOUND = 10004  # 数据不存在
    RECORD_OUT_DATED = 10005  # 数据过期
    # [通用] 通用错误:鉴权类
    AUTH_FAIL = 10101

    # [用户] 用户类错误
    LOGIN_ERROR = 20001  # 登录失败

    # [APP] APP类错误
    APP_NOT_FOUND = 30001  # APP不存在
    APP_RUN_ERR_APP_BIND_ERR = 30002  # APP::执行 错误，当前用户无此APP使用权限

    # [Workflow] 任务流相关错误
    WORKFLOW_NOT_FOUND = 40001  # 任务流不存在
    WORKFLOW_RUN_ERR_APP_BIND_ERR = (
        40002  # 任务流::执行 错误，当前任务流没有绑定在当前选定APP上
    )

    # [AI音频] AI音频相关错误
    AI_AUDIO_FILE_ERR = 41001 # 上传文件不符合xlsx格式、数量或大小
    AI_AUDIO_FILE_PARSE_ERR = 41002 # 存在解说词内容的行，但对应的文件名列为空

    SYS_ERROR = 50002  # 系统异常


class BaseResponse(BaseModel):
    """
    基础返回结构
    """

    code: int = Field(
        default=0,
        description="返回状态码（0：成功，10001：系统内部错误，10002：数据库错误，10003：请求参数错误，10004：数据不存在）",
    )
    status: RespStatus = Field(
        default=RespStatus.SUCCESS, description="接口调用状态信息"
    )
    message: str = Field(default="", description="返回副加描述信息")

    @classmethod
    def database_error(cls):
        code = RespCode.DATABASE_ERROR
        return BaseResponse(
            code=RespCode.DATABASE_ERROR,
            status=RespStatus.FAIL,
            message=RespMsg.get_message(code),
        )

    @classmethod
    def no_need_update(cls):
        code = RespCode.SUCCESS
        return BaseResponse(
            code=code,
            status=RespStatus.SUCCESS,
            message=RespMsg.get_message(code),
        )

    @classmethod
    def fail(cls, message: str):
        return BaseResponse(code=RespCode.FAIL, status=RespStatus.FAIL, message=message)

    @classmethod
    def exception(cls, err):
        if isinstance(err, ValueError):
            return BaseResponse(
                code=RespCode.PARAM_ERROR, status=RespStatus.FAIL, message=str(err)
            )
        if cnf.runtime["mode"] == "develop":
            message = str(err)
        else:
            message = RespMsg.get_message(RespCode.SYS_ERROR)
        return BaseResponse(
            code=RespCode.SYS_ERROR,
            status=RespStatus.FAIL,
            message=message,
        )

    @classmethod
    def success(cls):
        return BaseResponse(
            code=RespCode.SUCCESS,
            status=RespStatus.SUCCESS,
            message=RespMsg.get_message(RespCode.SUCCESS),
        )


class RespMsg:
    """
    对应错误码前端展示消息
    """

    messages = {
        RespCode.SUCCESS: "操作成功",
        RespCode.FAIL: "系统内部错误",
        RespCode.DATABASE_ERROR: "数据库错误",
        RespCode.PARAM_ERROR: "请求参数错误",
        RespCode.RECORD_NOT_FOUND: "数据不存在",
        RespCode.LOGIN_ERROR: "登录失败",
        RespCode.APP_NOT_FOUND: "APP不存在",
        RespCode.APP_RUN_ERR_APP_BIND_ERR: "APP::执行 错误，当前用户无此APP使用权限",
        RespCode.WORKFLOW_NOT_FOUND: "任务流不存在",
        RespCode.WORKFLOW_RUN_ERR_APP_BIND_ERR: "任务流::执行 错误，当前任务流没有绑定在当前选定APP上",
        RespCode.SYS_ERROR: "系统异常",
        RespCode.AUTH_FAIL: "token失效,鉴权失败",
    }

    @classmethod
    def get_message(cls, code):
        return cls.messages.get(code, "未知错误")


class DatabaseSession:
    def __init__(self):
        self.session = None

    @contextmanager
    def session_scope(self, is_get=False):
        if self.session:
            raise ValueError(
                "Session already exists. Use a new instance of DatabaseSession."
            )
        try:
            self.session = database.SessionLocal()
            if not is_get:
                self.session.begin()
                logger.info("Transaction started.")
            yield self.session
            if not is_get:
                self.session.commit()
                logger.info("Transaction committed.")
        except Exception as e:
            if self.session and not is_get:
                self.session.rollback()
                logger.info("Transaction rolled back due to error")
            logger.error(f"Database session error: {e}")
            raise
        finally:
            if self.session:
                self.session.close()
                logger.info("Session closed.")


class BaseRepo:
    """
    单表常用操作
    """

    def __init__(self, model) -> None:
        self.model = model

    def add_query_delete_statys_param(self, query):
        if hasattr(self.model, "delete_status"):
            query = query.filter(self.model.delete_status == "NORMAL")
        return query

    def make_model_dict_condition(self, db, model_dict: dict):
        query = self.add_query_delete_statys_param(db.query(self.model))
        for key, value in model_dict.items():
            if hasattr(self.model, key):
                query = query.filter(getattr(self.model, key) == value)
        return query

    def is_exists(self, db, field, value, include_delete=False):
        filter_condition = getattr(self.model, field) == value
        query = db.query(self.model).filter(filter_condition)
        if not include_delete:
            query = self.add_query_delete_statys_param(query)
        existing_item = query.first()
        return existing_item is not None

    def insert(self, db, model_obj):
        if hasattr(model_obj, "delete_status"):
            model_obj.delete_status = "NORMAL"
        if hasattr(model_obj, "create_time"):
            model_obj.create_time = datetime.utcnow()
        if hasattr(model_obj, "last_update"):
            model_obj.last_update = datetime.utcnow()
        db.add(model_obj)
        db.flush()

    def fetchone(self, db, model_dict: dict):
        query = self.make_model_dict_condition(db, model_dict)
        obj = query.first()
        return obj or None

    def fetchall(self, db, model_dict: dict, order: str = None):
        query = self.make_model_dict_condition(db, model_dict)
        if order:
            if order.startswith("-"):
                order_field = order[1:]
                query = query.order_by(getattr(self.model, order_field).desc())
            else:
                query = query.order_by(getattr(self.model, order))
        objs = query.all()
        return objs or []

    def fetchall_with_page(
            self,
            db,
            model_dict: dict,
            page_index: int,
            page_size: int,
            order: str = "-create_time",
    ):
        query = self.make_model_dict_condition(db, model_dict)
        total_count = query.count() or 0
        start_index = (page_index - 1) * page_size
        if order.startswith("-"):
            order_field = order[1:]
            query = query.order_by(getattr(self.model, order_field).desc())
        else:
            query = query.order_by(getattr(self.model, order))
        objs = query.limit(page_size).offset(start_index).all() or []
        pager_obj = Pager(
            page_index=page_index,
            page_size=page_size,
            total_count=total_count,
            total_page=math.ceil(total_count / page_size),
        )
        return pager_obj, objs

    def update(self, db, model_obj: object, model_dict: dict):
        model_dict["last_update"] = datetime.utcnow()
        for key, value in model_dict.items():
            setattr(model_obj, key, value)
        db.flush()
        return model_obj

    def soft_delete(self, db, model_obj: object):
        model_dict = {"delete_status": "DELETED"}
        return self.update(db, model_obj, model_dict)

    def batch_update(self, db, query_dict: dict, update_dict: dict):
        if hasattr(self.model, "delete_status"):
            query_dict["delete_status"] = ["NORMAL"]
        query_conditions = []
        for key, value in query_dict.items():
            if isinstance(value, list):
                query_conditions.append(getattr(self.model, key).in_(value))
            else:
                query_conditions.append(getattr(self.model, key) == value)
        query_data = and_(*query_conditions)
        update_data = {
            getattr(self.model, key): value for key, value in update_dict.items()
        }
        update_stmt = update(self.model).where(query_data).values(update_data)
        db.execute(update_stmt)
        db.flush()

    def batch_soft_delete(self, db, query_dict: dict):
        """适用于query_dict的value是[]"""
        update_dict = {"delete_status": "DELETED"}
        self.batch_update(db, query_dict, update_dict)

    def batch_insert(self, db, obj_list: [dict], batch_size: int = 1000):
        """批量插入obj_list"""
        if not obj_list:
            return
        for i in range(0, len(obj_list), batch_size):
            batch = obj_list[i: i + batch_size]
            db.bulk_insert_mappings(self.model, batch)


def pagination(query, page_index=1, page_size=10):
    if isinstance(query, list):
        total_count = len(query)
    else:
        total_count = query.count()
    # start = (page_index - 1) * page_size
    # end = start + page_size
    # items = list(query[start: end])
    items = query.offset((page_index - 1) * page_size).limit(page_size).all()
    count = len(items)
    total_page = calculate_total_page(
        total_count=total_count,
        page_size=page_size,
    )
    page_info = dict(
        page_index=page_index,
        total_count=total_count,
        total_page=total_page,
        count=count,
        items=items,
    )
    return page_info


def calculate_total_page(total_count, page_size):
    if total_count % page_size == 0:
        return total_count // page_size
    else:
        return total_count // page_size + 1


@dataclass
class BlueaiPayload:
    AccountId: int
    UnionId: str
    UserId: str
    Mobile: str
    TokenSourceType: str
    Expires: int
    Env: str
    # Device: Optional[DeviceInfo]
    LoginTime: int
    # AppRole: List[App]
    Version: str


def decode_blueai_access_token(jwtoken: str) -> BlueaiPayload:
    token_info = None

    try:
        decoded_payload = jwt.decode(
            jwtoken, cnf.auth["blueai_jwt_secret"], algorithms=["HS256"]
        )

        token_info = (
            BlueaiPayload(
                AccountId=decoded_payload.get("account_id"),
                UnionId=decoded_payload.get("union_id"),
                UserId=decoded_payload.get("user_id"),
                Mobile=decoded_payload.get("mobile"),
                TokenSourceType=decoded_payload.get("token_source_type"),
                Expires=decoded_payload.get("expires"),
                Env=decoded_payload.get("env"),
                # Device=decoded_payload.get("device"),
                LoginTime=decoded_payload.get("login_time"),
                # AppRole=[App(**app) for app in decoded_payload.get("app_role", [])],
                Version=decoded_payload.get("version"),
            )
            if decoded_payload
            else None
        )
    except:
        logger.info(
            "login by blueai token failed. access_token decode failed. access_token: {}".format(
                jwtoken
            )
        )
    return token_info
