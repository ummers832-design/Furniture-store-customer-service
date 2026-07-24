"""配置 - 从 .env 读,默认值匹配本机(已起 PG/Redis)"""
from __future__ import annotations

import os
from pathlib import Path


def _load_dotenv():
    """轻量级 .env 加载,不引入额外依赖"""
    env_path = Path(__file__).parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


# --- Postgres ---
PG_HOST = os.getenv("POSTGRES_HOST", "127.0.0.1")  # 本机已起 PG
PG_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
PG_DB = os.getenv("POSTGRES_DB", "cs_demo")
PG_USER = os.getenv("POSTGRES_USER", "scottclaw")
PG_PASSWORD = os.getenv("POSTGRES_PASSWORD", "")
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{PG_DB}",
)

# --- Redis ---
REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")  # 本机 Redis
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_URL = os.getenv("REDIS_URL", f"redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}")

# --- Backend ---
BACKEND_HOST = os.getenv("BACKEND_HOST", "0.0.0.0")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))

# --- 业务参数 ---
RL_LIMIT = int(os.getenv("RL_LIMIT", "20"))         # 每分钟最多 N 条
RL_WINDOW = int(os.getenv("RL_WINDOW", "60"))        # 限流窗口秒
CTX_TTL = int(os.getenv("CTX_TTL", "1800"))          # 上下文 30 分钟
HOT_TTL = int(os.getenv("HOT_TTL", "600"))           # 热点缓存 10 分钟
CTX_MAX_TURNS = int(os.getenv("CTX_MAX_TURNS", "5"))  # 保留最近 5 轮

# --- Mock 模式 ---
# 阶段 3 跳过,Dify 改本地 mock
USE_MOCK_LLM = os.getenv("USE_MOCK_LLM", "1") == "1"
