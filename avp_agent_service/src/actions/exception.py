from fastapi import HTTPException as BaseHTTPException

from src.actions.base import RespCode


class BadRequestException(BaseHTTPException):
    status_code = 400
    default_detail = 'bad request'

    def __init__(self, msg='', err_code=RespCode.PARAM_ERROR, status_code=400):
        self.err_code = err_code
        self.msg = msg
        super().__init__(status_code=status_code, detail=msg)

    def __str__(self):
        return self.msg or self.default_detail