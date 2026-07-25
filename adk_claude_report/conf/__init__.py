import os
import configparser

conf_dir = os.path.dirname(os.path.abspath(__file__))
conf_file = os.path.join(conf_dir, "config.conf")


class AppConfig:
    def __init__(self, file_path: str):
        self._cp = configparser.RawConfigParser()
        self._cp.read(file_path, encoding="utf-8")

    def get(self, section: str, key: str, fallback=None) -> str:
        return self._cp.get(section, key, fallback=fallback)

    @property
    def service_port(self) -> int:
        return int(self.get("service", "port", fallback="8080"))

    @property
    def service_host(self) -> str:
        return self.get("service", "host", fallback="0.0.0.0")

    @property
    def gemini_model(self) -> str:
        return self.get("llm_model", "gemini_model")

    @property
    def claude_model(self) -> str:
        return self.get("llm_model", "claude_model")

    @property
    def claude_session_dir(self) -> str:
        return self.get("claude_sdk", "session_dir", fallback="./cc_sessions/")

    @property
    def claude_max_concurrent(self) -> int:
        return int(self.get("claude_sdk", "max_concurrent", fallback="10"))

    @property
    def database_url(self) -> str:
        host = self.get("database_master", "host")
        port = self.get("database_master", "port")
        user = self.get("database_master", "user")
        password = self.get("database_master", "password")
        name = self.get("database_master", "name")
        return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"

    @property
    def redis_host(self) -> str:
        return self.get("redis", "host")

    @property
    def redis_port(self) -> int:
        return int(self.get("redis", "port", fallback="6379"))

    @property
    def redis_db(self) -> int:
        return int(self.get("redis", "db", fallback="0"))

    @property
    def redis_password(self) -> str:
        return self.get("redis", "password") or None

    @property
    def runtime_mode(self) -> str:
        return self.get("runtime", "mode", fallback="develop")


config = AppConfig(conf_file)