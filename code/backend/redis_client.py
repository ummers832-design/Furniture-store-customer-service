"""Redis 客户端"""
from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis
import config

_client: aioredis.Redis | None = None


async def init_client() -> aioredis.Redis:
    global _client
    if _client is not None:
        return _client
    _client = aioredis.from_url(
        config.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )
    return _client


async def close_client():
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def get_client() -> aioredis.Redis:
    if _client is None:
        raise RuntimeError("Redis client not initialized")
    return _client


async def ping() -> bool:
    try:
        return await get_client().ping()
    except Exception:
        return False


# ---- 上下文 ----

async def get_ctx(user_id: str) -> list[dict]:
    raw = await get_client().get(f"cs:ctx:{user_id}")
    if not raw:
        return []
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return []


async def set_ctx(user_id: str, turns: list[dict]) -> None:
    trimmed = turns[-(config.CTX_MAX_TURNS * 2):]
    await get_client().set(
        f"cs:ctx:{user_id}",
        json.dumps(trimmed, ensure_ascii=False),
        ex=config.CTX_TTL,
    )


async def append_ctx(user_id: str, user_msg: str, ai_msg: str) -> None:
    turns = await get_ctx(user_id)
    turns.append({"role": "user", "content": user_msg})
    turns.append({"role": "assistant", "content": ai_msg})
    await set_ctx(user_id, turns)


# ---- 限流 ----

async def incr_rl(user_id: str) -> int:
    key = f"cs:rl:{user_id}"
    pipe = get_client().pipeline()
    pipe.incr(key)
    pipe.expire(key, config.RL_WINDOW)
    results = await pipe.execute()
    return results[0]


# ---- 热点问题缓存 ----

def _qhash(question: str) -> str:
    import hashlib
    norm = question.strip().lower()
    return hashlib.md5(norm.encode("utf-8")).hexdigest()[:16]


async def get_hot(question: str) -> dict | None:
    raw = await get_client().get(f"cs:hot:{_qhash(question)}")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def set_hot(question: str, answer: str, intent: str, cards: list | None = None) -> None:
    """同时缓存原问题 + 可选的附件卡片,以便二次命中也能渲染链接"""
    payload: dict = {"question": question, "answer": answer, "intent": intent}
    if cards:
        payload["cards"] = cards
    await get_client().set(
        f"cs:hot:{_qhash(question)}",
        json.dumps(payload, ensure_ascii=False),
        ex=config.HOT_TTL,
    )


async def list_hot_questions(limit: int = 10) -> list[dict]:
    """扫 cs:hot:* 列出热点问题;按 TTL 升序排前(快过期的=刚被问的活跃热点)"""
    client = get_client()
    results = []
    async for key in client.scan_iter(match="cs:hot:*", count=100):
        ttl = await client.ttl(key)
        raw = await client.get(key)
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        # 跳过旧版没有 question 字段的数据
        if "question" not in payload:
            continue
        results.append({
            "key": key,
            "question_hash": key.replace("cs:hot:", ""),
            "question": payload["question"],
            "answer_preview": payload.get("answer", "")[:80],
            "intent": payload.get("intent"),
            "ttl_seconds": max(0, ttl),
        })
    results.sort(key=lambda x: x["ttl_seconds"])
    return results[:limit]
