"""种子数据:3 会员 + 8 订单(覆盖所有状态/品类)"""
from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone

import db


SEED_MEMBERS = [
    {"phone": "13800138001", "name": "陈晓东", "level": "钻石", "points": 28600},
    {"phone": "13800138002", "name": "林婉清", "level": "金卡", "points": 8200},
    {"phone": "13800138003", "name": "张伟",   "level": "普通", "points": 450},
]


SEED_ORDERS_TEMPLATE = [
    # 钻石会员陈晓东的 4 单
    ("北欧风三人沙发", "沙发", "已下单",   30,  6800, "深灰色,科技布"),
    ("意式极简真皮沙发", "沙发", "生产中",  15, 12800, "头层牛皮,3+1+转角"),
    ("白橡木1.8m双人床", "床",   "已发货",   7,  5600, "胡桃色,带软靠"),
    ("岩板可伸缩餐桌",   "餐桌", "已签收",  -5,  6200, "6-8 人位,送 6 把椅子"),

    # 金卡会员林婉清的 2 单
    ("定制玄关柜",       "柜子", "配送中",   3,  8600, "投影 4.2m²,带灯带"),
    ("定制主卧衣柜",     "柜子", "已下单",   25, 12800, "投影 7.8m²,3 抽屉"),

    # 普通会员张伟的 2 单
    ("现代布艺床",       "床",   "已签收",  -2,  4200, "1.5m,灰色"),
    ("实木餐桌 6 人位",  "餐桌", "已取消",  -1,  3800, "白橡木,已退款"),
]


def _days_ago(n: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=n)


async def seed() -> dict:
    """清空 → 灌种,返回统计"""
    pool = db.get_pool()
    async with pool.acquire() as conn:
        # 清空(按 FK 顺序反着来)
        await conn.execute("TRUNCATE feedback, tickets, conversations, orders, members RESTART IDENTITY CASCADE;")

    member_ids: list[str] = []
    for m in SEED_MEMBERS:
        mid = await _insert_member(**m)
        member_ids.append(mid)

    order_count = 0
    for i, (name, cat, status, days, amount, notes) in enumerate(SEED_ORDERS_TEMPLATE):
        member_id = member_ids[i // 4]  # 前 4 单陈晓东,中间 2 单林婉清,后 2 单张伟
        await _insert_order(member_id, name, cat, status, days, amount, notes)
        order_count += 1

    return {"members": len(member_ids), "orders": order_count}


async def _insert_member(phone, name, level, points) -> str:
    pool = db.get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO members (phone, name, level, points)
               VALUES ($1, $2, $3, $4) RETURNING id""",
            phone, name, level, points,
        )
        return str(row["id"])


async def _insert_order(member_id, product_name, category, status, days_ago, amount, notes):
    pool = db.get_pool()
    ordered_at = _days_ago(days_ago if days_ago > 0 else -days_ago + 10)
    # 让"已下单"和"已取消"的 ordered_at 较近
    if status in ("已下单", "已取消"):
        ordered_at = _days_ago(random.randint(1, 5))

    shipped_at = ordered_at + timedelta(days=10) if status in ("已发货", "配送中", "已签收") else None
    delivered_at = ordered_at + timedelta(days=20) if status == "已签收" else None

    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO orders
               (member_id, product_name, category, status, ordered_at, shipped_at, delivered_at, amount, notes)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)""",
            member_id, product_name, category, status, ordered_at, shipped_at, delivered_at, amount, notes,
        )


if __name__ == "__main__":
    async def main():
        await db.init_pool()
        result = await seed()
        print(f"✓ Seed 完成:{result}")
        await db.close_pool()
    asyncio.run(main())
