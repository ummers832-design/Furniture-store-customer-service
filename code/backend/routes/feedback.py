"""POST /feedback - 反馈接口 (1=很差 ... 5=非常棒)"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import db

router = APIRouter()


class FeedbackRequest(BaseModel):
    conversation_id: str
    rating: int = Field(..., ge=1, le=5, description="1=很差,2=较差,3=还可以,4=挺有用,5=非常棒")
    comment: str | None = None


@router.post("/feedback")
async def feedback(req: FeedbackRequest):
    fid = await db.insert_feedback(req.conversation_id, req.rating, req.comment)
    return {"ok": True, "feedback_id": fid, "rating": req.rating}


@router.get("/admin/feedback-aggregate")
async def feedback_aggregate(session_id: str | None = None):
    """聚合每个 conversation_id 的反馈分布 — 用于气泡底部的'累计 N 人觉得有用'徽章"""
    pool = db.get_pool()
    async with pool.acquire() as conn:
        if session_id:
            rows = await conn.fetch(
                """SELECT f.conversation_id, f.rating, count(*) AS cnt
                   FROM feedback f
                   JOIN conversations c ON c.id = f.conversation_id
                   WHERE c.session_id = $1
                   GROUP BY f.conversation_id, f.rating""",
                session_id,
            )
        else:
            rows = await conn.fetch(
                """SELECT conversation_id, rating, count(*) AS cnt
                   FROM feedback
                   GROUP BY conversation_id, rating"""
            )
        out: dict[str, dict] = {}
        for r in rows:
            cid = str(r["conversation_id"])
            entry = out.setdefault(cid, {"useful": 0, "negative": 0, "total": 0, "avg": 0.0})
            cnt = r["cnt"]
            entry["total"] += cnt
            if r["rating"] >= 4:
                entry["useful"] += cnt
            elif r["rating"] <= 2:
                entry["negative"] += cnt
        # 计算加权平均
        for cid, e in out.items():
            row = next((r for r in rows if str(r["conversation_id"]) == cid), None)
            e["avg"] = round(e["total"] and sum(r["rating"] * r["cnt"] for r in rows if str(r["conversation_id"]) == cid) / e["total"], 1)
        return out
