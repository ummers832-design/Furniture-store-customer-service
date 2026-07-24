"""POST /chat - 主入口"""
from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import db
import mock_llm
import redis_client
from config import RL_LIMIT

router = APIRouter()


class ChatRequest(BaseModel):
    user_id: str = Field(default="demo-user", description="用户 ID,demo 阶段随便填")
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    intent: str
    latency_ms: int
    cached: bool = False
    session_id: str
    conversation_id: str
    # 给前端展示的"徽章"信息
    badges: list[str] = []
    # 附件卡片(查看实物图/样图/链接时会塞进去)
    cards: list[dict] | None = None


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    t0 = time.time()
    session_id = req.session_id or str(uuid.uuid4())

    # 1. 限流
    count = await redis_client.incr_rl(req.user_id)
    if count > RL_LIMIT:
        raise HTTPException(
            status_code=429,
            detail=f"请求过于频繁,1 分钟内最多 {RL_LIMIT} 条",
        )

    # 2. 热点缓存
    hot = await redis_client.get_hot(req.message)
    if hot:
        answer = hot["answer"]
        intent = hot["intent"]
        cards = hot.get("cards")
        cached = True
        badges = ["⚡ 热点缓存"]
    else:
        cached = False
        badges = []

        # 3. 分类
        intent, confidence = mock_llm.classify_intent(req.message)

        # 4. 业务回路:order/member/complain 才查 PG
        business_data: dict[str, Any] = {}
        if intent == "order":
            orders = await db.get_recent_orders_for_demo_user(limit=3)
            business_data["orders"] = orders
        elif intent == "member":
            member = await db.get_member_by_phone("13800138001")  # demo 固定一个会员
            business_data["member"] = member
        elif intent == "complain":
            # 开工单
            ticket_id = await db.insert_ticket(
                session_id=session_id,
                member_id=None,  # demo 阶段不强绑
                category=_guess_ticket_category(req.message),
                description=req.message,
            )
            business_data["ticket_id"] = ticket_id
            business_data["ticket_category"] = _guess_ticket_category(req.message)
            badges.append("🎫 已开工单")

        # 5. 生成回答(可能是 {"answer":..., "cards":[...]} 或纯文本 str)
        gen = mock_llm.generate_answer(intent, req.message, business_data)
        if isinstance(gen, dict):
            answer = gen.get("answer", "")
            cards = gen.get("cards") or None
        else:
            answer = gen
            cards = None

        # 6. 写热点缓存(包含 cards,二次命中也带卡片)
        await redis_client.set_hot(req.message, answer, intent, cards)

    # 7. 写会话日志(user + assistant 2 条)
    user_conv_id = await db.insert_conversation(
        session_id=session_id,
        user_id=req.user_id,
        role="user",
        content=req.message,
    )
    latency = int((time.time() - t0) * 1000)
    ai_conv_id = await db.insert_conversation(
        session_id=session_id,
        user_id=req.user_id,
        role="assistant",
        content=answer,
        intent=intent,
        latency_ms=latency,
        cached=cached,
    )

    # 8. 写 Redis 上下文
    await redis_client.append_ctx(req.user_id, req.message, answer)

    # 9. 徽章
    if not cached:
        badges.append(f"🎯 {intent}")
        if latency < 200:
            badges.append("⚡ 快速")
    else:
        badges.append(f"🎯 {intent}")

    return ChatResponse(
        answer=answer,
        intent=intent,
        latency_ms=latency,
        cached=cached,
        session_id=session_id,
        conversation_id=ai_conv_id,
        badges=badges,
        cards=cards,
    )


def _guess_ticket_category(message: str) -> str:
    msg = message.lower()
    if any(k in msg for k in ["划痕", "破损", "坏了", "质量"]):
        return "质量问题"
    if any(k in msg for k in ["师傅", "送货", "物流", "配送慢"]):
        return "物流问题"
    if any(k in msg for k in ["态度", "服务差", "生气", "投诉"]):
        return "服务态度"
    if any(k in msg for k in ["退", "换", "退款"]):
        return "退换货"
    return "建议"
