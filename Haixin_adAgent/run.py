"""
快速启动脚本 - 广告文案生成 Agent
用法: python run.py [--ref 参考文案路径] [--req 需求文件路径] [--lang 目标语言]
示例: python run.py --lang Italian
"""
import os
import argparse
from dotenv import load_dotenv

load_dotenv()  # 从 .env 加载环境变量

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="海信广告文案生成 Agent")
    parser.add_argument("--ref", help="过往文案参考 Excel 路径", default=None)
    parser.add_argument("--req", help="新文案需求 Excel 路径", default=None)
    parser.add_argument("--lang", help="目标语言 (如 Italian, French, German)", default=None)
    args = parser.parse_args()

    # --lang 参数优先级最高，写入环境变量（必须在 import ad_copy_agent 之前）
    if args.lang:
        os.environ["TARGET_LANGUAGE"] = args.lang

    from ad_copy_agent import run
    run(ref_path=args.ref, req_path=args.req)
