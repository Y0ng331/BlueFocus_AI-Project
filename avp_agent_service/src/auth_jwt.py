from fastapi import Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import logging
logger = logging.getLogger("avp_agent_service")
from conf import cnf
from fastapi import HTTPException

# from utils.get_user_white_list import get_user_white_list
# from utils.check_token_expire import check_token_expire
import jwt as pyjwt


class CustomHTTPException(HTTPException):
    """自定义异常，直接返回 JSON 格式的错误信息"""

    def __init__(self, status_code: int, detail: dict):
        super().__init__(status_code=status_code, detail=detail)


# 鉴权中间件
class JWTBearer(HTTPBearer):
    def __init__(self, auto_error: bool = True):
        super(JWTBearer, self).__init__(auto_error=auto_error)

    async def __call__(self, request: Request):
        credentials: HTTPAuthorizationCredentials = await super(JWTBearer, self).__call__(request)
        try:
            if not credentials:
                raise CustomHTTPException(
                    status_code=200,
                    detail={
                        "code": 401,
                        "message": "身份认证失败,请重新登录或联系管理员王慎纳",
                        "status": "fail",
                        "data": [],
                    },
                )

            if credentials.scheme != "Bearer":
                raise CustomHTTPException(
                    status_code=200,
                    detail={
                        "code": 401,
                        "message": "账号登录超时,请退出后重新登录",
                        "status": "fail",
                        "data": [],
                    },
                )

            r_dict = self.verify_jwt(credentials.credentials)
            if not r_dict.get("is_token_valid"):
                logger.info(f"jwt_bearer_error_one:{r_dict}")
                raise CustomHTTPException(
                    status_code=200,
                    detail={
                        "code": 401,
                        "message": "账号登录超时,请退出后重新登录",
                        "status": "fail",
                        "data": [],
                    },
                )

            if request.url.path != "/api/auth/logout/":
                # name = r_dict.get('name')
                # name_list = get_user_white_list()
                # if name not in name_list:
                #     logger.info(f"jwt_bearer_error_second:{name}")
                #     raise CustomHTTPException(
                #         status_code=200,
                #         detail={
                #             "code": 401,
                #             "message": "您暂时没有使用权限,请联系管理员王慎纳",
                #             "status": "fail",
                #             "data": []
                #         }
                #     )
                pass

            return r_dict  # 成功时返回 dict

        except CustomHTTPException as e:
            raise e  # 直接抛出，FastAPI 会处理成 JSON 响应
        except Exception as e:
            logger.error(f"JWT验证发生错误: {str(e)}")
            raise CustomHTTPException(
                status_code=200,
                detail={
                    "code": 401,
                    "message": "身份认证失败,请重新登录或联系管理员王慎纳",
                    "status": "fail",
                    "data": [],
                },
            )

    def verify_jwt(self, jwtoken: str) -> dict:
        is_token_valid: bool = False
        user_uid = 0
        user_base_record = None
        user_name = None
        payload = None
        resp = None
        try:
            payload = pyjwt.decode(jwtoken, cnf.auth["jwt_secret"], algorithms=["HS256"])
            user_uid = payload["token"]["user_uid"]
            user_name = payload["token"]["name"]
            # resp = check_token_expire(jwtoken)  # 校验是否过期
            # # 如果 resp的detail中包含 Invalid 关键字, 则校验失败
            # if resp.get('detail',None):
            #     logger.info(f"jwt_bearer_error_four:{resp}")
            #     payload = None
        except Exception as e:
            logger.info(f"jwt_bearer_error_five:{resp}")
            logger.info(f"jwt_bearer_error_six:{str(e)}")
            payload = None

        # 如果token信息可以解，并且没有过期，那么token有效
        if payload:
            is_token_valid = True

        r = {
            "jwt_token": jwtoken,
            "is_token_valid": is_token_valid,
            "user_uid": user_uid,
            "open_id": user_base_record.open_id if user_base_record else "",
            "name": user_name if user_name else "",
            "roles": user_base_record.roles if user_base_record else [],
        }
        return r


