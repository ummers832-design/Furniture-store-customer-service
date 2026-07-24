"""管理接口:ping / sessions(列表+详情) / stats / tickets / seed / hot-questions"""
from __future__ import annotations

import importlib

from fastapi import APIRouter, HTTPException, Query

import db
import redis_client
import seed as seed_mod

router = APIRouter()


@router.get("/admin/ping")
async def ping():
    pg_ok = await db.ping()
    redis_ok = await redis_client.ping()
    return {
        "pg": "ok" if pg_ok else "fail",
        "redis": "ok" if redis_ok else "fail",
    }


@router.get("/admin/stats")
async def stats(
    range: str = Query(default="all", pattern="^(all|today|7d|30d)$"),
    intent: str = Query(default="", description="逗号分隔的多个意图"),
    user: str = Query(default="", description="用户 ID 过滤"),
):
    intents = [s.strip() for s in intent.split(",") if s.strip()] if intent else []
    user_id = user.strip() or None
    return await db.get_stats(
        range_key=range,
        intents=intents,
        user_id=user_id,
    )


@router.get("/admin/sessions")
async def sessions(
    limit: int = Query(default=20, ge=1, le=100),
    range: str = Query(default="all", pattern="^(all|today|7d|30d)$"),
    intent: str = Query(default=""),
    user: str = Query(default=""),
    q: str = Query(default="", description="关键词搜索 user 内容"),
):
    intents = [s.strip() for s in intent.split(",") if s.strip()] if intent else []
    user_id = user.strip() or None
    keyword = q.strip() or None
    return await db.get_recent_sessions(
        limit=limit,
        range_key=range,
        intents=intents,
        user_id=user_id,
        keyword=keyword,
    )


@router.get("/admin/session/{session_id}")
async def session_detail(session_id: str):
    detail = await db.get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="session not found")
    return detail


@router.get("/admin/tickets")
async def tickets(status: str = Query(default="all")):
    if status not in ("all", "open", "handling", "closed"):
        raise HTTPException(status_code=400, detail="invalid status")
    items = await db.list_tickets(status=status)
    stats = await db.ticket_stats()
    return {"items": items, "stats": stats}


@router.post("/admin/tickets/{ticket_id}/status")
async def update_ticket(ticket_id: str, payload: dict):
    new_status = payload.get("status")
    if new_status not in ("open", "handling", "closed"):
        raise HTTPException(status_code=400, detail="invalid status")
    ok = await db.update_ticket_status(ticket_id, new_status)
    if not ok:
        raise HTTPException(status_code=404, detail="ticket not found")
    return {"ok": True}


@router.get("/admin/hot-questions")
async def hot_questions(limit: int = Query(default=10, ge=1, le=50)):
    return await redis_client.list_hot_questions(limit=limit)


@router.post("/admin/seed")
async def do_seed():
    importlib.reload(seed_mod)
    result = await seed_mod.seed()
    return {"ok": True, "seeded": result}


@router.post("/admin/clear-context")
async def clear_context(payload: dict):
    """清除某用户的 Redis session 上下文(等价于'清空对话'但不删库里的历史)"""
    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id required")
    try:
        client = redis_client.get_client()
        deleted = await client.delete(f"cs:ctx:{user_id}")
        return {"ok": True, "deleted": bool(deleted)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
