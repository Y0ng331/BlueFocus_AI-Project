import os
import base64
import configparser
import logging
import logging.config
from configparser import SectionProxy
from collections import namedtuple

# 日志配置
# BATH_PATH = os.path.dirname(os.path.realpath(__file__))
BATH_PATH = "./conf"

# 项目基本配置路径
conf_file = os.path.join(BATH_PATH, "config.conf")
# 日志配置路径
logging_conf_file = os.path.join(BATH_PATH, "logging.cfg")
logging.config.fileConfig(logging_conf_file)


class AvpAgentServiceConf:

    def __init__(self, file):
        cp = configparser.RawConfigParser()
        cp.read(file, encoding="utf-8")
        self.cp = cp
        self.dict = {}
        for key, value in self.cp.items():
            if isinstance(value, SectionProxy):
                self.dict[key] = {}
                for k, v in value.items():
                    self.dict[key][k] = (
                        int(v) if isinstance(v, str) and v.isdigit() else v
                    )
                # setattr(self, key, namedtuple('ConfSection', self.dict[key].keys())(**self.dict[key]))
                setattr(self, key, self.dict[key])
            else:
                self.dict[key] = value
                setattr(self, key, value)


cnf = AvpAgentServiceConf(conf_file)

# 读取base64内容的文件并将其转为二进制文件
def base64_to_file(input_file, output_file):
    with open(input_file, "r") as f:
        base64_str = f.read()
    binary_data = base64.b64decode(base64_str)
    if os.path.exists(output_file):
        with open(output_file, "rb") as f:
            if f.read() == binary_data:
                return
    with open(output_file, "wb") as f:
        f.write(binary_data)


# 转换所有base64的conf
def extract_base64_conf(out_dir):
    file_list = os.listdir(BATH_PATH)
    for i in file_list:
        if i.endswith(".base64"):
            abs_path = os.path.join(BATH_PATH, i)
            try:
                base64_to_file(
                    abs_path, os.path.join(out_dir, i.replace(".base64", ""))
                )
            except Exception as e:
                print(e)


# def get_crypto_config():
#     import platform
#     import sys

#     current_os = platform.system()
#     # 上线后conf文件夹为软链，没有权限写入
#     if current_os == "Linux":
#         crypto_dir = "crypto_conf"
#         if not os.path.exists(crypto_dir):
#             os.mkdir(crypto_dir)
#         sys.path.insert(0, crypto_dir)
#         extract_base64_conf(crypto_dir)
#         from crypto_config import crypto_conf

#         return crypto_conf
#     else:
#         extract_base64_conf(BATH_PATH)
#         from .crypto_config import crypto_conf

#         return crypto_conf


# crypto_conf = get_crypto_config()
