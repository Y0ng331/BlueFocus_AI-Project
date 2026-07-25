#!/usr/bin/env python3
"""
日志系统初始化工具
"""
import os
import logging
import logging.config

def init_logging():
    """初始化日志系统"""
    # 确保 logs 目录存在
    logs_dir = os.path.join(os.path.dirname(__file__), 'logs')
    os.makedirs(logs_dir, exist_ok=True)
    
    # 日志配置文件路径
    log_config_path = os.path.join(logs_dir, 'logging.cfg')
    
    if os.path.exists(log_config_path):
        print(f"✅ 使用日志配置文件: {log_config_path}")
        logging.config.fileConfig(log_config_path)
        logger = logging.getLogger("avp_agent_service")
        logger.info("日志系统已初始化")
        return logger
    else:
        print(f"⚠️  日志配置文件不存在: {log_config_path}")
        print("使用基本日志配置...")
        
        # 基本日志配置
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s %(levelname)s %(name)s-%(process)d %(thread)d - %(message)s',
            handlers=[
                logging.FileHandler(os.path.join(logs_dir, 'avp_agent_service.log')),
                logging.StreamHandler()
            ]
        )
        logger = logging.getLogger("avp_agent_service")
        logger.info("基本日志系统已初始化")
        return logger

def test_logging():
    """测试日志功能"""
    logger = init_logging()
    
    print("\n🧪 测试日志功能...")
    
    logger.debug("这是一条 DEBUG 日志")
    logger.info("这是一条 INFO 日志")
    logger.warning("这是一条 WARNING 日志")
    logger.error("这是一条 ERROR 日志")
    
    print("✅ 日志测试完成")
    print(f"📁 日志文件位置: {os.path.join(os.path.dirname(__file__), 'logs')}")

if __name__ == "__main__":
    test_logging()
